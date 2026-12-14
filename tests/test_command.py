import json
import sys
import tempfile
import unittest

from pathlib import Path
from runner import run_command, save_command_result

class CommandTests(unittest.TestCase):

    def test_captures_command_result(self):
        with tempfile.TemporaryDirectory() as temp:
            command = [
                sys.executable,
                "-c",
                (
                    "import os, sys; "
                    "print(os.getcwd()); "
                    "print('test error', file=sys.stderr); "
                    "sys.exit(3)"
                ),
            ]
            result = run_command(command, Path(temp))
            self.assertEqual(
                result.stdout.strip(),
                str(Path(temp).resolve()),
            )
            self.assertEqual(
                result.stderr.strip(),
                "test error",
            )
            self.assertEqual(result.returncode, 3)

    def test_execution_evidence_survives(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            evidence_dir = root / "evidence"
            command = [
                sys.executable,
                "-c",
                (
                    "import sys; "
                    "print('review output'); "
                    "print('diagnostic', file=sys.stderr); "
                    "sys.exit(3)"
                ),
            ]
            # Run a command that deliberately fails.
            result = run_command(command, root)
            # Preserve its output and exit status.
            record_path = save_command_result(
                result, evidence_dir
            )
            # Read the saved execution record.
            record = json.loads(record_path.read_text())
            self.assertEqual(record["exit_code"], 3)
            self.assertEqual(record["status"], "failed")
            # Verify that both output streams were saved.
            self.assertEqual(
                (evidence_dir / record["stdout"]).read_text().strip(),
                "review output"
            )
            self.assertEqual(
                (evidence_dir / record["stderr"]).read_text().strip(),
                "diagnostic"
            )
            # Evidence must not be silently overwritten.
            with self.assertRaises(FileExistsError):
                save_command_result(result, evidence_dir)

if __name__ == "__main__":
    unittest.main()
