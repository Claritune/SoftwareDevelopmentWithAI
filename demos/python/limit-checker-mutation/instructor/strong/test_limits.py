"""Reference suite after mutation testing: every surviving mutant got a test.

Each test names the rule from SPEC.md it pins.
"""
import math

import pytest

from limits import (ERROR, FAIL, MARGINAL, NO_LIMIT, PASS, Limit, Measurement,
                    check, check_board, convert, should_retest, yield_report)

# Range 0..100 with a 5% band: marginal below 5 and above 95.
R = Limit("r", 0.0, 100.0, "V")


def m(value, unit="V", name="r"):
    return Measurement(name, value, unit)


# Rule 1: missing values
@pytest.mark.parametrize("value", [None, math.nan])
def test_missing_or_nan_is_error(value):
    assert check(m(value), R) == ERROR


# Rule 2: units
def test_convert_both_directions():
    assert convert(3300, "mV", "V") == pytest.approx(3.3)
    assert convert(3.3, "V", "mV") == pytest.approx(3300)
    assert convert(250, "mA", "A") == pytest.approx(0.25)


@pytest.mark.parametrize("a,b", [("V", "A"), ("mV", "mA"), ("C", "V"), ("V", "furlong")])
def test_incompatible_units(a, b):
    assert convert(1.0, a, b) is None


def test_measurement_in_other_unit_is_converted():
    assert check(m(50_000, "mV"), R) == PASS
    assert check(m(100_001, "mV"), R) == FAIL


def test_incompatible_unit_is_error():
    assert check(m(50, "A"), R) == ERROR


# Rule 3: inclusive bounds
@pytest.mark.parametrize("value,expected", [
    (-0.001, FAIL), (0.0, MARGINAL), (100.0, MARGINAL), (100.001, FAIL),
])
def test_bounds_are_inclusive(value, expected):
    assert check(m(value), R) == expected


# Rule 4: guard band edges
@pytest.mark.parametrize("value,expected", [
    (4.999, MARGINAL), (5.0, PASS), (95.0, PASS), (95.001, MARGINAL), (50.0, PASS),
])
def test_guard_band_edges(value, expected):
    assert check(m(value), R) == expected


def test_guard_band_scales_with_pct():
    wide = Limit("r", 0.0, 100.0, "V", guard_band_pct=20)
    assert check(m(19), wide) == MARGINAL
    assert check(m(20), wide) == PASS
    assert check(m(81), wide) == MARGINAL


def test_guard_band_uses_range_not_bounds():
    offset = Limit("r", 1000.0, 1100.0, "V")
    assert check(m(1004.9), offset) == MARGINAL
    assert check(m(1005.0), offset) == PASS


# Rule 5: one-sided limits
def test_lower_bound_only():
    low_only = Limit("r", 10.0, None, "V")
    assert check(m(10.0), low_only) == PASS
    assert check(m(9.99), low_only) == FAIL
    assert check(m(1e9), low_only) == PASS


def test_upper_bound_only():
    high_only = Limit("r", None, 10.0, "V")
    assert check(m(10.0), high_only) == PASS
    assert check(m(10.01), high_only) == FAIL
    assert check(m(-1e9), high_only) == PASS


# Board verdict
def board(*pairs, limits=None):
    limits = limits or [Limit(n, 0.0, 100.0, "V") for n, _ in pairs]
    return check_board([Measurement(n, v, "V") for n, v in pairs], limits)


def test_board_all_pass():
    result = board(("a", 50), ("b", 50))
    assert result.verdict == PASS
    assert result.results == {"a": PASS, "b": PASS}


@pytest.mark.parametrize("values,expected", [
    ((200, None, 1), FAIL),
    ((None, 1, 50), ERROR),
    ((1, 50, 50), MARGINAL),
    ((50, 1, 200), FAIL),
])
def test_board_verdict_is_worst(values, expected):
    pairs = list(zip("abc", values))
    assert board(*pairs).verdict == expected


def test_no_limit_is_reported_and_ignored():
    result = check_board([m(50, name="a"), m(999, name="x")], [Limit("a", 0, 100, "V")])
    assert result.results["x"] == NO_LIMIT
    assert result.verdict == PASS


def test_missing_required_measurement_is_error():
    limits = [Limit("a", 0, 100, "V"), Limit("b", 0, 100, "V")]
    assert check_board([m(50, name="a")], limits).verdict == ERROR


def test_missing_measurement_loses_to_fail():
    limits = [Limit("a", 0, 100, "V"), Limit("b", 0, 100, "V")]
    assert check_board([m(500, name="a")], limits).verdict == FAIL


def test_empty_board_is_error():
    assert check_board([], [R]).verdict == ERROR
    assert check_board([], []).verdict == ERROR


# Retest policy
@pytest.mark.parametrize("verdict,attempt,expected", [
    (FAIL, 1, True), (ERROR, 2, True), (FAIL, 3, False), (ERROR, 3, False),
    (MARGINAL, 1, False), (PASS, 1, False),
])
def test_retest_policy(verdict, attempt, expected):
    assert should_retest(verdict, attempt) is expected


def test_retest_custom_max():
    assert should_retest(FAIL, 4, max_attempts=5) is True
    assert should_retest(FAIL, 5, max_attempts=5) is False


# Yield report
def test_yield_report_full():
    runs = [
        ("S3", 1, MARGINAL),
        ("S1", 1, FAIL), ("S1", 2, PASS),
        ("S2", 1, PASS),
        ("S4", 2, FAIL), ("S4", 1, ERROR),  # attempts out of order
    ]
    assert yield_report(runs) == {
        "boards": 4,
        "first_pass_yield": 50.0,
        "final_yield": 75.0,
        "rejected": ["S4"],
    }


def test_yield_rounding():
    runs = [("A", 1, PASS), ("B", 1, FAIL), ("C", 1, FAIL)]
    report = yield_report(runs)
    assert report["first_pass_yield"] == 33.3
    assert report["final_yield"] == 33.3
    assert report["rejected"] == ["B", "C"]


def test_yield_empty():
    assert yield_report([]) == {"boards": 0, "first_pass_yield": 0.0, "final_yield": 0.0, "rejected": []}


def test_last_attempt_is_highest_attempt_not_last_row():
    runs = [("A", 2, PASS), ("A", 1, FAIL)]
    assert yield_report(runs)["final_yield"] == 100.0
    assert yield_report(runs)["rejected"] == []


def test_rejected_is_sorted():
    runs = [("Z9", 1, FAIL), ("A1", 1, ERROR), ("M5", 1, FAIL)]
    assert yield_report(runs)["rejected"] == ["A1", "M5", "Z9"]
