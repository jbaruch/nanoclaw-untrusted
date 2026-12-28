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
        self.git("add", ".tessl-plugin/plugin.json", "agent-plugin.yaml")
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
        self.assertFalse(self.output.exists())

    def test_matching_bump_requests_release(self):
        self.commit_versions("1.0.1", "1.0.1")
        result = self.gate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.output.read_text(), "requested=true\n")

    def test_unchanged_versions_skip_release(self):
        self.commit_versions("1.0.0", "1.0.0")
        result = self.gate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.output.read_text(), "requested=false\n")
