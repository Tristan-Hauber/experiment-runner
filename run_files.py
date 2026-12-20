"""Keep the files a run leaves in its checkout, before the checkout is deleted.

New files are copied, and edits and deletions are saved as a patch, both
relative to the commit the run started from. Files that Git ignores are copied
too, smallest first, within a size limit, because they can be build products.
Anything not kept is named file by file, so "captured" means nothing was lost.
"""

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import unquote

IGNORED_FILE_LIMIT = 10 * 1024 * 1024
IGNORED_TOTAL_LIMIT = 100 * 1024 * 1024


def save_run_files(
    scratch: Path,
    start_commit: str,
    evidence_dir: Path,
    already_saved: list[Path] | None = None,
    ignored_file_limit: int | None = None,
    ignored_total_limit: int | None = None,
) -> dict:
    """Save what the run created or changed, and describe the outcome.

    Problems are reported in the returned record, not raised: failing to keep
    a file says nothing about whether the run itself succeeded.
    """
    ignored_file_limit = IGNORED_FILE_LIMIT if ignored_file_limit is None else ignored_file_limit
    ignored_total_limit = IGNORED_TOTAL_LIMIT if ignored_total_limit is None else ignored_total_limit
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

            def copy(name: str) -> None:
                if name.endswith("/"):
                    problem(name, "Nested Git repository; its files were not copied")
                    return
                destination = evidence_dir / "run-files" / name
                if destination.exists() or destination.is_symlink():
                    problem(name, f"Evidence already exists: {destination}")
                    return
                try:
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(scratch / name, destination, follow_symlinks=False)
                    files.append(str(destination.relative_to(evidence_dir)))
                except OSError as error:
                    problem(name, error)

            for name in others():
                if name not in skip:
                    copy(name)

            # Without --directory, Git names each file inside an ignored folder.
            ignored = [name for name in others("--ignored") if name not in skip]
            sizes = {}
            for name in ignored:
                try:
                    sizes[name] = 0 if name.endswith("/") else os.lstat(scratch / name).st_size
                except OSError as error:
                    problem(name, error)
            # Smallest first, so a few large build products can't crowd out results.
            budget = ignored_total_limit
            for name in sorted(sizes, key=lambda name: (sizes[name], name)):
                if sizes[name] > ignored_file_limit:
                    problem(name, f"Git-ignored and {sizes[name]} bytes, over the "
                                  f"{ignored_file_limit}-byte limit per file")
                elif sizes[name] > budget:
                    problem(name, f"Git-ignored, and the {ignored_total_limit}-byte limit "
                                  "for ignored files was reached")
                else:
                    budget -= sizes[name]
                    copy(name)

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
    except (OSError, subprocess.SubprocessError) as error:
        problem(None, error)

    return {
        "status": "incomplete" if not_preserved else "captured",
        "files": files,
        "patch": patch_name,
        "ignored": ignored,
        "not_preserved": not_preserved,
    }


# A Markdown link target, optionally in angle brackets: [text](target).
LINK = re.compile(r"\]\(\s*(?:<([^>]*)>|([^)\s]+))")
# A line or column suffix that editors add: file.py:12, file.py:12:3, file.py#L12-L14.
LOCATION = re.compile(r"(?::\d+(?::\d+)?|#L\d+(?:-L?\d+)?)$")


def check_cited_files(message: str, scratch: Path, start_commit: str, run_files: dict,
                      artifacts: list[Path] | None = None) -> dict:
    """Report files the reviewer's message links to that the evidence can't show.

    A cited file is covered when the repository has it at the start commit (the
    patch records any edit), when it was kept under run-files/, or when it was
    saved as a requested artifact. Links to files outside the checkout can't be
    checked, so they are listed as such; web and mail links are skipped.
    """
    # The checkout may be reached through a symlink (/var is /private/var on macOS).
    roots = [Path(os.path.abspath(scratch)), scratch.resolve()]
    cited, outside = [], []
    for match in LINK.finditer(message):
        target = unquote(match.group(1) or match.group(2))
        # Web and mail links; "file.py:12" is a path with a line number, not a scheme.
        if re.match(r"[a-z][a-z0-9+.-]*://|mailto:", target, re.IGNORECASE) or target.startswith("#"):
            continue
        path = Path(LOCATION.sub("", target))
        # Normalise without following links, so a cited link inside the checkout counts.
        candidate = Path(os.path.normpath(path if path.is_absolute() else roots[0] / path))
        for root in roots:
            if candidate != root and candidate.is_relative_to(root):
                name = candidate.relative_to(root).as_posix()
                if name not in cited:
                    cited.append(name)
                break
        else:
            if str(candidate) not in outside:
                outside.append(str(candidate))
    run_files = {**run_files, "cited": cited, "cited_outside_checkout": outside}
    if not cited:
        return run_files

    not_preserved = list(run_files["not_preserved"])
    try:
        listing = subprocess.run(
            ["git", "-C", str(scratch), f"--work-tree={scratch}",
             "ls-tree", "-r", "-z", "--name-only", start_commit],
            capture_output=True, check=True).stdout
    except (OSError, subprocess.SubprocessError) as error:
        detail = getattr(error, "stderr", None)
        reason = detail.decode(errors="replace").strip() if detail else str(error)
        not_preserved.append({"path": None, "reason": f"Cited files not checked: {reason}"})
    else:
        tracked = {os.fsdecode(name) for name in listing.split(b"\0") if name}
        kept = ({name.removeprefix("run-files/") for name in run_files["files"]}
                | {Path(path).as_posix() for path in artifacts or []})
        named = {item["path"] for item in not_preserved}
        for name in cited:
            if name in tracked or name in kept or name in named:
                continue
            exists = os.path.lexists(scratch / name)
            not_preserved.append({"path": name, "reason": "Cited in the final message but "
                                  + ("not kept" if exists else "not in the checkout")})
    return {**run_files, "status": "incomplete" if not_preserved else "captured",
            "not_preserved": not_preserved}
