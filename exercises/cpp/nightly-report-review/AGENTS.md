# nightly-report

Collects nightly HIL regression results, compares with history and posts a summary. `SPEC.md` is the source of truth for behavior.

## Layout

- `src/junit.{h,cpp}`: parses JUnit XML (tinyxml2)
- `src/collect.{h,cpp}`: finds the latest run of each bench
- `src/history.{h,cpp}`: SQLite history
- `src/flaky.{h,cpp}`: new failure, still failing, fixed, flaky
- `src/report.{h,cpp}`: summary text and night status
- `src/notify.{h,cpp}`: posts to the team channel
- `src/main.cpp`: entry point
- `tests/`: GoogleTest suite

## Commands

- Configure and build: `cmake -S . -B build && cmake --build build`
- Tests: `ctest --test-dir build --output-on-failure`
- Run on sample data: `./build/nightly-report sample_results --dry-run`

## Rules
