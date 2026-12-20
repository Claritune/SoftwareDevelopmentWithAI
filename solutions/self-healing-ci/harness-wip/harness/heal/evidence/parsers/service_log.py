"""service.log events with attached exception detail lines.

OWNER: dev-parsers. Public signatures below are frozen for wave 1; implement the
bodies (and add private helpers freely). Signature changes go through the lead.

Format (url-monitor-service spec §7)::

    <ts>Z <LEVEL padded to 5> <logger> <event> key=value key='quoted value' ...
      Exception: <type>: <what>
      Caused by: <type>: <what>

Quoted values come from the service's ``repr()``: single quotes, or double quotes
when the text contains a single quote; ``\\``, the quote char, ``\\n``, ``\\r``,
``\\t`` are backslash-escaped. Every input line ends up in exactly one place: an
event (``LogRecord``), an attached detail line (``LogRecord.exception``) or
``UnparsedLine``.
"""

from __future__ import annotations

import re

from heal.contracts.models import LogRecord, UnparsedLine
from heal.evidence.parsers._text import split_lines

HEADER_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}T\S+Z) (?P<level>[A-Z]+) +(?P<logger>\S+) (?P<event>\S+)(?: (?P<rest>.*))?$"
)
KEY_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_.\-]*")
_ESCAPES = {"n": "\n", "r": "\r", "t": "\t"}


class _KvError(ValueError):
    pass


def _read_quoted(rest: str, i: int) -> tuple[str, int]:
    """rest[i] is the opening quote; returns (unescaped value, index after closing quote)."""
    quote = rest[i]
    i += 1
    buf: list[str] = []
    while i < len(rest):
        c = rest[i]
        if c == "\\" and i + 1 < len(rest):
            nxt = rest[i + 1]
            buf.append(_ESCAPES.get(nxt, nxt))
            i += 2
            continue
        if c == quote:
            return "".join(buf), i + 1
        buf.append(c)
        i += 1
    raise _KvError("unterminated quote")


def parse_fields(rest: str) -> dict[str, str]:
    """`a=1 name='Search API' q=''` -> {"a": "1", "name": "Search API", "q": ""}.

    Raises ValueError on a token that is not key=value or on an unterminated quote.
    """
    fields: dict[str, str] = {}
    i, n = 0, len(rest)
    while i < n:
        if rest[i] == " ":
            i += 1
            continue
        km = KEY_RE.match(rest, i)
        if not km or km.end() >= n or rest[km.end()] != "=":
            raise _KvError(f"not a key=value token at column {i}")
        key = km.group(0)
        i = km.end() + 1
        if i < n and rest[i] in "'\"":
            value, i = _read_quoted(rest, i)
            if i < n and rest[i] != " ":
                raise _KvError(f"garbage after quoted value at column {i}")
        else:
            end = rest.find(" ", i)
            end = n if end == -1 else end
            value = rest[i:end]
            i = end
        fields[key] = value
    return fields


def _parse_event(line_no: int, raw: str) -> LogRecord | None:
    m = HEADER_RE.match(raw)
    if not m:
        return None
    try:
        fields = parse_fields(m.group("rest") or "")
    except _KvError:
        return None
    return LogRecord(
        line_no=line_no,
        ts=m.group("ts"),
        level=m.group("level"),
        logger=m.group("logger"),
        event=m.group("event"),
        fields=fields,
        raw=raw,
    )


def parse(text: str) -> tuple[list[LogRecord], list[UnparsedLine]]:
    """Events in file order, plus every line that is neither an event nor a detail line.

    An indented, non-blank line directly after an event (or after another detail
    line of that event) is attached to the event's ``exception`` list, stripped.
    An indented line with no owning event (file start, or after an unparsed line)
    is returned as ``UnparsedLine``.
    """
    records: list[LogRecord] = []
    unparsed: list[UnparsedLine] = []
    owner: LogRecord | None = None
    for line_no, raw in enumerate(split_lines(text), start=1):
        if raw[:1] in (" ", "\t") and raw.strip():
            if owner is not None:
                owner.exception.append(raw.strip())
            else:
                unparsed.append(UnparsedLine(line_no=line_no, raw=raw))
            continue
        record = _parse_event(line_no, raw)
        if record is None:
            unparsed.append(UnparsedLine(line_no=line_no, raw=raw))
            owner = None
        else:
            records.append(record)
            owner = record
    return records, unparsed
