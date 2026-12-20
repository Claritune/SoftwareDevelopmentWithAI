"""Read-only SQLite access to url_monitor.db.

OWNER: dev-parsers. Public signatures below are frozen for wave 1; implement the
bodies (and add private helpers freely). Signature changes go through the lead.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any


def query(db_path: Path, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    """Run one statement on a read-only connection; rows as dicts keyed by column name.

    Raises FileNotFoundError if the database does not exist (never creates it) and
    ``sqlite3.Error`` for bad SQL or any write attempt.
    """
    path = Path(db_path)
    if not path.is_file():
        raise FileNotFoundError(f"database not found: {path}")
    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]
