import json
import subprocess
import sys
import tempfile
import unittest

from pathlib import Path
from runner import *

class RepoInspectionTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name).resolve()

        self.git("init", "-q")
        self.git("config", "user.name", "Test User")
        self.git("config", "user.email", "test@example.invalid")

        (self.repo / "example.txt").write_text("Hello\n")
        self.git("add", "example.txt")
        self.git("commit", "-qm", "Initial commit")

    def git(self, *args):
        result = subprocess.run(
            ["git", "-C", str(self.repo), *args],
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout.strip()

    # Clean repository tests
    def test_clean_repository(self):
        root, commit = inspect_repo(self.repo)
        self.assertEqual(root, self.repo)
        self.assertEqual(commit, self.git("rev-parse", "HEAD"))

    # Dirty repository tests
    def test_untracked_file(self):
        (self.repo / "new.txt").write_text("Uncommitted\n")
        with self.assertRaises(ValueError):
            inspect_repo(self.repo)

    def test_modified_file(self):
        (self.repo / "example.txt").write_text("Modified\n")
        with self.assertRaises(ValueError):
            inspect_repo(self.repo)

    def test_dirty_snapshot_captures_all_states_and_leaves_original_unchanged(self):
        # Make the baseline contain a file which we subsequently delete.
        (self.repo / "deleted.txt").write_text("Delete me\n")
        (self.repo / ".gitignore").write_text("*.ignored\n")
        self.git("add", "deleted.txt", ".gitignore")
        self.git("commit", "-qm", "Add files")
        original_head = self.git("rev-parse", "HEAD")

        (self.repo / "example.txt").write_text("Staged version\n")
        self.git("add", "example.txt")
        (self.repo / "example.txt").write_text("Final unstaged version\n")
        (self.repo / "staged-new.txt").write_text("Staged new\n")
        self.git("add", "staged-new.txt")
        (self.repo / "deleted.txt").unlink()
        (self.repo / "untracked.txt").write_text("Untracked\n")
        (self.repo / "private.ignored").write_text("Ignored\n")

        before_status = self.git("status", "--porcelain", "--untracked-files=all")
        before_index = self.git("ls-files", "--stage")
        with scratch_snapshot(self.repo, original_head) as snapshot:
            self.assertEqual((snapshot / "example.txt").read_text(), "Final unstaged version\n")
            self.assertEqual((snapshot / "staged-new.txt").read_text(), "Staged new\n")
            self.assertFalse((snapshot / "deleted.txt").exists())
            self.assertEqual((snapshot / "untracked.txt").read_text(), "Untracked\n")
            self.assertFalse((snapshot / "private.ignored").exists())
            self.assertNotEqual(
                subprocess.check_output(["git", "-C", str(snapshot), "rev-parse", "HEAD"]).decode().strip(),
                original_head,
            )
            self.assertEqual(
                subprocess.check_output(["git", "-C", str(snapshot), "rev-parse", "HEAD^" ]).decode().strip(),
                original_head,
            )
            self.assertEqual(
                subprocess.check_output(["git", "-C", str(snapshot), "status", "--porcelain"]),
                b"",
            )
        self.assertFalse(snapshot.exists())
        self.assertEqual(self.git("rev-parse", "HEAD"), original_head)
        self.assertEqual(self.git("status", "--porcelain", "--untracked-files=all"), before_status)
        self.assertEqual(self.git("ls-files", "--stage"), before_index)
        self.assertEqual((self.repo / "example.txt").read_text(), "Final unstaged version\n")

    def test_execute_review_with_uncommitted_snapshot(self):
        original_head = self.git("rev-parse", "HEAD")
        (self.repo / "example.txt").write_text("Changed but not committed\n")
        (self.repo / "new.txt").write_text("Brand new\n")
        command = [sys.executable, "-c", (
            "from pathlib import Path; "
            "assert Path('example.txt').read_text() == 'Changed but not committed\\n'; "
            "assert Path('new.txt').read_text() == 'Brand new\\n'; "
            "print('snapshot verified')"
        )]
        with tempfile.TemporaryDirectory() as temp:
            evidence_dir = Path(temp) / "evidence"
            result = execute_review(
                repo=self.repo, config_name="review-control", command=command,
                evidence_dir=evidence_dir, artifact_paths=[],
                include_uncommitted=True, base=original_head,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("snapshot verified", result.stdout)
            snapshot_metadata = json.loads((evidence_dir / "snapshot.json").read_text())
            self.assertEqual(snapshot_metadata["source_commit"], original_head)
            self.assertNotEqual(snapshot_metadata["snapshot_commit"], original_head)
            self.assertIn(b"new.txt", (evidence_dir / "snapshot.patch").read_bytes())
            review = json.loads((evidence_dir / "review.json").read_text())
            self.assertEqual(review["reviewed_commit"], snapshot_metadata["snapshot_commit"])
        self.assertEqual(self.git("rev-parse", "HEAD"), original_head)
        self.assertTrue((self.repo / "new.txt").exists())

    def test_codex_session_archiving_is_optional(self):
        from unittest.mock import patch

        command = [sys.executable, "-c", (
            "import sys; "
            "print('session id: 11111111-1111-1111-1111-111111111111', "
            "file=sys.stderr)"
        )]
        with tempfile.TemporaryDirectory() as temp:
            with patch("runner.archive_codex_sessions") as archive:
                execute_review(self.repo, "review-control", command,
                               Path(temp) / "captured", [],
                               capture_codex_sessions=True)
                archive.assert_called_once()
                self.assertIn("session id:", archive.call_args.args[0])

                execute_review(self.repo, "review-control", command,
                               Path(temp) / "default", [])
                archive.assert_called_once()

    # Worktree tests
    def test_scratch_worktree_is_isolated(self):
        root, commit = inspect_repo(self.repo)
        with scratch_worktree(root, commit) as scratch:
            self.assertTrue(scratch.exists())
            self.assertNotEqual(scratch, root)

            file = scratch / "example.txt"
            self.assertEqual(file.read_text(), "Hello\n")

            # Modify the scratch checkout.
            file.write_text("Changed in scratch\n")

            # Original repository should remain unchanged.
            self.assertEqual(
                (self.repo / "example.txt").read_text(),
                "Hello\n",
            )

        # The temporary checkout should be gone.
        self.assertFalse(scratch.exists())

        # The original repository should still be clean.
        inspect_repo(self.repo)  # Should not raise an exception.

    def test_artifact_survives_worktree_cleanup(self):
        root, commit = inspect_repo(self.repo)
        with tempfile.TemporaryDirectory() as temp:
            evidence_dir = Path(temp) / "evidence"
            with scratch_worktree(root, commit) as scratch:
                reproduction = scratch / "tests" / "reproduction.swift"
                reproduction.parent.mkdir(parents=True)
                reproduction.write_text("func testRegression() {}\n")
                saved = preserve_artifact(scratch, Path("tests/reproduction.swift"), evidence_dir,)
                self.assertTrue(saved.exists())
            # Scratch should now be deleted.
            self.assertFalse(scratch.exists())
            # But our saved reproduction should remain.
            self.assertTrue(saved.exists())
            self.assertEqual(saved.read_text(), "func testRegression() {}\n",)

    def test_review_record(self):
        commit = self.git("rev-parse", "HEAD")
        with tempfile.TemporaryDirectory() as temp:
            evidence_dir = Path(temp) / "evidence"
            artifact = evidence_dir / "tests" / "reproduction.swift"
            artifact.parent.mkdir(parents=True)
            artifact.write_text("Example reproduction\n")
            record_path = write_review_record(
                evidence_dir,
                "review-reproduction",
                commit,
                [artifact],
            )
            record = json.loads(record_path.read_text())
            self.assertEqual(
                record["configuration"],
                "review-reproduction",
            )
            self.assertEqual(record["reviewed_commit"], commit)
            self.assertEqual(record["status"], "prepared")
            self.assertEqual(
                record["artifacts"],
                ["tests/reproduction.swift"],
            )
            # Recording again must not overwrite the evidence.
            with self.assertRaises(FileExistsError):
                write_review_record(
                    evidence_dir,
                    "review-control",
                    commit,
                    [],
                )

    def test_fake_review_pipeline(self):
        root, commit = inspect_repo(self.repo)
        config = load_config("review-reproduction")
        prompt = build_prompt(config)
        with tempfile.TemporaryDirectory() as temp:
            evidence_dir = Path(temp) / "evidence"
            with scratch_worktree(root, commit) as scratch:
                command = [
                    sys.executable,
                    "-c",
                    (
                        "from pathlib import Path\n"
                        "import sys\n"
                        "instructions = sys.stdin.read()\n"
                        "assert 'Back every behavioural finding' "
                        "in instructions\n"
                        "Path('reproduction.txt').write_text("
                        "'simulated reproduction\\n')\n"
                        "print('fake review complete')\n"
                    )
                ]
                result = run_command(
                    command,
                    scratch,
                    input_text=prompt
                )
                execution_path = save_command_result(
                    result,
                    evidence_dir
                )
                artifact = preserve_artifact(
                    scratch,
                    Path("reproduction.txt"),
                    evidence_dir
                )
                review_path = write_review_record(
                    evidence_dir,
                    "review-reproduction",
                    commit,
                    [artifact],
                )
            # The worktree has been removed.
            self.assertFalse(scratch.exists())
            # It's evidence survives.
            self.assertEqual(
                artifact.read_text(),
                "simulated reproduction\n"
            )
            execution = json.loads(execution_path.read_text())
            self.assertEqual(execution["exit_code"], 0)
            review = json.loads(review_path.read_text())
            self.assertEqual(
                review["reviewed_commit"],
                commit
            )
            self.assertIn(
                "fake review complete",
                (evidence_dir / "stdout.txt").read_text()
            )

    def test_fake_review_pipeline_with_composition(self):
        # Define the command before executing the pipeline.
        script = "\n".join([
            "from pathlib import Path",
            "import sys",
            "instructions = sys.stdin.read()",
            "assert 'Back every behavioural finding' in instructions",
            "Path('reproduction.txt').write_text('simulated reproduction\\n')",
            "print('fake review complete')"
        ])
        command = [
            sys.executable,
            "-c",
            script
        ]
        with tempfile.TemporaryDirectory() as temp:
            evidence_dir = Path(temp) / "evidence"
            # execute_review now manages the scratch worktree.
            result = execute_review(
                repo=self.repo,
                config_name="review-reproduction",
                command=command,
                evidence_dir=evidence_dir,
                artifact_paths=[Path("reproduction.txt")]
            )
            # The fake reviewer should succeed.
            self.assertEqual(result.returncode, 0, result.stderr)
            # The reproduction must survive cleanup.
            artifact = evidence_dir / "reproduction.txt"
            self.assertTrue(artifact.exists())
            self.assertEqual(
                artifact.read_text(),
                "simulated reproduction\n"
            )
            # Check the execution record.
            execution = json.loads(
                (evidence_dir / "execution.json").read_text()
            )
            self.assertEqual(execution["exit_code"], 0)
            self.assertEqual(execution["status"], "completed")
            # Check the review record
            review = json.loads(
                (evidence_dir / "review.json").read_text()
            )
            self.assertEqual(
                review["configuration"],
                "review-reproduction"
            )
            self.assertEqual(
                review["reviewed_commit"],
                self.git("rev-parse", "HEAD")
            )
            self.assertEqual(
                review["artifacts"],
                ["reproduction.txt"]
            )
            # Check the reviewer's output
            self.assertIn(
                "fake review complete",
                (evidence_dir / "stdout.txt").read_text()
            )
            # The original repository must remain unchanged.
            self.assertFalse(
                (self.repo / "reproduction.txt").exists()
            )
            inspect_repo(self.repo)

    def test_failed_review_preserves_evidence(self):
        command = [
            sys.executable,
            "-c",
            (
                "import sys; "
                "print('Review failed', file=sys.stderr); "
                "sys.exit(3)"
            )
        ]
        with tempfile.TemporaryDirectory() as temp:
            evidence_dir = Path(temp) / "evidence"
            result = execute_review(
                repo=self.repo,
                config_name="review-control",
                command=command,
                evidence_dir=evidence_dir,
                artifact_paths=[Path("reproduction.txt")]
            )
            self.assertEqual(result.returncode, 3)
            execution = json.loads(
                (evidence_dir / "review.json").read_text()
            )
            self.assertEqual(execution["status"], "failed")
            review = json.loads(
                (evidence_dir / "review.json").read_text()
            )
            self.assertEqual(review["artifacts"], [])
            self.assertEqual(review["status"], "failed")
            self.assertEqual(
                review["missing_artifacts"],
                ["reproduction.txt"]
            )
            self.assertIn(
                "Review failed",
                (evidence_dir / "stderr.txt").read_text()
            )

    def test_review_launch_failure_preserves_evidence(self):
        with tempfile.TemporaryDirectory() as temp:
            evidence_dir = Path(temp) / "evidence"

            # This executable deliberately does not exist.
            missing_command = [
                str(Path(temp) / "missing-executable")
            ]

            with self.assertRaises(FileNotFoundError):
                execute_review(
                    repo=self.repo,
                    config_name="review-control",
                    command=missing_command,
                    evidence_dir=evidence_dir,
                    artifact_paths=[]
                )

            # Even though launch failed, evidence should exist.
            execution_path = evidence_dir / "execution.json"
            review_path = evidence_dir / "review.json"

            self.assertTrue(execution_path.exists())
            self.assertTrue(review_path.exists())

            execution = json.loads(execution_path.read_text())
            review = json.loads(review_path.read_text())

            self.assertEqual(
                execution["status"],
                "launch_failed"
            )
            self.assertIsNone(execution["exit_code"])
            self.assertEqual(
                review["status"],
                "launch_failed"
            )
            self.assertEqual(
                execution["command"],
                missing_command
            )
            self.assertEqual(execution["error_type"], "FileNotFoundError")

if __name__ == "__main__":
    unittest.main()
