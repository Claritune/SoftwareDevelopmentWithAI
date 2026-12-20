# Nightly regression report: specification

## Background

Every night, each HIL bench in the lab runs the regression suite and drops JUnit XML files into a shared results folder. In the morning, `nightly-report` collects the latest run from every bench, compares it with previous nights, and posts a summary to the team channel. Release managers read that summary to decide whether last night's build can go to the next stage.

The tool was written quickly by several people over a few months. It mostly works. This week it reported a green night while one bench had crashed halfway through its run, and nobody noticed for two days.

## Input

```
results/
  <bench>/
    <run_id>/          run_id is "run-<number>", the number grows by one every night
      *.xml            JUnit XML: <testsuite name=...><testcase classname=... name=... time=...>
```

A test case is:

- `failed` if it has a `<failure>` child
- `error` if it has an `<error>` child
- `skipped` if it has a `<skipped>` child
- `passed` otherwise

A file that can't be parsed means the bench's run is broken. That must be visible in the report, never silently dropped.

## Behavior

1. For each bench, take the run with the highest run number.
2. Record every test result of that run in the history database (`history.db`, SQLite).
3. For every test, compare with its previous results on the same bench:
   - `new failure`: fails now, passed in the previous run
   - `still failing`: fails now and failed in the previous run
   - `fixed`: passes now, failed in the previous run
   - `flaky`: within the last 10 runs, including this one, it has both passed and failed at least twice each
4. The night's status is:
   - `RED` if any test failed or had an error, or any bench's run is broken or missing
   - `GREEN` otherwise
   Benches expected every night are listed in `benches.txt`, one per line.
5. The pass rate is `passed / (passed + failed + error)`, as a percentage with one decimal. Skipped tests are not counted.
6. The summary is posted to the team channel webhook. The webhook URL comes from the `NIGHTLY_WEBHOOK_URL` environment variable.
