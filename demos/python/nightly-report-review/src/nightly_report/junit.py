"""Parse JUnit XML result files."""

from dataclasses import dataclass
import xml.etree.ElementTree as ET


@dataclass
class TestResult:
    bench: str
    suite: str
    name: str
    status: str
    duration: float
    message: str = ""

    @property
    def test_id(self):
        return f"{self.suite}::{self.name}"


def parse_file(path, bench):
    try:
        tree = ET.parse(path)
    except:
        return []

    root = tree.getroot()
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")

    results = []
    for suite in suites:
        suite_name = suite.get("name", "")
        for case in suite.findall("testcase"):
            status = "passed"
            message = ""
            failure = case.find("failure")
            if failure is not None:
                status = "failed"
                message = failure.get("message", "")
            elif case.find("skipped") is not None:
                status = "skipped"
            results.append(
                TestResult(
                    bench=bench,
                    suite=case.get("classname", suite_name),
                    name=case.get("name"),
                    status=status,
                    duration=float(case.get("time", 0)),
                    message=message,
                )
            )
    return results
