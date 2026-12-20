"""Find the latest run of every bench and parse it."""

import os

from nightly_report.junit import parse_file


def latest_run(bench_dir):
    runs = [d for d in os.listdir(bench_dir) if d.startswith("run-")]
    if not runs:
        return None
    return sorted(runs)[-1]


def collect(results_dir):
    """Return {bench: (run_id, [TestResult, ...])} for the latest run of each bench."""
    collected = {}
    for bench in sorted(os.listdir(results_dir)):
        bench_dir = os.path.join(results_dir, bench)
        if not os.path.isdir(bench_dir):
            continue
        run_id = latest_run(bench_dir)
        if run_id is None:
            continue
        run_dir = os.path.join(bench_dir, run_id)
        results = []
        for file in os.listdir(run_dir):
            if file.endswith(".xml"):
                results += parse_file(os.path.join(run_dir, file), bench)
        collected[bench] = (run_id, results)
    return collected
