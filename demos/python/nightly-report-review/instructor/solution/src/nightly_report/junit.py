"""Parse JUnit XML result files."""

import xml.etree.ElementTree as ET
from dataclasses import dataclass


class BrokenResultFile(Exception):
    """A result file exists but can't be read. The bench run is broken."""


@dataclass
class TestResult:
    __test__ = False  # not a pytest test class

    bench: str
    suite: str
    name: str
    status: str
    duration: float
    message: str = ""

    @property
    def test_id(self) -> str:
        return f"{self.suite}::{self.name}"


def _status(case: ET.Element) -> tuple[str, str]:
    for tag, status in (("failure", "failed"), ("error", "error")):
        element = case.find(tag)
        if element is not None:
            return status, element.get("message", "")
    if case.find("skipped") is not None:
        return "skipped", ""
    return "passed", ""


def parse_file(path, bench: str) -> list[TestResult]:
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError) as exc:
        raise BrokenResultFile(f"{path}: {exc}") from exc

    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    results = []
    for suite in suites:
        for case in suite.findall("testcase"):
            status, message = _status(case)
            results.append(TestResult(
                bench=bench,
                suite=case.get("classname", suite.get("name", "")),
                name=case.get("name", ""),
                status=status,
                duration=float(case.get("time") or 0),
                message=message,
            ))
    return results
