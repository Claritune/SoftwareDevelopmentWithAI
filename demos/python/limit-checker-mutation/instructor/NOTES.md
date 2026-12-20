# Instructor notes: limit checker mutation testing

Remove this folder before handing the exercise to participants.

## What's here

| Path | What it is |
|---|---|
| `weak/test_limits.py` | A typical first agent suite: 16 tests, every function touched, values in the middle of ranges |
| `strong/test_limits.py` | The reference suite after mutation testing: 43 tests, each pinned to a rule in SPEC.md |
| `mutants/` | 20 hand-written mutants in MutantX format (manifest and patches), for participants without Claude Code and for a live demo that doesn't depend on generation |

## Measured results (verified)

| Suite | Tests | Branch coverage | Mutation score (20 fixed mutants) |
|---|---|---|---|
| Smoke tests (`tests/`) | 3 | 64% line | 0 of 20 |
| Weak agent suite | 16 | 90% | 5 of 20 (25%) |
| Strong suite | 43 | 98% | 20 of 20 |

The middle row is the point of the exercise: 90% branch coverage and three quarters of realistic bugs still get through. Participants' own numbers will differ, since their agent writes different tests and MutantX generates different mutants, but the gap between coverage and mutation score is reliably large on the first suite.

To reproduce:

```bash
cp -r instructor/mutants .mutants
# edit .mutants/manifest.json: config.test_command -> "python3 -m pytest -q -x -p no:cacheprovider instructor/weak/test_limits.py"
python /tmp/mutantx/src/scripts/mx-test.py --no-clean-check
```

## The 20 mutants and what kills them

| # | Mutation | Rule in SPEC.md | Killing test idea |
|---|---|---|---|
| 1, 2 | Bounds made exclusive | Bounds are inclusive | Value exactly at `low` and `high` |
| 3, 4 | Guard band edges made inclusive | `low + band` is `PASS` | Value exactly at the band edge |
| 5 | Band from `high` instead of range | Band is a share of `high - low` | A limit like 1000 to 1100 |
| 6 | Percent divided by 1000 | Band width | Value just inside the band |
| 7 | Band applied to one-sided limits | No band with one bound | One-sided limit, value right at the bound |
| 8 | NaN not caught | NaN is `ERROR` | `math.nan` as the value |
| 9 | Unit factors inverted | mV to V is divided by 1000 | Measurement in mV against a V limit |
| 10 | Incompatible units accepted | `V` vs `A` is `ERROR` | Amps against a volts limit |
| 11 | No-limit reported as `PASS` | Reported as `NO_LIMIT` | Check `results`, not only the verdict |
| 12 | Missing measurement ignored | Missing required measurement is `ERROR` | Two limits, one measurement |
| 13 | FAIL and ERROR swapped in severity | `FAIL` is worse than `ERROR` | Board with both |
| 14 | Empty board is `PASS` | Empty board is `ERROR` | `check_board([], ...)` |
| 15 | Retest on the last attempt | `attempt < max_attempts` | Attempt 3 of 3 |
| 16 | Marginal boards retested | Only `FAIL` and `ERROR` | `MARGINAL` on attempt 1 |
| 17 | Last attempt by row order | Highest attempt number | Rows out of order |
| 18 | Marginal not a good board | Marginal counts as good | Yield with a marginal board |
| 19 | Yield rounded to whole percent | One decimal | 1 of 3 is 33.3 |
| 20 | Rejected list unsorted | Sorted | Serials given out of order |

Mutants 1 to 4, 15 and 19 are the classic agent miss: the agent tests "well inside" and "well outside" and never the exact edge. Mutants 11, 17 and 20 show tests that check the headline value but not the rest of the result.

## Running it

- Ten minutes for steps 1 and 2, ten for the first mutation run and reading survivors, ten for closing gaps.
- If generation is slow or the room has mixed agents, run step 3 from the fixed set in `mutants/` on the projector and let participants work on the survivors.
- Expect some participants' agents to generate an equivalent mutant (for example, changing `<` to `<=` where the values can't be equal). That's a good moment: deciding equivalence is the human's job.

## Discussion points

- Coverage says a line ran. Mutation score says a wrong line would be noticed.
- The agent wasn't asked for boundary tests, so it didn't write them. One line in `AGENTS.md` fixes that for every future suite. Good rules from previous groups:
  - For every comparison in the spec, test the value on the bound and one step on each side.
  - Assert the whole result, not only the headline field.
  - Every test names the spec rule it checks.
- The test and report phases cost no tokens. Once mutants exist, rerunning them is as cheap as running the tests, so it can go into nightly CI.
