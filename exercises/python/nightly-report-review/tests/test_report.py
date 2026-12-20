from unittest.mock import MagicMock, patch

from nightly_report import report
from nightly_report.junit import TestResult


def r(status, name="t"):
    return TestResult("bench-01", "suite", name, status, 1.0)


def test_pass_rate_ignores_skipped():
    assert report.pass_rate([r("passed"), r("failed"), r("skipped")]) == 50.0


def test_status_red_on_failure():
    assert report.night_status({"bench-01": ("run-1", [r("failed")])}) == "RED"


def test_status_green():
    assert report.night_status({"bench-01": ("run-1", [r("passed")])}) == "GREEN"


@patch("nightly_report.report.night_status")
@patch("nightly_report.report.pass_rate")
def test_build_summary(mock_rate, mock_status):
    mock_status.return_value = "GREEN"
    mock_rate.return_value = 100.0
    summary = report.build_summary(MagicMock(), {}, [])
    assert summary
    mock_status.assert_called_once()
    mock_rate.assert_called_once()
