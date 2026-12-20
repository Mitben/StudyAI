"""Per-visitor isolated SQLite demo workspace manager.

Each visitor receives a cryptographically random 32-char hex workspace ID
stored in an HTTP-only signed Flask session cookie. That ID maps strictly to
`DEMO_WORKSPACES_DIR/<workspace_id>.db`.

Properties:
  - Visitor A's changes can NEVER affect Visitor B's workspace.
  - Cloning from the template DB uses SQLite's online `backup()` API for atomic,
    corruption-free copies.
  - Stale workspaces expire automatically after `DEMO_WORKSPACE_TTL_HOURS`.
  - Total active workspaces are capped at `DEMO_MAX_WORKSPACES` to protect disk space.
  - Production databases are completely outside this directory and never touched.
"""

import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

from database.db import init_db
from database.seed import seed_demo_data
from security import is_valid_workspace_id

_lock = threading.Lock()
_last_cleanup_ts = 0.0
_CLEANUP_INTERVAL_SECONDS = 300  # Run cleanup at most once every 5 minutes


def ensure_template_db(template_path: Path, force_reseed: bool = False) -> Path:
    """Create and seed the read-only engineering demo template DB if missing."""
    target = Path(template_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    init_db(target)
    seed_demo_data(target, force_reset=force_reseed)
    return target


def _clone_sqlite(source_path: Path, dest_path: Path) -> None:
    """Atomically copy `source_path` SQLite DB into `dest_path`."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest_path.with_suffix(".db.tmp")
    src_conn = sqlite3.connect(str(source_path))
    dst_conn = sqlite3.connect(str(tmp_path))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()
    os.replace(str(tmp_path), str(dest_path))


def cleanup_stale_workspaces(
    workspaces_dir: Path,
    ttl_hours: int,
    max_workspaces: int,
    force: bool = False,
) -> int:
    """Delete expired or excess visitor demo SQLite files. Returns count removed."""
    global _last_cleanup_ts
    now = time.time()
    if not force and (now - _last_cleanup_ts) < _CLEANUP_INTERVAL_SECONDS:
        return 0

    workspaces_dir = Path(workspaces_dir)
    if not workspaces_dir.exists():
        _last_cleanup_ts = now
        return 0

    _last_cleanup_ts = now
    cutoff = now - (ttl_hours * 3600)
    removed = 0

    files = []
    for entry in workspaces_dir.iterdir():
        if entry.is_file() and entry.suffix == ".db" and is_valid_workspace_id(entry.stem):
            try:
                mtime = entry.stat().st_mtime
            except OSError:
                continue
            if mtime < cutoff:
                try:
                    entry.unlink(missing_ok=True)
                    removed += 1
                except OSError:
                    pass
            else:
                files.append((mtime, entry))

    # Enforce hard cap by removing oldest active workspaces first
    if len(files) > max_workspaces:
        files.sort(key=lambda item: item[0])  # oldest first
        excess = len(files) - max_workspaces
        for _, path in files[:excess]:
            try:
                path.unlink(missing_ok=True)
                removed += 1
            except OSError:
                pass

    return removed


def get_workspace_path(workspaces_dir: Path, workspace_id: str) -> Path:
    """Return the validated filesystem path for a visitor workspace DB."""
    if not is_valid_workspace_id(workspace_id):
        raise ValueError("Invalid demo workspace identifier.")
    base = Path(workspaces_dir).resolve()
    candidate = (base / f"{workspace_id}.db").resolve()
    if candidate.parent != base:
        raise ValueError("Workspace path escaped demo directory.")
    return candidate


def create_or_get_workspace(
    workspace_id: Optional[str],
    template_path: Path,
    workspaces_dir: Path,
    ttl_hours: int = 24,
    max_workspaces: int = 500,
) -> tuple[str, Path]:
    """Return a valid (workspace_id, db_path), cloning from template if needed."""
    with _lock:
        ensure_template_db(template_path)
        cleanup_stale_workspaces(workspaces_dir, ttl_hours, max_workspaces)

        valid_id = workspace_id if is_valid_workspace_id(workspace_id) else uuid.uuid4().hex
        db_path = get_workspace_path(workspaces_dir, valid_id)

        if not db_path.exists():
            # If the directory is already at capacity, evict the oldest workspace first
            cleanup_stale_workspaces(workspaces_dir, ttl_hours, max_workspaces - 1, force=True)
            _clone_sqlite(template_path, db_path)
        else:
            # Touch mtime so active visitors' workspaces do not expire mid-session
            try:
                os.utime(str(db_path), None)
            except OSError:
                pass

        return valid_id, db_path


def reset_visitor_workspace(
    workspace_id: Optional[str],
    template_path: Path,
    workspaces_dir: Path,
) -> tuple[str, Path]:
    """Restore ONLY this visitor's demo workspace back to the engineering sample data."""
    with _lock:
        ensure_template_db(template_path)
        valid_id = workspace_id if is_valid_workspace_id(workspace_id) else uuid.uuid4().hex
        db_path = get_workspace_path(workspaces_dir, valid_id)
        _clone_sqlite(template_path, db_path)
        return valid_id, db_path
