"""Keep the files a run leaves in its checkout, before the checkout is deleted.

New files are copied, and edits and deletions are saved as a patch, both
relative to the commit the run started from. Files that Git ignores are copied
too, smallest first, within a size limit, because they can be build products.
Folders marked as caches with a CACHEDIR.TAG are skipped and summarised, since
their contents can be rebuilt. Anything else not kept is named file by file, so
"captured" means nothing outside a marked cache was lost.
"""

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlparse

IGNORED_FILE_LIMIT = 10 * 1024 * 1024
IGNORED_TOTAL_LIMIT = 100 * 1024 * 1024
# The Cache Directory Tagging Specification: a file named CACHEDIR.TAG that
# starts with this line marks its folder as a cache (SwiftPM writes one).
CACHEDIR_SIGNATURE = b"Signature: 8a477f597d28d172789f06886806bc55"


def is_tagged_cache(folder: Path, root: Path) -> bool:
    """Whether the folder, inside the checkout, holds a valid CACHEDIR.TAG."""
    try:
        if not folder.resolve().is_relative_to(root):
            return False
        descriptor = os.open(folder / "CACHEDIR.TAG", os.O_RDONLY | os.O_NOFOLLOW)
        try:
            return os.read(descriptor, len(CACHEDIR_SIGNATURE)) == CACHEDIR_SIGNATURE
        finally:
            os.close(descriptor)
    except OSError:
        return False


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
    files, ignored, not_preserved, caches = [], [], [], {}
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

            root = scratch.resolve()

            def copy(name: str, size: int | None = None) -> None:
                if name.endswith("/"):
                    problem(name, "Nested Git repository; its files were not copied")
                    return
                source, destination = scratch / name, evidence_dir / "run-files" / name
                if destination.exists() or destination.is_symlink():
                    problem(name, f"Evidence already exists: {destination}")
                    return
                try:
                    # A process the run left behind could swap a folder for a link
                    # to somewhere else; never copy from outside the checkout.
                    if not source.parent.resolve().is_relative_to(root):
                        problem(name, "Its folder leads outside the checkout; not copied")
                        return
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, destination, follow_symlinks=False)
                    if size is not None and os.lstat(destination).st_size != size:
                        destination.unlink()
                        problem(name, "Changed while it was being kept; not copied")
                        return
                    files.append(str(destination.relative_to(evidence_dir)))
                except OSError as error:
                    problem(name, error)

            for name in others():
                if name not in skip:
                    copy(name)

            # Without --directory, Git names each file inside an ignored folder.
            # Files in a marked cache are counted, not listed or copied; the
            # outermost marked folder holds them.
            tagged = {}
            for name in others("--ignored"):
                if name in skip:
                    continue
                parts = name.rstrip("/").split("/")
                for depth in range(1, len(parts)):
                    folder = "/".join(parts[:depth]) + "/"
                    if folder not in tagged:
                        tagged[folder] = is_tagged_cache(scratch / folder, root)
                    if tagged[folder]:
                        cache = caches.setdefault(folder, {"path": folder, "files": 0, "bytes": 0})
                        cache["files"] += 1
                        try:
                            cache["bytes"] += os.lstat(scratch / name).st_size
                        except OSError:
                            pass  # Only the summary's size is affected.
                        break
                else:
                    ignored.append(name)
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
                    copy(name, sizes[name])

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
        "skipped_caches": list(caches.values()),
        "not_preserved": not_preserved,
    }


# Code is quoted text, not a citation.
CODE = re.compile(r"^(```|~~~).*?^\1[^\n]*$|`[^`\n]*`", re.MULTILINE | re.DOTALL)
# Inline links, [text](target), allowing one level of brackets in the target, and
# reference definitions, [label]: target. Either target may sit in angle brackets.
LINKS = re.compile(r"\]\(\s*(?:<([^>\n]*)>|((?:[^()\s]|\([^()\s]*\))+))"
                   r"|^ {0,3}\[[^\]\n]+\]:[ \t]*(?:<([^>\n]*)>|(\S+))", re.MULTILINE)
# A line or column suffix that editors add: file.py:12 or file.py:12:3.
LOCATION = re.compile(r":\d+(?::\d+)?$")


def link_targets(message: str) -> list[str]:
    """Paths the message links to, without web links, fragments or line numbers."""
    targets = []
    for match in LINKS.finditer(CODE.sub("", message)):
        target = next((group for group in match.groups() if group is not None), "")
        if target.lower().startswith("file://"):
            target = urlparse(target).path
        # Web and mail links; "file.py:12" is a path with a line number, not a scheme.
        elif re.match(r"[a-z][a-z0-9+.-]*://|mailto:", target, re.IGNORECASE):
            continue
        target = LOCATION.sub("", unquote(target.split("#", 1)[0]))
        if target:
            targets.append(target)
    return targets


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
    for target in link_targets(message):
        path = Path(target)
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
            if name in named:
                continue
            if name in kept and os.path.islink(scratch / name):
                # A kept link shows only where it pointed; its target must be kept too.
                target = (scratch / name).resolve()
                inside = target.is_relative_to(roots[1]) and target.exists()
                relative = target.relative_to(roots[1]).as_posix() if inside else None
                if relative not in tracked and relative not in kept:
                    not_preserved.append({"path": name, "reason": "Cited in the final message, "
                                          "but it is a link whose target was not kept"})
                continue
            if name in tracked or name in kept:
                continue
            exists = os.path.lexists(scratch / name)
            cache = next((cache["path"] for cache in run_files.get("skipped_caches", [])
                          if name.startswith(cache["path"])), None)
            not_preserved.append({"path": name, "reason": "Cited in the final message but "
                                  + (f"inside the skipped cache folder {cache}" if cache
                                     else "not kept" if exists else "not in the checkout")})
    return {**run_files, "status": "incomplete" if not_preserved else "captured",
            "not_preserved": not_preserved}
