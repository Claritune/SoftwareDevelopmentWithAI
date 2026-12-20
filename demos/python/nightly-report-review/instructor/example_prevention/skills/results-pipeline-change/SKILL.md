---
name: results-pipeline-change
description: Checklist for any change to how nightly results are collected, parsed, stored or reported. Use before finishing a change to collect.py, junit.py, history.py, flaky.py or report.py.
---

# Results pipeline change

The nightly report decides whether a build goes to the next stage. A wrong GREEN costs more than a wrong RED. Before you call a change to the results pipeline done:

1. Read the parts of `SPEC.md` the change touches. List the spec rules it affects.

2. Check the failure paths. For each one, find the test that covers it, or write it:
   - a result file that is truncated or not XML
   - a test case with an `<error>` element
   - a bench in `benches.txt` with no results folder
   - a bench folder with no runs, and a run with no result files
   - two runs of one bench, including `run-9` and `run-10`
   - a test id with an apostrophe or brackets

3. Run the tool on the sample data and read the output, not just the exit code:

   ```bash
   nightly-report sample_results --benches benches.txt --dry-run
   ```

   Expected on the sample data: RED, bench-01 shows one new failure in run-10, bench-02 shows one error and one broken file, bench-04 is reported as missing, and only one pass rate is printed.

4. Run the report twice in a row on the same data with the same database. The second output must match the first.

5. Run the checks:

   ```bash
   ruff check src
   python -m pytest
   ```

6. In your summary, list the spec rules you checked and anything in the spec that was unclear. Don't decide an unclear rule yourself: ask.
