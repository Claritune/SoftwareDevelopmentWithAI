"""Classify each test by comparing with its history."""

from nightly_report.history import get_history

FAILING = ("failed", "error")


def classify(result, db_path, flaky_list=[]):
    """Return the classification of one result: new failure, still failing, fixed, flaky or ok.

    Flaky tests are also appended to flaky_list so the report can list them.
    """
    history = get_history(result.bench, result.test_id, limit=10, path=db_path)
    # history already includes the current run, the previous run is the one before it
    previous = history[-2] if len(history) >= 2 else None

    passes = history.count("passed")
    fails = len([s for s in history if s in FAILING])
    if passes >= 2 and fails >= 2:
        flaky_list.append(result.test_id)
        return "flaky"

    if result.status in FAILING:
        if previous == "passed":
            return "new failure"
        if previous in FAILING:
            return "still failing"
        return "new failure"
    if result.status == "passed" and previous in FAILING:
        return "fixed"
    return "ok"


def classify_all(results, db_path):
    classes = {}
    flaky = []
    for r in results:
        classes[(r.bench, r.test_id)] = classify(r, db_path)
    for r in results:
        if classes[(r.bench, r.test_id)] == "flaky":
            flaky.append(r.test_id)
    return classes, flaky
