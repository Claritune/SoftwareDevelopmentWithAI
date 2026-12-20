"""GoogleTest/ctest console output in test.txt (assertion text, file:line).

OWNER: dev-parsers. Public signatures below are frozen for wave 1; implement the
bodies (and add private helpers freely). Signature changes go through the lead.

The CI runs ``ctest --output-on-failure`` over ``gtest_discover_tests``, so there is
one ctest entry per test case::

        Start  3: StateMachineTest.GoesDownAfterThreshold
     3/120 Test   #3: StateMachineTest.GoesDownAfterThreshold ....***Failed    0.02 sec
    <gtest output of the failed test: [ RUN ], file:line: Failure, ..., [  FAILED  ]>

Output printed between ``Start`` and the result line (e.g. "Unable to find
executable" for the ``*_NOT_BUILT`` placeholder) also belongs to that test.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from heal.contracts.models import TestCaseResult
from heal.evidence.parsers._text import split_lines

Status = Literal["passed", "failed", "not_run", "skipped"]

START_RE = re.compile(r"^\s*Start\s+\d+: (?P<name>\S+)\s*$")
RESULT_RE = re.compile(
    r"^\s*\d+/\d+ Test\s+#\d+: (?P<name>\S+) \.*\s*(?P<status>.*?)\s+(?P<sec>\d+(?:\.\d+)?) sec\s*$"
)
SUMMARY_RE = re.compile(r"^\d+% tests passed|^The following tests|^Total Test time|^Errors while running CTest")
FAILURE_RE = re.compile(r"^(?P<file>.+?):(?P<line>\d+): Failure\s*$")
GTEST_TAG_RE = re.compile(r"^\[\s*[A-Z=\-]+\s*\]")
NOT_BUILT_SUFFIX = "_NOT_BUILT"


@dataclass(frozen=True)
class Assertion:
    """What gtest printed for the failed assertions of one test."""

    message: str
    file: str | None
    line: int | None


def split_name(full: str) -> tuple[str, str]:
    """`Suite.Name` -> ("Suite", "Name"); `Inst/Suite.Case/0` -> ("Inst/Suite", "Case/0")."""
    if "." in full:
        suite, name = full.split(".", 1)
        return suite, name
    return "", full


def status_of(label: str) -> Status:
    """Map a ctest result label (`Passed`, `***Failed`, `***Not Run`, `***Timeout`, ...)."""
    s = label.lstrip("*").strip().lower()
    if s.startswith("passed"):
        return "passed"
    if "disabled" in s or s.startswith("skipped"):
        return "skipped"
    if s.startswith("not run"):
        return "not_run"
    return "failed"


def extract_assertions(lines: list[str]) -> Assertion | None:
    """All `file:line: Failure` blocks (up to the next gtest `[ TAG ]` line), joined.

    file/line come from the first failure. None when there is no assertion failure
    (crash, timeout, executable missing).
    """
    blocks: list[str] = []
    first_file: str | None = None
    first_line: int | None = None
    i = 0
    while i < len(lines):
        m = FAILURE_RE.match(lines[i])
        if not m:
            i += 1
            continue
        if first_file is None:
            first_file, first_line = m.group("file"), int(m.group("line"))
        body: list[str] = []
        i += 1
        while i < len(lines) and not FAILURE_RE.match(lines[i]) and not GTEST_TAG_RE.match(lines[i]):
            body.append(lines[i])
            i += 1
        while body and not body[-1].strip():
            body.pop()
        blocks.append("\n".join(body))
    if first_file is None:
        return None
    return Assertion(message="\n\n".join(blocks), file=first_file, line=first_line)


def _fallback_message(label: str, pre: list[str], post: list[str]) -> str:
    """No assertion: a specific ctest label (`Timeout`, `Exception: SegFault`) if any,
    else the last meaningful output line, else the label."""
    plain = label.lstrip("*").strip()
    if plain and plain.lower() not in ("failed", "not run"):
        return plain
    for line in reversed(post + pre):
        text = line.strip()
        if text and not GTEST_TAG_RE.match(text):
            return text
    return label.lstrip("*").strip()


def parse(text: str) -> list[TestCaseResult]:
    """One result per ctest entry, in output order; failures carry the assertion."""
    lines = split_lines(text)
    results: list[TestCaseResult] = []
    pre: dict[str, list[str]] = {}  # output between Start and result, per test
    current_start: str | None = None
    i = 0
    while i < len(lines):
        line = lines[i]
        if m := START_RE.match(line):
            current_start = m.group("name")
            pre[current_start] = []
            i += 1
            continue
        if m := RESULT_RE.match(line):
            name, label = m.group("name"), m.group("status")
            post: list[str] = []
            j = i + 1
            while j < len(lines) and not (
                START_RE.match(lines[j]) or RESULT_RE.match(lines[j]) or SUMMARY_RE.match(lines[j])
            ):
                post.append(lines[j])
                j += 1
            status = status_of(label)
            suite, short = split_name(name)
            message, file, line_no = "", None, None
            if status != "passed":
                found = extract_assertions(post)
                if found is not None:
                    message, file, line_no = found.message, found.file, found.line
                else:
                    message = _fallback_message(label, pre.get(name, []), post)
            results.append(
                TestCaseResult(
                    suite=suite,
                    name=short,
                    status=status,
                    message=message,
                    file=file,
                    line=line_no,
                    duration_s=float(m.group("sec")),
                    not_built=name.endswith(NOT_BUILT_SUFFIX),
                )
            )
            current_start = None
            i = j
            continue
        if current_start is not None:
            pre[current_start].append(line)
        i += 1
    return results
