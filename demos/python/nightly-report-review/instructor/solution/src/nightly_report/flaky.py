"""Classify each test by comparing with its history.

Expects the current run to be recorded already, so the history ends with it.
"""

from nightly_report.history import get_history

FAILING = ("failed", "error")
FLAKY_WINDOW = 10
FLAKY_MIN_EACH = 2


def classify(conn, result) -> str:
    history = get_history(conn, result.bench, result.test_id, limit=FLAKY_WINDOW)
    previous = history[-2] if len(history) >= 2 else None

    passes = history.count("passed")
    fails = sum(1 for s in history if s in FAILING)
    if passes >= FLAKY_MIN_EACH and fails >= FLAKY_MIN_EACH:
        return "flaky"
    if result.status in FAILING:
        return "still failing" if previous in FAILING else "new failure"
    if result.status == "passed" and previous in FAILING:
        return "fixed"
    return "ok"


def classify_all(conn, results) -> tuple[dict, list[str]]:
    classes = {(r.bench, r.test_id): classify(conn, r) for r in results}
    flaky = sorted({test_id for (_, test_id), c in classes.items() if c == "flaky"})
    return classes, flaky
