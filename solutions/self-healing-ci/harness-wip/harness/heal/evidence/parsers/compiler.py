"""Compiler diagnostics (clang/gcc) from build.txt / test.txt.

OWNER: dev-parsers. Public signatures below are frozen for wave 1; implement the
bodies (and add private helpers freely). Signature changes go through the lead.
"""

from __future__ import annotations

import re
from typing import Literal, cast

from heal.contracts.models import CompilerDiagnostic
from heal.evidence.parsers._text import split_lines

Severity = Literal["error", "warning", "note", "fatal error"]

# `/abs/file.cpp:14:30: error: message` (col optional, as gcc prints for some notes).
DIAG_RE = re.compile(
    r"^(?P<file>[^\s:][^:]*):(?P<line>\d+):(?:(?P<col>\d+):)?\s"
    r"(?P<sev>fatal error|error|warning|note):\s(?P<msg>.*)$"
)


def _is_context(line: str) -> bool:
    """Source excerpt / caret / fix-it lines are indented; make/cmake noise is not."""
    return bool(line.strip()) and line[0] in " \t"


def parse(text: str, artifact: str) -> list[CompilerDiagnostic]:
    """Every `file:line[:col]: severity: msg` line, with its indented context lines.

    `make`/cmake progress lines, "N errors generated." and the like are ignored.
    """
    out: list[CompilerDiagnostic] = []
    lines = split_lines(text)
    i = 0
    while i < len(lines):
        m = DIAG_RE.match(lines[i])
        if not m:
            i += 1
            continue
        context: list[str] = []
        j = i + 1
        while j < len(lines) and _is_context(lines[j]) and not DIAG_RE.match(lines[j]):
            context.append(lines[j])
            j += 1
        col = m.group("col")
        out.append(
            CompilerDiagnostic(
                artifact=artifact,
                artifact_line=i + 1,
                file=m.group("file"),
                line=int(m.group("line")),
                col=int(col) if col else None,
                severity=cast(Severity, m.group("sev")),
                message=m.group("msg").rstrip(),
                context=context,
            )
        )
        i = j
    return out
