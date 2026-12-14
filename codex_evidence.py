"""Optional archival of the Codex rollout files belonging to one execution.

Codex writes more complete execution traces to its own local session files
than to the terminal output, including independent sub-agent sessions.
"""

import json
import os
import re
import shutil
from pathlib import Path


SESSION_ID = re.compile(r"^session id:\s*([a-fA-F0-9-]{36})\s*$", re.MULTILINE)


def archive_codex_sessions(
    stderr: str,
    evidence_dir: Path,
    started_at: float,
    codex_home: Path | None = None,
) -> Path:
    """Copy a run's linked rollout files, without including unrelated sessions.

    Returns a manifest even if Codex's logs cannot be identified. This is a
    best-effort archive: Codex can change the format of its private log files.
    """
    if codex_home is None:
        codex_home = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex")))
    match = SESSION_ID.search(stderr)
    root_id = match.group(1) if match else None
    available = {}
    warnings = []
    if root_id is None:
        warnings.append("Codex session ID was not found in stderr")
    else:
        sessions_dir = codex_home / "sessions"
        if not sessions_dir.is_dir():
            warnings.append(f"Codex session directory is unavailable: {sessions_dir}")
        else:
            for path in sessions_dir.rglob("rollout-*.jsonl"):
                try:
                    # No older session can have started as part of this run.
                    if path.stat().st_mtime < started_at - 5:
                        continue
                    with path.open(encoding="utf-8") as source:
                        header = json.loads(source.readline())
                    if header.get("type") != "session_meta":
                        continue
                    meta = header.get("payload", {})
                    session_id = meta.get("id")
                    if not isinstance(session_id, str):
                        continue
                    origin = meta.get("source", {})
                    subagent = origin.get("subagent", {}) if isinstance(origin, dict) else {}
                    if not isinstance(subagent, dict):
                        subagent = {}
                    spawn = subagent.get("thread_spawn", {})
                    parent = spawn.get("parent_thread_id") if isinstance(spawn, dict) else None
                    available[session_id] = (path, parent)
                except (OSError, ValueError, TypeError) as error:
                    warnings.append(f"Cannot read {path}: {error}")

    linked = []
    pending = [root_id] if root_id in available else []
    if root_id is not None and root_id not in available:
        warnings.append(f"Codex root session log not found: {root_id}")
    while pending:
        session_id = pending.pop(0)
        if session_id in linked:
            continue
        linked.append(session_id)
        pending.extend(sid for sid, (_, parent) in available.items()
                       if parent == session_id and sid not in linked)

    directory = evidence_dir / "codex-sessions"
    directory.mkdir(parents=True, exist_ok=True)
    entries = []
    for session_id in linked:
        source, parent = available[session_id]
        destination = directory / f"{session_id}.jsonl"
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(f"Session evidence already exists: {destination}")
        shutil.copy2(source, destination)
        entries.append({"session_id": session_id,
                        "parent_session_id": parent,
                        "file": str(destination.relative_to(evidence_dir))})

    manifest = directory / "manifest.json"
    with manifest.open("x", encoding="utf-8") as output:
        json.dump({"status": "captured" if entries and not warnings else "incomplete",
                   "root_session_id": root_id,
                   "sessions": entries,
                   "warnings": warnings}, output, indent=2)
        output.write("\n")
    return manifest
