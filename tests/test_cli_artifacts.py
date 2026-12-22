"""Exercise artifact collection through the CLI without a live Codex account."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CliArtifactTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.runner = self.root / "runner"
        self.runner.mkdir()
        for name in ("runner.py", "codex_evidence.py"):
            shutil.copy2(ROOT / name, self.runner / name)
        for name in ("configs", "prompts"):
            shutil.copytree(ROOT / name, self.runner / name)

        self.repo = self.root / "target"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("commit", "-qm", "base", "--allow-empty")
        self.base = self.git("rev-parse", "HEAD").strip()
        (self.repo / "example.txt").write_text("change\n")
        self.git("add", "example.txt")
        self.git("commit", "-qm", "change")

        fake_bin = self.root / "bin"
        fake_bin.mkdir()
        codex = fake_bin / "codex"
        codex.write_text(
            f"#!{sys.executable}\n"
            "import os, sys\n"
            "from pathlib import Path\n"
            "sys.stdin.read()\n"
            "Path('checks').mkdir()\n"
            "Path('checks/repro.py').write_text('print(42)\\n')\n"
            "Path('stdout.txt').write_text('artifact')\n"
            "print(Path.cwd())\n"
            "sys.exit(int(os.environ['FAKE_CODEX_EXIT']))\n"
        )
        codex.chmod(0o755)
        self.env = {**os.environ, "PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}"}

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, text=True)

    def run_cli(self, *args, exit_code=0):
        return subprocess.run(
            [sys.executable, str(self.runner / "runner.py"),
             "--repo", str(self.repo), "--config", "review-reproduction",
             "--base", self.base, *args],
            cwd=self.root,
            env={**self.env, "FAKE_CODEX_EXIT": str(exit_code)},
            capture_output=True, text=True,
        )

    def records(self, result, expected_exit=0):
        self.assertEqual(result.returncode, expected_exit, result.stderr)
        lines = result.stdout.splitlines()
        evidence = Path(next(line.removeprefix("Evidence: ") for line in lines
                             if line.startswith("Evidence: ")))
        self.assertFalse(Path(lines[0]).exists(), "scratch worktree still exists")
        self.assertEqual(self.git("status", "--porcelain"), "")
        return evidence, json.loads((evidence / "review.json").read_text())

    def test_requested_files_survive_and_do_not_overwrite_run_output(self):
        result = self.run_cli("--artifact", "checks/repro.py", "--artifact", "stdout.txt")
        evidence, record = self.records(result)
        self.assertEqual(record["status"], "completed")
        self.assertEqual(record["artifacts"], ["artifacts/checks/repro.py", "artifacts/stdout.txt"])
        replay = subprocess.check_output([sys.executable, evidence / record["artifacts"][0]], text=True)
        self.assertEqual(replay.strip(), "42")
        self.assertEqual((evidence / record["artifacts"][1]).read_text(), "artifact")
        self.assertEqual((evidence / "stdout.txt").read_text().strip(), result.stdout.splitlines()[0])

    def test_default_does_not_copy_unrequested_files(self):
        evidence, record = self.records(self.run_cli())
        self.assertEqual(record["status"], "completed")
        self.assertEqual(record["artifacts"], [])
        self.assertFalse((evidence / "artifacts").exists())

    def test_missing_artifact_marks_run_incomplete(self):
        result = self.run_cli("--artifact", "checks/repro.py", "--artifact", "not-created.py")
        _, record = self.records(result)
        self.assertEqual(record["status"], "incomplete")
        self.assertEqual(record["missing_artifacts"], ["not-created.py"])
        self.assertEqual(record["artifacts"], ["artifacts/checks/repro.py"])

    def test_failed_run_keeps_artifact_and_original_exit_code(self):
        result = self.run_cli("--artifact", "checks/repro.py", exit_code=7)
        _, record = self.records(result, expected_exit=7)
        self.assertEqual(record["status"], "failed")
        self.assertEqual(record["artifacts"], ["artifacts/checks/repro.py"])


if __name__ == "__main__":
    unittest.main()
