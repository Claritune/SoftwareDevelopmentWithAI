"""ctest junit.xml.

OWNER: dev-parsers. Public signatures below are frozen for wave 1; implement the
bodies (and add private helpers freely). Signature changes go through the lead.

``ctest --output-junit`` writes one ``<testcase>`` per ctest test with
``status="run" | "fail" | "notrun" | "disabled"``, a ``<failure message=..>`` or
``<skipped message=..>`` child, and the test output in ``<system-out>``.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from heal.contracts.models import TestCaseResult
from heal.evidence.parsers._text import split_lines
from heal.evidence.parsers.gtest_text import (
    NOT_BUILT_SUFFIX,
    Status,
    extract_assertions,
    split_name,
)


def _status(case: ET.Element) -> Status:
    raw = (case.get("status") or "").lower()
    if raw == "run":
        return "passed"
    if raw == "fail":
        return "failed"
    if raw == "notrun":
        return "not_run"
    if raw == "disabled":
        return "skipped"
    # No/unknown status attribute: fall back to the child elements.
    if case.find("failure") is not None or case.find("error") is not None:
        return "failed"
    if case.find("skipped") is not None:
        return "skipped"
    return "passed"


def _float(value: str | None) -> float | None:
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


def _case(case: ET.Element) -> TestCaseResult:
    full = case.get("name") or ""
    suite, name = split_name(full)
    status = _status(case)
    out_text = case.findtext("system-out") or ""
    message, file, line = "", None, None
    if status != "passed":
        found = extract_assertions(split_lines(out_text))
        if found is not None:
            message, file, line = found.message, found.file, found.line
        else:
            child = next((c for c in case if c.tag in ("failure", "error", "skipped")), None)
            attr = child.get("message", "") if child is not None else ""
            message = attr or out_text.strip()
    return TestCaseResult(
        suite=suite,
        name=name,
        status=status,
        message=message,
        file=file,
        line=line,
        duration_s=_float(case.get("time")),
        not_built=full.endswith(NOT_BUILT_SUFFIX),
    )


def parse(path: Path) -> list[TestCaseResult]:
    """All test cases in document order. Missing file -> []; malformed XML raises ET.ParseError."""
    if not Path(path).is_file():
        return []
    root = ET.parse(path).getroot()
    return [_case(case) for case in root.iter("testcase")]
