import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / ".github/scripts/release-intent.py"


class ReleaseIntentTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.repo = Path(directory.name)
        self.output = self.repo / "output"
        self.tessl = self.repo / ".tessl-plugin/plugin.json"
        self.tessl.parent.mkdir()
        self.acr = self.repo / "agent-plugin.yaml"
        self.git("init", "-q")
        self.commit_versions("1.0.0", "1.0.0")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.repo, check=True)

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
            "--allow-empty",
            "--no-gpg-sign",
        )

    def gate(self):
        return subprocess.run(
            [sys.executable, str(SCRIPT)],
            check=False,
            cwd=self.repo,
            env=dict(
                os.environ,
                BEFORE="HEAD^",
                SOURCE_COMMIT="HEAD",
                GITHUB_OUTPUT=str(self.output),
            ),
            capture_output=True,
            text=True,
        )

    def test_stale_acr_version_blocks_release(self):
        self.commit_versions("1.0.1", "1.0.0")
        self.acr.write_text("version: 1.0.1\n")
        result = self.gate()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Tessl and ACR manifest versions must match", result.stderr)
        self.assertIn(".tessl-plugin/plugin.json", result.stderr)
        self.assertIn("agent-plugin.yaml", result.stderr)
        self.assertIn("same release version", result.stderr)
        self.assertFalse(self.output.exists())

    def test_matching_bump_requests_release(self):
        self.commit_versions("1.0.1", "1.0.1")
        result = self.gate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.output.read_text(), "requested=true\n")

    def test_unchanged_versions_skip_release(self):
        (self.repo / ".github").mkdir()
        (self.repo / ".github/pull_request_template.md").write_text("Checklist")
        self.commit_files()
        result = self.gate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.output.read_text(), "requested=false\n")

    def assert_blocked(self, diagnostic):
        result = self.gate()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(diagnostic, result.stderr)
        self.assertFalse(self.output.exists())

    def test_ordinary_change_requires_bump(self):
        (self.repo / "README.md").write_text("New instructions")
        self.commit_files()
        self.assert_blocked("Bump both manifest versions")

    def test_decrease(self):
        self.commit_versions("0.9.9", "0.9.9")
        self.assert_blocked("must increase")

    def test_invalid_manifests(self):
        for filename, content, diagnostic in [
            (self.tessl, "{", "Fix invalid JSON in HEAD:.tessl-plugin/plugin.json"),
            (self.tessl, '{"version":"1.0.0","version":"1.0.1"}', "one top-level"),
            (self.tessl, "[]", "JSON object"),
            (self.acr, "version: latest", "one top-level"),
            (self.acr, "version: 1.0.1\nversion: 1.0.1", "one top-level"),
            (self.acr, "name: plugin", "one top-level"),
        ]:
            with self.subTest(content=content):
                self.commit_versions("1.0.0", "1.0.0")
                filename.write_text(content)
                self.commit_files()
                self.assert_blocked(diagnostic)
