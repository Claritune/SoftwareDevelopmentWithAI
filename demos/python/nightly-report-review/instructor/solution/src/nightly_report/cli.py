"""nightly-report: collect last night's results and post the summary."""

import argparse
from pathlib import Path

from nightly_report import collect, flaky, history, notify, report


def read_benches(path: Path) -> list[str]:
    if not path.exists():
        return []
    return [line.strip() for line in path.read_text().splitlines() if line.strip()]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="nightly-report")
    parser.add_argument("results_dir")
    parser.add_argument("--db", default=history.DB_PATH)
    parser.add_argument("--benches", default="benches.txt", help="benches expected every night")
    parser.add_argument("--dry-run", action="store_true", help="print instead of posting")
    args = parser.parse_args(argv)

    collected = collect.collect(args.results_dir, read_benches(Path(args.benches)))
    conn = history.connect(args.db)
    try:
        for bench, run in collected.items():
            if run.run_id:
                history.record_run(conn, bench, run.run_id, run.results)
        all_results = [r for run in collected.values() for r in run.results]
        classes, flaky_tests = flaky.classify_all(conn, all_results)
    finally:
        conn.close()

    summary = report.build_summary(collected, classes, flaky_tests)
    print(summary)
    notify.post(summary, dry_run=args.dry_run)
    return 0 if report.night_status(collected) == "GREEN" else 1


if __name__ == "__main__":
    raise SystemExit(main())
