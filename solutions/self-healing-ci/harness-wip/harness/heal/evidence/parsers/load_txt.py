"""load.txt summary written by generate_load.py.

OWNER: dev-parsers. Public signatures below are frozen for wave 1; implement the
bodies (and add private helpers freely). Signature changes go through the lead.
"""

from __future__ import annotations

import ast
import re

from heal.contracts.models import LoadSummary
from heal.evidence.parsers._text import split_lines

RESPONSES_RE = re.compile(r"^client-side responses:\s*(?P<v>\{.*\})\s*$")
EXIT_CODES_RE = re.compile(r"^service exit codes:\s*(?P<v>\[.*\])\s*$")
LOG_LINES_RE = re.compile(r"^log:\s.*\((?P<n>\d+) lines\)\s*$")


def _literal(text: str) -> object:
    try:
        return ast.literal_eval(text)
    except (ValueError, SyntaxError):
        return None


def parse(text: str) -> LoadSummary:
    """Client status counts, service exit codes and the log line count; absent -> defaults.

    If a line appears more than once, the last occurrence wins.
    """
    counts: dict[str, int] = {}
    exit_codes: list[int] = []
    log_lines: int | None = None
    for line in split_lines(text):
        if m := RESPONSES_RE.match(line):
            value = _literal(m.group("v"))
            if isinstance(value, dict):
                counts = {
                    str(k): int(v)
                    for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))
                    if isinstance(v, int)
                }
        elif m := EXIT_CODES_RE.match(line):
            value = _literal(m.group("v"))
            if isinstance(value, list):
                exit_codes = [v for v in value if isinstance(v, int) and not isinstance(v, bool)]
        elif m := LOG_LINES_RE.match(line):
            log_lines = int(m.group("n"))
    return LoadSummary(client_status_counts=counts, service_exit_codes=exit_codes, log_lines=log_lines)
