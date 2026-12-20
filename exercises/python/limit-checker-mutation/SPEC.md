# Limit checker: specification

## Background

Every board that leaves the end-of-line test station is measured: supply rails, current draw, sensor temperatures. Each measurement is checked against a limits table, and the station decides whether the board passes, is sent for a retest, or is rejected. The limit checker in `limits.py` makes those decisions.

The code works and has been in use for a while. Its tests are thin, and nobody is sure they would catch a regression. Before the next change to the limits logic, the team wants a test suite they can trust.

## Data

A **limit** has a name, a lower bound `low`, an upper bound `high`, a unit, and a guard band in percent (`guard_band_pct`, default 5). Either bound may be `None`, meaning unbounded on that side.

A **measurement** has a name, a value and a unit.

Units: `V`, `mV`, `A`, `mA`, `C`.

## Checking one measurement

`check(measurement, limit)` returns one of `PASS`, `MARGINAL`, `FAIL`, `ERROR`.

1. If the value is `None` or NaN, the result is `ERROR`.
2. The value is converted to the limit's unit. `V` and `mV` convert with a factor of 1000, as do `A` and `mA`. Any other unit pair that is not identical (for example `V` and `A`) is `ERROR`.
3. Bounds are inclusive. A value below `low` or above `high` is `FAIL`. A value equal to a bound is inside.
4. When both bounds are set, the guard band is `(high - low) * guard_band_pct / 100`. A value that is inside, but strictly closer to a bound than the guard band, is `MARGINAL`: `value < low + band` or `value > high - band`. A value exactly at `low + band` or `high - band` is `PASS`.
5. When only one bound is set, there is no guard band. Inside is `PASS`.
6. Otherwise the result is `PASS`.

## Checking a board

`check_board(measurements, limits)` checks every measurement against the limit with the same name and returns a `BoardResult` with the per-measurement results and an overall verdict.

- A measurement with no matching limit is reported as `NO_LIMIT` and does not affect the verdict.
- A limit with no matching measurement makes the verdict `ERROR` (a required measurement is missing).
- The verdict is the worst result, in this order: `FAIL`, then `ERROR`, then `MARGINAL`, then `PASS`.
- A board with no measurements at all has verdict `ERROR`.

## Retest policy

`should_retest(verdict, attempt, max_attempts=3)` returns `True` when the verdict is `FAIL` or `ERROR` and `attempt < max_attempts`. Attempts are counted from 1. `MARGINAL` and `PASS` boards are never retested.

## Yield report

`yield_report(boards)` takes a list of `(serial, attempt, verdict)` tuples, one per test run, and returns:

- `boards`: the number of distinct serials
- `first_pass_yield`: the percentage of boards whose attempt 1 verdict is `PASS` or `MARGINAL`, rounded to one decimal
- `final_yield`: the percentage of boards whose last attempt (highest attempt number) is `PASS` or `MARGINAL`, rounded to one decimal
- `rejected`: a sorted list of serials whose last attempt is `FAIL` or `ERROR`

An empty list gives `boards = 0`, both yields `0.0` and no rejected serials.
