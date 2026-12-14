import json
import tempfile
import unittest
from pathlib import Path

from codex_evidence import archive_codex_sessions


class CodexSessionArchiveTests(unittest.TestCase):
    def write_session(self, home, session_id, parent=None):
        folder = home / "sessions" / "2026" / "11" / "23"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"rollout-test-{session_id}.jsonl"
        source = "exec" if parent is None else {
            "subagent": {"thread_spawn": {"parent_thread_id": parent}}
        }
        lines = [
            {"type": "session_meta", "payload": {"id": session_id, "source": source}},
            {"type": "response_item", "payload": {"type": "function_call",
                                                     "name": "exec_command",
                                                     "arguments": "xcodebuild test"}},
            {"type": "event_msg", "payload": {"type": "approval_decision",
                                                 "decision": "allow"}},
        ]
        path.write_text("\n".join(json.dumps(item) for item in lines) + "\n")
        return path

    def test_archives_only_linked_codex_sessions(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / "codex"
            root = "11111111-1111-1111-1111-111111111111"
            child = "22222222-2222-2222-2222-222222222222"
            grandchild = "33333333-3333-3333-3333-333333333333"
            unrelated = "44444444-4444-4444-4444-444444444444"
            originals = {
                root: self.write_session(home, root),
                child: self.write_session(home, child, root),
                grandchild: self.write_session(home, grandchild, child),
                unrelated: self.write_session(home, unrelated),
            }
            evidence = Path(temp) / "evidence"
            manifest_path = archive_codex_sessions(
                f"session id: {root}\n", evidence, started_at=0, codex_home=home,
            )
            manifest = json.loads(manifest_path.read_text())
            self.assertEqual(manifest["status"], "captured")
            self.assertEqual(manifest["root_session_id"], root)
            self.assertEqual({x["session_id"] for x in manifest["sessions"]},
                             {root, child, grandchild})
            for session_id in (root, child, grandchild):
                self.assertEqual((evidence / "codex-sessions" / f"{session_id}.jsonl").read_bytes(),
                                 originals[session_id].read_bytes())
            self.assertFalse((evidence / "codex-sessions" / f"{unrelated}.jsonl").exists())

    def test_marks_missing_session_as_incomplete(self):
        with tempfile.TemporaryDirectory() as temp:
            evidence = Path(temp) / "evidence"
            manifest_path = archive_codex_sessions(
                "no session header", evidence, 0, Path(temp) / "codex",
            )
            manifest = json.loads(manifest_path.read_text())
            self.assertEqual(manifest["status"], "incomplete")
            self.assertEqual(manifest["sessions"], [])
            self.assertTrue(manifest["warnings"])


if __name__ == "__main__":
    unittest.main()
