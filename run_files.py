"""Keep the files a run leaves in its checkout, before the checkout is deleted.

New files are copied, and edits and deletions are saved as a patch, both
relative to the commit the run started from. Files that Git ignores are named
but not copied, because they are usually large build products.
"""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def save_run_files(
    scratch: Path,
    start_commit: str,
    evidence_dir: Path,
    already_saved: list[Path] | None = None,
) -> dict:
    """Save what the run created or changed, and describe the outcome.

    Problems are reported in the returned record, not raised: failing to keep
    a file says nothing about whether the run itself succeeded.
    """
    files, ignored, not_preserved = [], [], []
    patch_name = None
    skip = {os.fspath(path) for path in (already_saved or [])}

    def problem(path: str | None, error: Exception | str) -> None:
        detail = getattr(error, "stderr", None)
        reason = detail.decode(errors="replace").strip() if detail else str(error)
        not_preserved.append({"path": path, "reason": reason})

    try:
        with tempfile.TemporaryDirectory(prefix="experiment-index-") as temp:
            # A private index holding the starting commit makes the comparison
            # independent of anything the run staged, committed or checked out,
            # and adds nothing to the repository.
            env = {**os.environ, "GIT_INDEX_FILE": str(Path(temp) / "index")}

            def git(*args: str) -> bytes:
                # The run may have changed the repository's settings. Naming the
                # worktree stops `core.worktree` from pointing this elsewhere.
                return subprocess.run(["git", "-C", str(scratch), f"--work-tree={scratch}",
                                       "-c", "core.fsmonitor=false", *args],
                                      env=env, capture_output=True, check=True).stdout

            def split(output: bytes) -> list[str]:
                return [os.fsdecode(name) for name in output.split(b"\0") if name]

            def others(*args: str) -> list[str]:
                return split(git("ls-files", "--others", "--exclude-standard", "-z", *args))

            git("read-tree", start_commit)

            for name in others():
                if name in skip:
                    continue
                if name.endswith("/"):
                    problem(name, "Nested Git repository; its files were not copied")
                    continue
                destination = evidence_dir / "run-files" / name
                if destination.exists() or destination.is_symlink():
                    problem(name, f"Evidence already exists: {destination}")
                    continue
                try:
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(scratch / name, destination, follow_symlinks=False)
                    files.append(str(destination.relative_to(evidence_dir)))
                except OSError as error:
                    problem(name, error)

            try:
                patch = git("diff", "--binary", "--no-ext-diff", "--no-textconv", "--no-color",
                            "--src-prefix=a/", "--dst-prefix=b/",
                            "--ignore-submodules=none", start_commit)
                if patch:
                    with (evidence_dir / "run-files.patch").open("xb") as output:
                        output.write(patch)
                    patch_name = "run-files.patch"
            except (OSError, subprocess.SubprocessError) as error:
                problem("run-files.patch", error)

            # A patch records only that a submodule changed, not its contents.
            submodules = {entry.split("\t", 1)[1] for entry in split(git("ls-files", "--stage", "-z"))
                          if entry.startswith("160000 ")}
            if submodules:
                changed = split(git("diff", "--name-only", "-z", "--ignore-submodules=none",
                                    start_commit))
                for name in changed:
                    if name in submodules:
                        problem(name, "Changed submodule; its files were not copied")

            ignored = others("--ignored", "--directory")
    except (OSError, subprocess.SubprocessError) as error:
        problem(None, error)

    return {
        "status": "incomplete" if not_preserved else "captured",
        "files": files,
        "patch": patch_name,
        "ignored": ignored,
        "not_preserved": not_preserved,
    }
