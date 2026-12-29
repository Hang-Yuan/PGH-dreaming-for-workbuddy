"""Open the local desktop index read-only, including checkpointed WAL databases."""
from __future__ import annotations

import sqlite3
from pathlib import Path


def open_index(path: Path):
    path = path.resolve()
    if not path.is_file():
        raise ValueError("WorkBuddy index unavailable")
    uri = path.as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True)
    try:
        db.execute("PRAGMA schema_version").fetchone()
    except sqlite3.OperationalError:
        db.close()
        # SQLite cannot create WAL sidecars on a read-only connection. Only
        # retry a checkpointed, quiescent file. Never bypass an active WAL.
        sidecars = [Path(str(path) + ext) for ext in ("-wal", "-shm", "-journal")]
        if any(p.exists() for p in sidecars):
            raise
        before = path.stat()
        db = sqlite3.connect(uri + "&immutable=1", uri=True)
        db.execute("PRAGMA schema_version").fetchone()
        if any(p.exists() for p in sidecars) or path.stat().st_mtime_ns != before.st_mtime_ns:
            db.close()
            raise
    return db
