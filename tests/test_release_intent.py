import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / ".github/scripts/release-intent.py"


def git_env(home: Path) -> dict[str, str]:
    return {
        **{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_DATE": "2025-01-01T00:00:00Z",
        "GIT_COMMITTER_DATE": "2025-01-01T00:00:00Z",
    }


class ReleaseRepo:
    def __init__(self, directory):
        self.path = directory
        self.env = git_env(directory)
        self.output = directory / "output"
        self.tessl = directory / ".tessl-plugin/plugin.json"
        self.tessl.parent.mkdir()
        self.acr = directory / "agent-plugin.yaml"
        self.git("init", "-q")
        self.commit_versions("1.0.9", "1.0.9")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.path, env=self.env, check=True)

    def commit_versions(self, tessl, acr):
        self.tessl.write_text(f'{{"version": "{tessl}"}}\n')
        self.acr.write_text(f"version: {acr}\n")
        self.commit_files()

    def commit_files(self):
        self.git("add", "-A")
        self.git(
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-qm",
            "Set versions",
            "--no-gpg-sign",
        )

    def gate(self):
        return subprocess.run(
            [sys.executable, str(SCRIPT)],
            check=False,
            cwd=self.path,
            env=dict(
                self.env,
                BEFORE="HEAD^",
                SOURCE_COMMIT="HEAD",
                GITHUB_OUTPUT=str(self.output),
            ),
            capture_output=True,
            text=True,
        )

    def assert_blocked(self, diagnostic):
        result = self.gate()
        assert result.returncode != 0
        assert diagnostic in result.stderr
        assert not self.output.exists()


@pytest.fixture
def repo(tmp_path):
    return ReleaseRepo(tmp_path)


def test_stale_acr_version_blocks_release(repo):
    repo.commit_versions("1.0.10", "1.0.9")
    repo.acr.write_text("version: 1.0.10\n")
    repo.assert_blocked("Tessl and ACR manifest versions must match")


def test_matching_bump_requests_release(repo):
    repo.commit_versions("1.0.10", "1.0.10")
    result = repo.gate()
    assert result.returncode == 0, result.stderr
    assert repo.output.read_text() == "requested=true\n"


def test_unchanged_versions_skip_release(repo):
    (repo.path / ".github").mkdir()
    (repo.path / ".github/pull_request_template.md").write_text("Checklist")
    repo.commit_files()
    result = repo.gate()
    assert result.returncode == 0, result.stderr
    assert repo.output.read_text() == "requested=false\n"


@pytest.mark.parametrize(
    "changed_files",
    [("README.md",), ("README.md", ".github/pull_request_template.md")],
    ids=["ordinary-only", "with-template"],
)
def test_ordinary_change_requires_bump(repo, changed_files):
    for filename in changed_files:
        path = repo.path / filename
        path.parent.mkdir(exist_ok=True)
        path.write_text("New instructions")
    repo.commit_files()
    repo.assert_blocked("Bump both manifest versions")


def test_decrease(repo):
    repo.commit_versions("0.9.9", "0.9.9")
    repo.assert_blocked("must increase")


@pytest.mark.parametrize(
    ("filename", "content", "diagnostic"),
    [
        (
            ".tessl-plugin/plugin.json",
            "{",
            "Fix invalid JSON in HEAD:.tessl-plugin/plugin.json",
        ),
        (
            ".tessl-plugin/plugin.json",
            '{"version":"1.0.9","version":"1.0.10"}',
            "one top-level",
        ),
        (".tessl-plugin/plugin.json", "[]", "JSON object"),
        ("agent-plugin.yaml", "version: latest", "one top-level"),
        ("agent-plugin.yaml", "version: 1.0.10\nversion: 1.0.10", "one top-level"),
        ("agent-plugin.yaml", "name: plugin", "one top-level"),
    ],
    ids=[
        "invalid-json",
        "duplicate-json-key",
        "array",
        "nonnumeric",
        "duplicate-yaml-key",
        "missing",
    ],
)
def test_invalid_manifests(repo, filename, content, diagnostic):
    (repo.path / filename).write_text(content)
    repo.commit_files()
    repo.assert_blocked(diagnostic)
