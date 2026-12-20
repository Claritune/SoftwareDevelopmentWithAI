"""clang-tidy findings from lint.txt.

OWNER: dev-parsers. Public signatures below are frozen for wave 1; implement the
bodies (and add private helpers freely). Signature changes go through the lead.
"""

from __future__ import annotations

import re
from typing import Literal, cast

from heal.contracts.models import LintFinding
from heal.evidence.parsers._text import split_lines

Severity = Literal["error", "warning", "note"]

FINDING_RE = re.compile(
    r"^(?P<file>[^\s:][^:]*):(?P<line>\d+):(?:(?P<col>\d+):)?\s"
    r"(?P<sev>error|warning|note):\s(?P<msg>.*?)(?:\s\[(?P<checks>[^\[\]]+)\])?$"
)
AS_ERROR_FLAG = "-warnings-as-errors"


def _split_checks(raw: str | None) -> tuple[str, bool]:
    """`misc-x,-warnings-as-errors` -> ("misc-x", True). Several checks are comma-joined."""
    if not raw:
        return "", False
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    checks = [p for p in parts if not p.startswith("-")]
    return ",".join(checks), AS_ERROR_FLAG in parts


def parse(text: str) -> list[LintFinding]:
    """Every `file:line:col: severity: msg [check,...]` line.

    Notes (no check bracket) are kept with ``check == ""``; source/caret lines,
    "Processing file" progress and "N warnings generated." are ignored.
    """
    out: list[LintFinding] = []
    for idx, line in enumerate(split_lines(text), start=1):
        m = FINDING_RE.match(line)
        if not m:
            continue
        check, as_error = _split_checks(m.group("checks"))
        col = m.group("col")
        out.append(
            LintFinding(
                artifact_line=idx,
                file=m.group("file"),
                line=int(m.group("line")),
                col=int(col) if col else None,
                severity=cast(Severity, m.group("sev")),
                message=m.group("msg").rstrip(),
                check=check,
                as_error=as_error,
            )
        )
    return out
