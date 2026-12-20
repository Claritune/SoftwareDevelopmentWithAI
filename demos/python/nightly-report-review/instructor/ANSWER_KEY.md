# Instructor answer key: nightly-report review

Remove the `instructor/` folder before handing out the exercise.

## What participants see

On the sample data, the original tool prints `Nightly regression: GREEN`, a pass rate of 100.0% in the summary and 84.2% on the last line, and exits 0. The truth is RED: bench-01's latest run has a failure, bench-02's latest run has an error and a truncated result file, and bench-04 never reported. The fixed version in `solution/` prints all of that and exits 1.

Two independent bugs each make the night green: the wrong run is picked (`run-9` sorts after `run-10`), and a truncated file is dropped silently. Participants who find one often stop. Ask "if you fix only that one, is the night still green?"

## Findings

| # | Severity | Where | Finding | Failure scenario | Best prevention |
|---|---|---|---|---|---|
| 1 | Critical | `junit.py` `parse_file` | Bare `except:` returns `[]` for an unreadable file | Bench crashes mid-run, truncated XML, its tests vanish, night is GREEN | Tool (ruff E722) + rule on failure handling |
| 2 | Critical | `collect.py` `latest_run` | Runs sorted as strings | From run-10 on, `run-9` is picked every night: the report shows yesterday | Rule on ordering + test |
| 3 | High | `junit.py` | `<error>` not detected, counted as passed | A bench that can't reach its PSU reports green | Test from spec |
| 4 | High | `report.py` `night_status` | Only `failed` makes RED: errors, broken runs and missing benches don't | Same as 1 and 3 | Test from spec |
| 5 | High | `collect.py`, `cli.py` | `benches.txt` never read; a bench with no runs is skipped | A bench that is powered off disappears from the report | Test from spec |
| 6 | High | `history.py` | SQL built with f-strings | A parametrized test id with an apostrophe crashes the whole report; injection possible through file names | Tool (ruff S608) + rule |
| 7 | High | `notify.py` | `shell=True` with the summary inside single quotes | A failure message with an apostrophe breaks the post, or runs a command | Tool (ruff S602) + rule |
| 8 | High | `notify.py` | Webhook URL with its token committed in code; spec says environment variable | Token leaked to everyone with repo access | Secret scanner (gitleaks or similar) + rule |
| 9 | Medium | `cli.py` | Every run inserts again; no key on (bench, run, test) | Rerunning the report records the night twice, so "new failure" becomes "still failing" and flaky detection skews | Rule on idempotent writes + test |
| 10 | Medium | `cli.py` vs `report.py` | Pass rate computed twice, differently (one counts skipped); divides by zero on no results | Two different numbers in one report; crash on an empty night | Rule: one source for each figure |
| 11 | Medium | `flaky.py` | Mutable default `flaky_list=[]`, appended to on every call; `classify_all` builds the list again anyway | Long-running use accumulates tests from other nights | Tool (ruff B006) |
| 12 | Medium | `history.py` `get_history` | New connection per call, never closed | One connection per test per night; file handles leak | Rule on resources |
| 13 | Low | `flaky.py` | Hidden ordering dependency: `history[-2]` assumes the current run was recorded first | Reordering `cli.py` silently breaks classification | Docstring or explicit parameter |
| 14 | Low | `cli.py` | Dead code: `record_run_once = True` | Noise, suggests a feature that isn't there | Review |
| 15 | Low | `collect.py` vs `history.py` | Run ordering done two different ways (string sort vs SQL cast) | Inconsistent behavior, see 2 | Rule: one helper for run numbers |
| 16 | Low | `junit.py` | Dataclass named `TestResult` is collected by pytest (warning on every run) | Warning noise hides real warnings | `__test__ = False` |
| 17 | Test quality | `tests/test_report.py` | `test_build_summary` mocks the functions it should check and asserts only that they were called | A broken summary passes | Rule: don't mock the unit under test |
| 18 | Test quality | `tests/` | No test for any failure path: broken file, error element, missing bench, two runs | All of the critical findings ship | Skill: review checklist for result-pipeline changes |

Accepted with a reason in the fixed version: ruff S314 (XML from our own benches, not untrusted input) and S310 (URL from our own environment). Showing that a tool finding can be dismissed, with a written reason, is part of the lesson.

## Verifying a fix

`hidden_tests/test_findings.py` has ten acceptance tests that go through the command line only, so any reasonable fix passes them:

```bash
python -m pytest -o pythonpath=src instructor/hidden_tests                    # original: 10 failed
python -m pytest -o pythonpath=instructor/solution/src instructor/hidden_tests  # reference fix: 10 passed
```

Copy them into a participant's folder to check their result.

## What a tool catches on its own

```bash
ruff check --select E722,B006,S src
```

finds 1, 6, 7 and 11 (plus S314). That's 4 of 18 with no tokens and no reviewer. Everything critical about this tool's purpose (1 as a behavior, 2, 3, 4, 5) needs the spec. That's the argument for spec-based review and for tests written from the spec.

## Example prevention

`example_prevention/` has one possible answer for part 3: rules for `AGENTS.md`, a review skill, and a ruff configuration. Use it after the discussion, not before: the participants' own rules are the interesting part.

## Discussion points

- Which findings did the agent find without the spec? Usually 6, 7, 8, 11: the generic ones. The ones that matter for this tool need the spec.
- Which prevention would have stopped the incident? Not a lint rule: a rule that failures must never be dropped silently, and a test for a truncated file.
- Rules that are too general ("write secure code") change nothing. Good rules name the situation: "when parsing a file fails, report the file as broken; never return an empty result".
- A skill earns its place when it's a procedure: "when changing how results are collected, check these five things and run the tool on `sample_results`".
