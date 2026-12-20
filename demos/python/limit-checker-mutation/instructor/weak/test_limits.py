"""A typical first suite from an agent asked to "write unit tests for limits.py".

Every function is covered and line coverage is high, but values sit in the
middle of ranges and no assertion is placed on an exact boundary.
"""
import pytest

from limits import (ERROR, FAIL, MARGINAL, NO_LIMIT, PASS, Limit, Measurement,
                    check, check_board, convert, should_retest, yield_report)

VCC = Limit("vcc", 3.0, 3.6, "V")


def test_convert_same_unit():
    assert convert(5.0, "V", "V") == 5.0


def test_convert_mv_to_v():
    assert convert(3300, "mV", "V") == pytest.approx(3.3)


def test_convert_incompatible():
    assert convert(1.0, "V", "A") is None


def test_pass():
    assert check(Measurement("vcc", 3.3, "V"), VCC) == PASS


def test_fail_high():
    assert check(Measurement("vcc", 5.0, "V"), VCC) == FAIL


def test_fail_low():
    assert check(Measurement("vcc", 1.0, "V"), VCC) == FAIL


def test_marginal():
    assert check(Measurement("vcc", 3.59, "V"), VCC) == MARGINAL


def test_none_value_is_error():
    assert check(Measurement("vcc", None, "V"), VCC) == ERROR


def test_millivolts_pass():
    assert check(Measurement("vcc", 3300, "mV"), VCC) == PASS


def test_board_pass():
    assert check_board([Measurement("vcc", 3.3, "V")], [VCC]).verdict == PASS


def test_board_fail():
    assert check_board([Measurement("vcc", 9.0, "V")], [VCC]).verdict == FAIL


def test_board_unknown_measurement():
    result = check_board([Measurement("vcc", 3.3, "V"), Measurement("x", 1, "V")], [VCC])
    assert result.results["x"] == NO_LIMIT


def test_board_empty():
    assert check_board([], [VCC]).verdict == ERROR


def test_retest_on_fail():
    assert should_retest(FAIL, 1) is True


def test_no_retest_on_pass():
    assert should_retest(PASS, 1) is False


def test_yield_report():
    report = yield_report([("A", 1, PASS), ("B", 1, FAIL), ("B", 2, PASS)])
    assert report["boards"] == 2
    assert report["final_yield"] == 100.0
