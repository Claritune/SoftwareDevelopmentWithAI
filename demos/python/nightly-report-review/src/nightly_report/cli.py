"""nightly-report: collect last night's results and post the summary."""

import argparse

from nightly_report import collect, flaky, history, notify, report


def main(argv=None):
    parser = argparse.ArgumentParser(prog="nightly-report")
    parser.add_argument("results_dir")
    parser.add_argument("--db", default=history.DB_PATH)
    parser.add_argument("--dry-run", action="store_true", help="print instead of posting")
    args = parser.parse_args(argv)

    collected = collect.collect(args.results_dir)

    conn = history.connect(args.db)
    for bench, (run_id, results) in collected.items():
        record_run_once = True
        if record_run_once:
            history.record_run(conn, bench, run_id, results)

    all_results = []
    for bench, (run_id, results) in collected.items():
        all_results.extend(results)
    classes, flaky_tests = flaky.classify_all(all_results, args.db)

    summary = report.build_summary(collected, classes, flaky_tests)
    print(summary)

    total = len(all_results)
    passed = len([r for r in all_results if r.status == "passed"])
    print(f"\nPass rate: {passed / total * 100:.1f}%")

    notify.post(summary, dry_run=args.dry_run)
    return 0 if report.night_status(collected) == "GREEN" else 1


if __name__ == "__main__":
    raise SystemExit(main())
