# nightly-report

Collects nightly HIL regression results, compares with history and posts a summary. `SPEC.md` is the source of truth for behavior.

## Layout

- `src/nightly_report/junit.py`: parses JUnit XML
- `src/nightly_report/collect.py`: finds the latest run of each bench
- `src/nightly_report/history.py`: SQLite history
- `src/nightly_report/flaky.py`: new failure, still failing, fixed, flaky
- `src/nightly_report/report.py`: summary text and night status
- `src/nightly_report/notify.py`: posts to the team channel
- `src/nightly_report/cli.py`: entry point

## Commands

- Tests: `python -m pytest`
- Run on sample data: `nightly-report sample_results --dry-run`

## Rules
