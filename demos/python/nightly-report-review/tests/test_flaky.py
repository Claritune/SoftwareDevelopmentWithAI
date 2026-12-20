from unittest.mock import patch

from nightly_report import flaky
from nightly_report.junit import TestResult


def r(status):
    return TestResult("bench-01", "suite", "test_x", status, 1.0)


@patch("nightly_report.flaky.get_history")
def test_new_failure(get_history):
    get_history.return_value = ["passed", "passed", "failed"]
    assert flaky.classify(r("failed"), "db") == "new failure"


@patch("nightly_report.flaky.get_history")
def test_fixed(get_history):
    get_history.return_value = ["failed", "passed"]
    assert flaky.classify(r("passed"), "db") == "fixed"


@patch("nightly_report.flaky.get_history")
def test_flaky(get_history):
    get_history.return_value = ["passed", "failed", "passed", "failed"]
    assert flaky.classify(r("failed"), "db") == "flaky"
