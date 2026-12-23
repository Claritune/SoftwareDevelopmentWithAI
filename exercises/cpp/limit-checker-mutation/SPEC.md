# Limit checker: specification

## Background

Every board that leaves the end-of-line test station is measured: supply rails, current draw, sensor temperatures. Each measurement is checked against a limits table, and the station decides whether the board passes, is sent for a retest, or is rejected. The limit checker in `src/limits.cpp` (declared in `src/limits.hpp`) makes those decisions.

The code works and has been in use for a while. Its tests are thin, and nobody is sure they would catch a regression. Before the next change to the limits logic, the team wants a test suite they can trust.

## Data

Everything lives in `namespace limits`. Verdicts are the enum `Verdict`: `Pass`, `Marginal`, `Fail`, `Error`, `NoLimit`; `to_string` gives `PASS`, `MARGINAL`, `FAIL`, `ERROR`, `NO_LIMIT`.

A **`Limit`** has a name, a lower bound `low`, an upper bound `high`, a unit, and a guard band in percent (`guard_band_pct`, default 5). Either bound may be `std::nullopt`, meaning unbounded on that side.

A **`Measurement`** has a name, a value and a unit. The value may be `std::nullopt` (no reading).

Units: `V`, `mV`, `A`, `mA`, `C`.

## Checking one measurement

`check(measurement, limit)` returns one of `Pass`, `Marginal`, `Fail`, `Error`.

1. If the value is `std::nullopt` or NaN, the result is `Error`.
2. The value is converted to the limit's unit. `V` and `mV` convert with a factor of 1000, as do `A` and `mA`. Any other unit pair that is not identical (for example `V` and `A`) is `Error`.
3. Bounds are inclusive. A value below `low` or above `high` is `Fail`. A value equal to a bound is inside.
4. When both bounds are set, the guard band is `(high - low) * guard_band_pct / 100`. A value that is inside, but strictly closer to a bound than the guard band, is `Marginal`: `value < low + band` or `value > high - band`. A value exactly at `low + band` or `high - band` is `Pass`.
5. When only one bound is set, there is no guard band. Inside is `Pass`.
6. Otherwise the result is `Pass`.

## Checking a board

`check_board(measurements, limits)` checks every measurement against the limit with the same name and returns a `BoardResult` with the per-measurement results (`results`, keyed by measurement name) and an overall `verdict`.

- A measurement with no matching limit is reported as `NoLimit` and does not affect the verdict.
- A limit with no matching measurement makes the verdict `Error` (a required measurement is missing).
- The verdict is the worst result, in this order: `Fail`, then `Error`, then `Marginal`, then `Pass`.
- A board with no measurements at all has verdict `Error`.

## Retest policy

`should_retest(verdict, attempt, max_attempts = 3)` returns `true` when the verdict is `Fail` or `Error` and `attempt < max_attempts`. Attempts are counted from 1. `Marginal` and `Pass` boards are never retested.

## Yield report

`yield_report(runs)` takes a vector of `Run` tuples `(serial, attempt, verdict)`, one per test run, and returns a `YieldReport`:

- `boards`: the number of distinct serials
- `first_pass_yield`: the percentage of boards whose attempt 1 verdict is `Pass` or `Marginal`, rounded to one decimal
- `final_yield`: the percentage of boards whose last attempt (highest attempt number) is `Pass` or `Marginal`, rounded to one decimal
- `rejected`: a sorted list of serials whose last attempt is `Fail` or `Error`

An empty vector gives `boards = 0`, both yields `0.0` and no rejected serials.
