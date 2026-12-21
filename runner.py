import argparse
import filecmp
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import uuid

from contextlib import contextmanager
from pathlib import Path

from codex_evidence import archive_codex_sessions
from run_files import check_cited_files, save_run_files

ROOT = Path(__file__).resolve().parent
CONFIG_DIR = ROOT / "configs"

def load_config(name: str) -> dict:
    path = CONFIG_DIR / f"{name}.toml"

    with path.open("rb") as file:
        config = tomllib.load(file)

    if config["adapter"] != "codex":
        raise ValueError("Unsupported adapter")

    if config["sandbox"] not in {
        "read-only",
        "workspace-write",
    }:
        raise ValueError("Unsupported sandbox")

    return config

def build_prompt(config: dict) -> str:
    instructions = []

    for filename in config["extra_instruction_files"]:
        path = ROOT / filename
        instructions.append(path.read_text(encoding="utf-8"))

    return "\n\n".join(instructions)

def inspect_repo(repo: Path, allow_uncommitted: bool = False) -> tuple[Path, str]:
    repo = repo.resolve()

    def git(*args: str) -> str:
        result = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout.strip()

    root = Path(git("rev-parse", "--show-toplevel"))
    commit = git("rev-parse", "HEAD")
    changes = git("status", "--porcelain", "--untracked-files=all")

    if changes and not allow_uncommitted:
        raise ValueError(
            "Repository has uncommitted changes. "
            "v0.1 requires a clean working tree."
        )

    return root, commit

@contextmanager
def scratch_worktree(repo: Path, commit: str):
    with tempfile.TemporaryDirectory(prefix="experiment-review-") as temp:
        scratch = Path(temp) / "checkout"
        subprocess.run(
            [
                "git", "-C", str(repo),
                "worktree", "add", "--detach",
                str(scratch), commit,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        try:
            yield scratch
        finally:
            subprocess.run(
                [
                    "git", "-C", str(repo),
                    "worktree", "remove", "--force",
                    str(scratch),
                ],
                check=True,
                capture_output=True,
                text=True,
            )

@contextmanager
def scratch_snapshot(repo: Path, commit: str):
    """Snapshot the complete non-ignored worktree in an independent clone."""
    with tempfile.TemporaryDirectory(prefix="experiment-snapshot-") as temp:
        scratch = Path(temp) / "checkout"
        subprocess.run(
            ["git", "clone", "--local", "--no-hardlinks", "--no-checkout",
             str(repo), str(scratch)],
            check=True, capture_output=True,
        )
        subprocess.run(
            ["git", "-C", str(scratch), "checkout", "--detach", commit],
            check=True, capture_output=True,
        )

        # Tracked contents at HEAD + staged + unstaged changes, including deletions.
        patch = subprocess.run(
            ["git", "-C", str(repo), "diff", "--binary", "HEAD"],
            capture_output=True, check=True,
        ).stdout
        if patch:
            subprocess.run(
                ["git", "-C", str(scratch), "apply", "--binary", "-"],
                input=patch, check=True, capture_output=True,
            )

        # Git diffs do not contain files that are not tracked or staged.
        untracked = subprocess.run(
            ["git", "-C", str(repo), "ls-files", "--others", "--exclude-standard", "-z"],
            capture_output=True, check=True,
        ).stdout
        for name in filter(None, untracked.split(b"\0")):
            relative = Path(os.fsdecode(name))
            source = repo / relative
            destination = scratch / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination, follow_symlinks=False)

        # Reject a moving source instead of silently reviewing a mixed snapshot.
        repeat_patch = subprocess.run(
            ["git", "-C", str(repo), "diff", "--binary", "HEAD"],
            capture_output=True, check=True,
        ).stdout
        repeat_untracked = subprocess.run(
            ["git", "-C", str(repo), "ls-files", "--others", "--exclude-standard", "-z"],
            capture_output=True, check=True,
        ).stdout
        if patch != repeat_patch or untracked != repeat_untracked:
            raise RuntimeError("Working tree changed while creating snapshot; retry")
        for name in filter(None, untracked.split(b"\0")):
            relative = Path(os.fsdecode(name))
            source, destination = repo / relative, scratch / relative
            if source.is_symlink():
                identical = destination.is_symlink() and os.readlink(source) == os.readlink(destination)
            else:
                identical = source.is_file() and filecmp.cmp(source, destination, shallow=False)
            if not identical:
                raise RuntimeError("Working tree changed while creating snapshot; retry")

        subprocess.run(
            ["git", "-C", str(scratch), "add", "-A"],
            check=True, capture_output=True,
        )
        subprocess.run(
            ["git", "-C", str(scratch),
             "-c", "user.name=Experiment Runner",
             "-c", "user.email=runner@example.invalid",
             "-c", "core.hooksPath=/dev/null",
             "commit", "--allow-empty", "-m", "Temporary worktree snapshot"],
            check=True, capture_output=True,
        )
        # Keep this clone independent of the original repository's Git metadata.
        subprocess.run(
            ["git", "-C", str(scratch), "remote", "remove", "origin"],
            check=True, capture_output=True,
        )
        yield scratch

def preserve_artifact(
    scratch: Path,
    relative_path: Path,
    evidence_dir: Path,
) -> Path:
    # Only accept paths inside the scratch worktree.
    if relative_path.is_absolute() or ".." in relative_path.parts:
        raise ValueError("Artifact path must be relative to scratch")
    scratch = scratch.resolve()
    source = (scratch / relative_path).resolve()
    if not source.is_relative_to(scratch) or not source.is_file():
        raise ValueError("Artifact must be an existing file inside scratch")
    # Evidence must survive scratch-worktree cleanup.
    if evidence_dir.resolve().is_relative_to(scratch):
        raise ValueError("Evidence directory cannot be inside scratch")
    destination = evidence_dir / relative_path
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"Artifact already exists: {destination}")
    shutil.copy2(source, destination)
    return destination

def write_review_record(
    evidence_dir: Path,
    configuration: str,
    commit: str,
    artifacts: list[Path],
    missing_artifacts: list[Path] | None = None,
    status: str = "prepared",
    run_files: dict | None = None,
) -> Path:
    evidence_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "configuration": configuration,
        "reviewed_commit": commit,
        "status": status,
        "artifacts": [
            str(path.relative_to(evidence_dir))
            for path in artifacts
        ],
        "missing_artifacts": [
            str(path)
            for path in (missing_artifacts or [])
        ]
    }
    if run_files is not None:
        record["run_files"] = run_files
    destination = evidence_dir / "review.json"
    with destination.open("x", encoding="utf-8") as file:
        json.dump(record, file, indent=2)
        file.write("\n")
    return destination

def run_command(command: list[str], cwd: Path, input_text: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=cwd,
        input=input_text,
        capture_output=True,
        text=True,
        check=False
        )

def save_command_result(result: subprocess.CompletedProcess[str], evidence_dir: Path) -> Path:
    evidence_dir.mkdir(parents=True, exist_ok=True)
    stdout_path = evidence_dir / "stdout.txt"
    stderr_path = evidence_dir / "stderr.txt"
    record_path = evidence_dir / "execution.json"
    # Refuse to overwrite existing execution evidence.
    for path in (stdout_path, stderr_path, record_path):
        if path.exists() or path.is_symlink():
            raise FileExistsError(f"Evidence file already exists: {path}")
    stdout_path.write_text(result.stdout, encoding="utf-8")
    stderr_path.write_text(result.stderr, encoding="utf-8")
    record = {
        "exit_code": result.returncode,
        "status": "completed" if result.returncode == 0 else "failed",
        "stdout": stdout_path.name,
        "stderr": stderr_path.name,
    }
    with record_path.open("x", encoding="utf-8") as file:
        json.dump(record, file, indent=2)
        file.write("\n")
    return record_path

def execute_review(
        repo: Path,
        config_name: str,
        command: list[str],
        evidence_dir: Path,
        artifact_paths: list[Path],
        review_request: str = "",
        include_uncommitted: bool = False,
        base: str | None = None,
        capture_codex_sessions: bool = False,
) -> subprocess.CompletedProcess[str]:
    config = load_config(config_name)
    prompt = "\n\n".join(
        part for part in [review_request, build_prompt(config)] if part
    )
    root, commit = inspect_repo(repo, allow_uncommitted=include_uncommitted)
    workspace = (scratch_snapshot(root, commit) if include_uncommitted
                 else scratch_worktree(root, commit))
    with workspace as scratch:
        reviewed_commit = subprocess.run(
            ["git", "-C", str(scratch), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()

        if base is not None:
            diff = subprocess.run(
                ["git", "-C", str(scratch), "diff", "--quiet", f"{base}...HEAD"],
                capture_output=True,
            )
            if diff.returncode == 0:
                raise ValueError("No changes to review")
            if diff.returncode != 1:
                raise RuntimeError(f"Unable to determine repository diff: {diff.stderr.decode(errors='replace')}")

        if include_uncommitted:
            evidence_dir.mkdir(parents=True, exist_ok=True)
            patch = subprocess.run(
                ["git", "-C", str(scratch), "diff", "--binary", f"{commit}..HEAD"],
                capture_output=True, check=True,
            ).stdout
            with (evidence_dir / "snapshot.patch").open("xb") as file:
                file.write(patch)
            with (evidence_dir / "snapshot.json").open("x", encoding="utf-8") as file:
                json.dump({"source_commit": commit,
                           "snapshot_commit": reviewed_commit,
                           "snapshot_patch": "snapshot.patch"}, file, indent=2)
                file.write("\n")

        started_at = time.time()
        try:
            result = run_command(
                command,
                scratch,
                input_text=prompt
            )

        except FileNotFoundError as error:
            evidence_dir.mkdir(parents=True, exist_ok=True)

            record = {
                "status": "launch_failed",
                "exit_code": None,
                "command": command,
                "error_type": type(error).__name__,
                "error": str(error)
            }

            execution_path = evidence_dir / "execution.json"

            with execution_path.open("x", encoding="utf-8") as file:
                json.dump(record, file, indent=2)
                file.write("\n")

            write_review_record(
                evidence_dir,
                config_name,
                reviewed_commit,
                artifacts=[],
                status="launch_failed"
            )

            raise

        save_command_result(result, evidence_dir)
        artifacts = []
        missing_artifacts = []
        try:
            for path in artifact_paths:
                if not (scratch / path).exists():
                    missing_artifacts.append(path)
                    continue
                saved = preserve_artifact(
                    scratch, path, evidence_dir
                )
                artifacts.append(saved)
        finally:
            # Even if a requested artifact is invalid, keep the rest before cleanup.
            run_files = save_run_files(
                scratch, reviewed_commit, evidence_dir,
                already_saved=[path.relative_to(evidence_dir) for path in artifacts],
            )
        try:
            run_files = check_cited_files(
                result.stdout, scratch, reviewed_commit, run_files,
                artifacts=[path.relative_to(evidence_dir) for path in artifacts],
            )
        except Exception as error:  # A faulty check must not cost the review its record.
            run_files = {**run_files, "status": "incomplete", "cited": [], "cited_outside_checkout": [],
                         "not_preserved": [*run_files["not_preserved"],
                                           {"path": None, "reason": f"Cited files not checked: {error!r}"}]}
        if capture_codex_sessions and config["adapter"] == "codex":
            archive_codex_sessions(result.stderr, evidence_dir, started_at)

        if result.returncode != 0:
            status = "failed"
        elif missing_artifacts:
            status = "incomplete"
        else:
            status = "completed"

        write_review_record(
            evidence_dir,
            config_name,
            reviewed_commit,
            artifacts,
            missing_artifacts=missing_artifacts,
            status=status,
            run_files=run_files,
        )

    return result

def report_run_files(run_files, out=sys.stdout, err=sys.stderr):
    """Print the run-files summary; it must say no more and no less than the record."""
    if run_files["files"] or run_files["patch"]:
        print(f"Files kept from the checkout: {len(run_files['files'])} new"
              f"{', plus a patch of edits' if run_files['patch'] else ''}", file=out)
    if run_files["ignored"]:
        print(f"Git-ignored files the run created: {len(run_files['ignored'])} "
              "(listed in review.json; any not kept are below)", file=out)
    for cache in run_files.get("skipped_caches", []):
        print(f"Cache folder not kept (marked with CACHEDIR.TAG): {cache['path']} "
              f"({cache['files']} files, {cache['bytes'] / 1e6:.1f} MB)", file=out)
    if run_files["cited_outside_checkout"]:
        print(f"Cited files outside the checkout, not checked: "
              f"{len(run_files['cited_outside_checkout'])} (listed in review.json)", file=out)
    print(f"Run files: {run_files['status']}", file=out)
    for item in run_files["not_preserved"]:
        print(f"Not kept from the checkout: {item['path'] or 'unknown files'}: {item['reason']}",
              file=err)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--repo", type=Path)
    parser.add_argument("--base", required=True)
    parser.add_argument("--include-uncommitted", action="store_true")
    parser.add_argument("--capture-codex-sessions", action="store_true")

    prompt_options = parser.add_mutually_exclusive_group()

    prompt_options.add_argument("--prompt", help="Additional task-specific review context")
    prompt_options.add_argument("--prompt-file", type=Path, help="File containing task-specific review context")

    args = parser.parse_args()

    config = load_config(args.config)

    root, _ = inspect_repo(args.repo, allow_uncommitted=args.include_uncommitted)
    if args.include_uncommitted:
        comparison_base = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--verify", f"{args.base}^{{commit}}"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
    else:
        comparison_base = args.base

    common_request = (
        (ROOT / "prompts" / "review-request.md")
        .read_text(encoding="utf-8")
        .replace("{base}", comparison_base)
    )

    if args.prompt_file is not None:
        extra_context = args.prompt_file.expanduser().read_text(encoding="utf-8")
    else:
        extra_context = args.prompt or ""

    review_request = "\n\n".join(
        part for part in (common_request, extra_context)
        if part.strip()
    )

    command = [
        "codex", "exec",
        "--sandbox", config["sandbox"],
        "-"
    ]

    evidence_dir = ROOT / "evidence" / uuid.uuid4().hex

    result = execute_review(
        repo=args.repo,
        config_name=args.config,
        command=command,
        evidence_dir=evidence_dir,
        artifact_paths=[],
        review_request=review_request,
        include_uncommitted=args.include_uncommitted,
        base=comparison_base,
        capture_codex_sessions=args.capture_codex_sessions,
    )

    print(result.stdout)
    print(f"\nEvidence: {evidence_dir}")
    report_run_files(json.loads((evidence_dir / "review.json").read_text(encoding="utf-8"))["run_files"])
    if args.capture_codex_sessions:
        archive = json.loads((evidence_dir / "codex-sessions" / "manifest.json").read_text())
        print(f"Codex session archive: {archive['status']} "
              f"({len(archive['sessions'])} sessions)")
        for warning in archive["warnings"]:
            print(f"Session archive warning: {warning}", file=sys.stderr)

    if result.returncode != 0:
        print(result.stderr)
        raise SystemExit(result.returncode)

if __name__ == "__main__":
    main()
