import json
import os
import subprocess
import sys
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import run_files
from runner import execute_review, report_run_files


class RunFilesTests(unittest.TestCase):
    """Files a run leaves in its checkout must outlive the checkout."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name).resolve() / "repo"
        self.repo.mkdir()
        self.evidence = Path(temp.name).resolve() / "evidence"
        self.git("init", "-q")
        self.git("config", "user.name", "Test User")
        self.git("config", "user.email", "test@example.invalid")
        (self.repo / "kept.txt").write_text("before\n")
        (self.repo / "deleted.txt").write_text("delete me\n")
        (self.repo / ".gitignore").write_text("build/\n")
        self.git("add", ".")
        self.git("commit", "-qm", "Initial commit")

    def git(self, *args, cwd=None):
        return subprocess.run(["git", "-C", str(cwd or self.repo), *args],
                              capture_output=True, text=True, check=True).stdout

    def review(self, script, **options):
        """Run a fake reviewer; return its result and the saved review record."""
        setup = "import os, subprocess, sys\nfrom pathlib import Path\n"
        result = execute_review(self.repo, "review-control",
                                [sys.executable, "-c", setup + script],
                                self.evidence, options.pop("artifacts", []), **options)
        return result, json.loads((self.evidence / "review.json").read_text())

    def test_new_files_survive_cleanup(self):
        for uncommitted in (False, True):
            with self.subTest(uncommitted=uncommitted):
                self.evidence = self.evidence.with_name(f"evidence-{uncommitted}")
                if uncommitted:
                    (self.repo / "mine.txt").write_text("already there\n")
                _, review = self.review(
                    "Path('repro dir').mkdir()\n"
                    "Path('repro dir/tést.py').write_text('fails\\n')\n",
                    include_uncommitted=uncommitted)
                # The caller's own uncommitted file is input, not output.
                self.assertEqual(review["run_files"]["files"], ["run-files/repro dir/tést.py"])
                self.assertEqual(review["run_files"]["status"], "captured")
                self.assertEqual((self.evidence / "run-files/repro dir/tést.py").read_text(), "fails\n")

    def test_edits_and_deletions_are_saved_as_an_applicable_patch(self):
        _, review = self.review("Path('kept.txt').write_text('after\\n')\nPath('deleted.txt').unlink()\n")
        self.assertEqual(review["run_files"]["patch"], "run-files.patch")
        self.git("apply", str(self.evidence / "run-files.patch"))
        self.assertEqual((self.repo / "kept.txt").read_text(), "after\n")
        self.assertFalse((self.repo / "deleted.txt").exists())

    def test_files_the_run_staged_or_committed_are_still_new(self):
        _, review = self.review(
            "Path('staged.txt').write_text('s')\nPath('committed.txt').write_text('c')\n"
            "git = lambda *a: subprocess.run(['git', *a], check=True, capture_output=True)\n"
            "git('add', 'committed.txt'); git('commit', '-m', 'x'); git('add', 'staged.txt')\n")
        self.assertEqual(sorted(review["run_files"]["files"]),
                         ["run-files/committed.txt", "run-files/staged.txt"])

    def test_source_repository_is_unchanged(self):
        before = self.git("count-objects", "-v"), self.git("ls-files", "--stage")
        self.review("Path('new.txt').write_text('x')\nPath('kept.txt').write_text('y')\n")
        self.assertEqual((self.git("count-objects", "-v"), self.git("ls-files", "--stage")), before)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_failed_run_keeps_its_files(self):
        result, review = self.review("Path('partial.txt').write_text('x')\nsys.exit(3)\n")
        self.assertEqual(result.returncode, 3)
        self.assertEqual(review["status"], "failed")
        self.assertEqual(review["run_files"]["files"], ["run-files/partial.txt"])

    def test_run_that_changes_nothing(self):
        _, review = self.review("pass")
        self.assertEqual(review["run_files"], {"status": "captured", "files": [], "patch": None,
                                               "ignored": [], "skipped_caches": [], "not_preserved": [],
                                               "cited": [],
                                               "cited_outside_checkout": []})
        self.assertFalse((self.evidence / "run-files").exists())

    def test_ignored_files_the_run_creates_are_kept(self):
        # Evidence 01505d83: a reviewer's cited results were dropped because Git ignored them.
        _, review = self.review("Path('build').mkdir()\n"
                                "Path('build/review_repro_HEAD.txt').write_text('fails')\n"
                                "Path('build/sub').mkdir()\nPath('build/sub/base.txt').write_text('passes')\n")
        self.assertEqual(review["run_files"]["ignored"], ["build/review_repro_HEAD.txt", "build/sub/base.txt"])
        self.assertEqual(sorted(review["run_files"]["files"]),
                         ["run-files/build/review_repro_HEAD.txt", "run-files/build/sub/base.txt"])
        self.assertEqual(review["run_files"]["status"], "captured")
        self.assertEqual((self.evidence / "run-files/build/review_repro_HEAD.txt").read_text(), "fails")

    def test_ignored_files_over_the_limits_are_named_one_by_one(self):
        with patch("run_files.IGNORED_FILE_LIMIT", 10), patch("run_files.IGNORED_TOTAL_LIMIT", 12):
            _, review = self.review(
                "Path('build').mkdir()\n"
                "Path('build/a-huge.o').write_text('x' * 11)\n"   # over the per-file limit
                "Path('build/b.txt').write_text('x' * 7)\n"       # over what is left
                "Path('build/c.txt').write_text('x' * 6)\n"       # kept: 11 of 12 bytes
                "Path('build/d.txt').write_text('x' * 5)\n")      # kept: smallest first
        record = review["run_files"]
        self.assertEqual(sorted(record["files"]), ["run-files/build/c.txt", "run-files/build/d.txt"])
        self.assertEqual(record["status"], "incomplete")
        self.assertEqual(sorted(x["path"] for x in record["not_preserved"]),
                         ["build/a-huge.o", "build/b.txt"])

    def test_terminal_summary_says_what_the_record_says(self):
        # Evidence c009948: the terminal said ignored files were "not kept" while the record said "captured".
        for limit, status, lost in ((100, "captured", []), (10, "incomplete", ["build/big.txt"])):
            with self.subTest(status=status):
                self.evidence = self.evidence.with_name(f"evidence-{status}")
                with patch("run_files.IGNORED_FILE_LIMIT", limit):
                    _, review = self.review("Path('build').mkdir()\n"
                                            "Path('build/big.txt').write_text('x' * 11)\n"
                                            "Path('build/small.txt').write_text('x')\n")
                out, err = io.StringIO(), io.StringIO()
                report_run_files(review["run_files"], out, err)
                self.assertEqual(review["run_files"]["status"], status)
                self.assertIn(f"Run files: {status}\n", out.getvalue())
                self.assertEqual([line.split(": ")[1] for line in err.getvalue().splitlines()], lost)

    def test_marked_cache_folders_are_summarised_not_copied(self):
        # Evidence a93ae2ff, 5bcf0a8d: SwiftPM's .build filled the 100 MB budget and the run
        # was "incomplete", though the only useful file, a cited reproduction test, was kept.
        tag = run_files.CACHEDIR_SIGNATURE.decode()
        with patch("run_files.IGNORED_TOTAL_LIMIT", 100):
            _, review = self.review(
                "for folder in ('build/pkg/.build/out/deep', 'build/fake'):\n"
                "    Path(folder).mkdir(parents=True)\n"
                f"Path('build/pkg/.build/CACHEDIR.TAG').write_text('{tag}\\n# by SwiftPM\\n')\n"
                f"Path('build/pkg/.build/out/deep/CACHEDIR.TAG').write_text('{tag}')\n"
                "Path('build/pkg/.build/out/deep/module.pcm').write_text('x' * 30)\n"
                "Path('build/fake/CACHEDIR.TAG').write_text('Signature: not a cache')\n"
                "Path('build/repro.txt').write_text('fails')\n"
                "print('[r](build/repro.txt) [c](build/pkg/.build/out/deep/module.pcm)')\n")
        record = review["run_files"]
        size = len(tag) + len("\n# by SwiftPM\n") + len(tag) + 30
        self.assertEqual(record["skipped_caches"], [{"path": "build/pkg/.build/", "files": 3, "bytes": size}])
        # A tag without the signature marks nothing, and cache files are not listed one by one.
        self.assertEqual(sorted(record["ignored"]), ["build/fake/CACHEDIR.TAG", "build/repro.txt"])
        self.assertEqual(sorted(record["files"]), ["run-files/build/fake/CACHEDIR.TAG", "run-files/build/repro.txt"])
        self.assertFalse((self.evidence / "run-files/build/pkg").exists())
        # A cited file inside a skipped cache is still a loss.
        self.assertEqual(record["not_preserved"], [{
            "path": "build/pkg/.build/out/deep/module.pcm",
            "reason": "Cited in the final message but inside the skipped cache folder build/pkg/.build/"}])
        self.assertEqual(record["status"], "incomplete")
        out = io.StringIO()
        report_run_files(record, out, io.StringIO())
        self.assertIn("Cache folder not kept (marked with CACHEDIR.TAG): build/pkg/.build/ (3 files", out.getvalue())

    def test_a_skipped_cache_alone_leaves_the_run_captured(self):
        tag = run_files.CACHEDIR_SIGNATURE.decode()
        with patch("run_files.IGNORED_TOTAL_LIMIT", 10):
            _, review = self.review("Path('build/.build').mkdir(parents=True)\n"
                                    f"Path('build/.build/CACHEDIR.TAG').write_text('{tag}')\n"
                                    "Path('build/.build/big.o').write_text('x' * 50)\n"
                                    "Path('build/repro.txt').write_text('fails')\n"
                                    "print('[r](build/repro.txt)')\n")
        self.assertEqual(review["run_files"]["files"], ["run-files/build/repro.txt"])
        self.assertEqual(review["run_files"]["status"], "captured")

    def test_a_cache_tag_that_links_elsewhere_marks_nothing(self):
        # Opening the tag must not follow a link, even to a valid tag outside the checkout.
        outside = self.evidence.with_name("outside-tag")
        outside.write_text(run_files.CACHEDIR_SIGNATURE.decode())
        _, review = self.review("Path('build').mkdir()\n"
                                f"os.symlink({str(outside)!r}, 'build/CACHEDIR.TAG')\n"
                                "Path('build/result.txt').write_text('x')\n")
        self.assertEqual(review["run_files"]["skipped_caches"], [])
        self.assertIn("run-files/build/result.txt", review["run_files"]["files"])

    def test_folder_swapped_for_an_outside_link_is_not_copied(self):
        # A process the run left behind replaces a folder after the files were listed.
        outside = self.repo.parent / "outside"
        outside.mkdir()
        (outside / "result.txt").write_text("pp")  # the same size, so only the path gives it away
        (self.repo / "build").mkdir()
        (self.repo / "build/a.txt").write_text("x")
        (self.repo / "build/later").mkdir()
        (self.repo / "build/later/result.txt").write_text("yy")
        copy = run_files.shutil.copy2

        def swap_then_copy(source, destination, **options):
            if Path(source).name == "a.txt":
                import shutil
                shutil.rmtree(self.repo / "build/later")
                os.symlink(outside, self.repo / "build/later")
            return copy(source, destination, **options)

        with patch("run_files.shutil.copy2", side_effect=swap_then_copy):
            record = run_files.save_run_files(self.repo, self.git("rev-parse", "HEAD").strip(),
                                              self.evidence)
        self.assertFalse((self.evidence / "run-files/build/later/result.txt").exists())
        self.assertEqual([x["path"] for x in record["not_preserved"]], ["build/later/result.txt"])

    def test_nested_repository_in_an_ignored_folder_is_reported(self):
        _, review = self.review("Path('build').mkdir()\n"
                                "subprocess.run(['git', 'clone', '-q', '.', 'build/copy'], check=True)\n")
        self.assertEqual(review["run_files"]["status"], "incomplete")
        self.assertEqual([x["path"] for x in review["run_files"]["not_preserved"]], ["build/copy/"])

    def test_ignored_file_that_grows_after_sizing_is_not_kept(self):
        (self.repo / "build").mkdir()
        (self.repo / "build/log.txt").write_text("x")
        copy = run_files.shutil.copy2

        def grow_then_copy(source, destination, **options):
            Path(source).write_text("x" * 100)
            return copy(source, destination, **options)

        with patch("run_files.shutil.copy2", side_effect=grow_then_copy):
            record = run_files.save_run_files(self.repo, self.git("rev-parse", "HEAD").strip(),
                                              self.evidence)
        self.assertFalse((self.evidence / "run-files/build/log.txt").exists())
        self.assertEqual([x["path"] for x in record["not_preserved"]], ["build/log.txt"])

    def test_cited_files_must_be_in_the_evidence(self):
        cases = (
            ("[r](build/result.txt) [t](kept.txt:3) [w](https://example.com/x.txt) [a](#top)",
             "Path('build').mkdir()\nPath('build/result.txt').write_text('x')\n", []),
            ("[gone](gone.txt#L2) [kept](new.txt) [never](never.py:361) [m](mailto:a@example.invalid)",
             "Path('gone.txt').write_text('x')\nPath('gone.txt').unlink()\nPath('new.txt').write_text('x')\n",
             ["gone.txt", "never.py"]),
            ("[abs](<{checkout}/re port.txt:12>) [outside](/etc/hosts)",
             "", ["re port.txt"]),
            # Links inside code are quoted text; empty links and section anchors are not files.
            ("`[c](code.txt)`\n```\n[f](fenced.txt)\n```\n[e](<>) [s](kept.txt#usage) [p](report(1).txt)",
             "Path('report(1).txt').write_text('x')\n", []),
            ("[u](file://{checkout}/via-url.txt) [r][ref]\n\n[ref]: by-reference.txt",
             "", ["via-url.txt", "by-reference.txt"]),
            ("[d](dangling) [o](outward) [i](inward)",
             f"os.symlink('missing', 'dangling')\nos.symlink('/etc/hosts', 'outward')\n"
             "os.symlink('kept.txt', 'inward')\n", ["dangling", "outward"]),
        )
        for number, (message, script, missing) in enumerate(cases):
            with self.subTest(message=message):
                self.evidence = self.evidence.with_name(f"evidence-{number}")
                _, review = self.review(script + f"print({message!r}.replace('{{checkout}}', os.getcwd()))\n")
                record = review["run_files"]
                self.assertEqual([x["path"] for x in record["not_preserved"]], missing)
                self.assertEqual(record["status"], "incomplete" if missing else "captured")
                self.assertEqual(record["cited_outside_checkout"], ["/etc/hosts"] if number == 2 else [])

    def test_a_failing_cited_check_keeps_the_record(self):
        with patch("runner.check_cited_files", side_effect=TypeError("bad link")):
            _, review = self.review("Path('new.txt').write_text('x')\n")
        self.assertEqual(review["run_files"]["files"], ["run-files/new.txt"])
        self.assertEqual(review["run_files"]["status"], "incomplete")

    def test_cited_requested_artifact_counts_as_kept(self):
        _, review = self.review("Path('asked.txt').write_text('x')\nprint('[a](asked.txt)')\n",
                                artifacts=[Path("asked.txt")])
        self.assertEqual(review["run_files"]["status"], "captured")
        self.assertEqual(review["run_files"]["cited"], ["asked.txt"])

    def test_symlink_is_kept_as_a_link_without_reading_its_target(self):
        secret = self.repo.parent / "outside.txt"
        secret.write_text("private\n")
        self.review(f"os.symlink({str(secret)!r}, 'link.txt')\n")
        saved = self.evidence / "run-files/link.txt"
        self.assertTrue(saved.is_symlink())
        self.assertEqual(os.readlink(saved), str(secret))

    def test_nested_repository_is_reported_as_not_preserved(self):
        _, review = self.review("subprocess.run(['git', 'clone', '-q', '.', 'base-copy'], check=True)\n")
        self.assertEqual(review["run_files"]["status"], "incomplete")
        self.assertEqual([x["path"] for x in review["run_files"]["not_preserved"]], ["base-copy/"])

    def test_one_copy_failure_is_separate_from_the_review_result(self):
        result, review = self.review(
            "Path('good.txt').write_text('x')\nPath('locked.txt').write_text('x')\nos.chmod('locked.txt', 0)\n")
        self.assertEqual((result.returncode, review["status"]), (0, "completed"))
        self.assertEqual(review["run_files"]["status"], "incomplete")
        self.assertEqual(review["run_files"]["files"], ["run-files/good.txt"])
        self.assertEqual([x["path"] for x in review["run_files"]["not_preserved"]], ["locked.txt"])

    def test_broken_checkout_is_reported_not_raised(self):
        _, review = self.review("import shutil\nshutil.rmtree('.git')\n", include_uncommitted=True)
        self.assertEqual(review["status"], "completed")
        self.assertEqual(review["run_files"]["status"], "incomplete")
        self.assertTrue(review["run_files"]["not_preserved"])

    def test_requested_artifact_is_not_saved_twice(self):
        _, review = self.review("Path('asked.txt').write_text('x')\nPath('extra.txt').write_text('x')\n",
                                artifacts=[Path("asked.txt")])
        self.assertEqual(review["artifacts"], ["asked.txt"])
        self.assertEqual(review["run_files"]["files"], ["run-files/extra.txt"])

    def test_files_are_saved_even_if_session_capture_fails(self):
        with patch("runner.archive_codex_sessions", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.review("Path('new.txt').write_text('x')\n", capture_codex_sessions=True)
        self.assertTrue((self.evidence / "run-files/new.txt").exists())

    def test_redirected_worktree_does_not_read_outside_the_checkout(self):
        outside = self.repo.parent / "outside"
        outside.mkdir()
        (outside / "private.txt").write_text("private\n")
        _, review = self.review(
            f"subprocess.run(['git', 'config', 'core.worktree', {str(outside)!r}], check=True)\n"
            "Path('mine.txt').write_text('x')\n", include_uncommitted=True)
        self.assertEqual(review["run_files"]["files"], ["run-files/mine.txt"])
        self.assertIsNone(review["run_files"]["patch"])

    def test_requested_artifact_wins_a_name_collision_and_the_record_survives(self):
        _, review = self.review(
            "Path('run-files.patch').write_text('requested')\nPath('kept.txt').write_text('after')\n"
            "Path('run-files').mkdir()\nPath('run-files/a.txt').write_text('requested')\n"
            "Path('a.txt').write_text('other')\n",
            artifacts=[Path("run-files.patch"), Path("run-files/a.txt")])
        self.assertEqual((self.evidence / "run-files.patch").read_text(), "requested")
        self.assertEqual((self.evidence / "run-files/a.txt").read_text(), "requested")
        self.assertEqual(review["artifacts"], ["run-files.patch", "run-files/a.txt"])
        self.assertEqual(review["run_files"]["status"], "incomplete")
        self.assertEqual([x["path"] for x in review["run_files"]["not_preserved"]],
                         ["a.txt", "run-files.patch"])

    def test_requested_dangling_link_is_still_kept(self):
        _, review = self.review("os.symlink('missing-target', 'link.txt')\n", artifacts=[Path("link.txt")])
        self.assertEqual(review["missing_artifacts"], ["link.txt"])
        self.assertEqual(review["run_files"]["files"], ["run-files/link.txt"])

    def test_invalid_requested_artifact_does_not_lose_other_files(self):
        with self.assertRaises(ValueError):
            self.review("Path('folder').mkdir()\nPath('folder/new.txt').write_text('x')\n",
                        artifacts=[Path("folder")])
        self.assertTrue((self.evidence / "run-files/folder/new.txt").exists())

    def test_changed_submodule_is_reported_and_unchanged_one_is_not(self):
        library = self.repo.parent / "library"
        library.mkdir()
        self.git("init", "-q", cwd=library)
        (library / "lib.txt").write_text("lib\n")
        self.git("add", ".", cwd=library)
        self.git("-c", "user.name=T", "-c", "user.email=t@example.invalid",
                 "commit", "-qm", "lib", cwd=library)
        allow = ("-c", "protocol.file.allow=always")
        self.git(*allow, "submodule", "add", "-q", str(library), "sub")
        self.git("commit", "-qm", "Add submodule")
        fetch = ("subprocess.run(['git', '-c', 'protocol.file.allow=always', 'submodule', "
                 "'update', '--init', '-q'], check=True)\n")
        cases = (("", []), ("Path('sub/new.txt').write_text('x')\n", ["sub"]),
                 ("Path('sub/lib.txt').write_text('x')\n", ["sub"]))
        for number, (change, expected) in enumerate(cases):
            with self.subTest(change=change):
                self.evidence = self.evidence.with_name(f"evidence-{number}")
                _, review = self.review(fetch + change, include_uncommitted=True)
                self.assertEqual([x["path"] for x in review["run_files"]["not_preserved"]], expected)


if __name__ == "__main__":
    unittest.main()
