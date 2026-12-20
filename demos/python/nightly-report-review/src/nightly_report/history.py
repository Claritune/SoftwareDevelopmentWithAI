"""SQLite history of test results, one row per test per run."""

import sqlite3

DB_PATH = "history.db"


def connect(path=DB_PATH):
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS results ("
        " bench TEXT, run_id TEXT, test_id TEXT, status TEXT, duration REAL)"
    )
    return conn


def record_run(conn, bench, run_id, results):
    for r in results:
        conn.execute(
            f"INSERT INTO results VALUES ('{bench}', '{run_id}', '{r.test_id}', '{r.status}', {r.duration})"
        )
    conn.commit()


def get_history(bench, test_id, limit=10, path=DB_PATH):
    """Statuses of one test on one bench, oldest first, at most `limit` runs."""
    conn = sqlite3.connect(path)
    rows = conn.execute(
        f"SELECT status FROM results WHERE bench = '{bench}' AND test_id = '{test_id}' "
        f"ORDER BY CAST(SUBSTR(run_id, 5) AS INTEGER) DESC LIMIT {limit}"
    ).fetchall()
    return [row[0] for row in reversed(rows)]
