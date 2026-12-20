"""SQLite history of test results, one row per test per run."""

import sqlite3

DB_PATH = "history.db"


def connect(path=DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS results ("
        " bench TEXT, run_id TEXT, run_number INTEGER, test_id TEXT, status TEXT, duration REAL,"
        " PRIMARY KEY (bench, run_id, test_id))"
    )
    return conn


def record_run(conn, bench, run_id, results) -> None:
    """Idempotent: recording the same run twice keeps one row per test."""
    run_number = int(run_id.split("-")[1])
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO results VALUES (?, ?, ?, ?, ?, ?)",
            [(bench, run_id, run_number, r.test_id, r.status, r.duration) for r in results],
        )


def get_history(conn, bench, test_id, limit=10) -> list[str]:
    """Statuses of one test on one bench, oldest first, at most `limit` runs."""
    rows = conn.execute(
        "SELECT status FROM results WHERE bench = ? AND test_id = ? ORDER BY run_number DESC LIMIT ?",
        (bench, test_id, limit),
    ).fetchall()
    return [row[0] for row in reversed(rows)]
