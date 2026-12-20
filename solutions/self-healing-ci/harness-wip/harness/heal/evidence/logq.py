"""Read-only query tools for agents: heal log grep/around, heal db query.

OWNER: dev-tools. Public signatures below are frozen for wave 1; implement the
bodies (and add private helpers freely). Signature changes go through the lead.

The log scan is self-contained (no dependency on heal.evidence.parsers):
event lines are `<ts> <LEVEL> <logger> <event> k=v...` (level space-padded);
lines starting with two spaces are detail lines of the preceding event line.
Line numbers are 1-based and match `grep -n` on the file.
"""

from __future__ import annotations

import re
import sqlite3
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

from heal.core.errors import HealError

_MAX_LINE_CHARS = 2000
_MAX_CELL_CHARS = 200
_MAX_CONTEXT = 500
_PROGRESS_EVERY_OPS = 1000
_MAX_PROGRESS_CALLS = 100_000  # ~1e8 VM ops, then the query is interrupted

_EVENT_RE = re.compile(r"^(?P<ts>\d{4}-\d\d-\d\dT\S+) +(?P<level>[A-Za-z]+) +(?P<logger>\S+) +(?P<event>\S+)")


# ---------------------------------------------------------------------------
# Log helpers
# ---------------------------------------------------------------------------


@dataclass
class _Record:
    start: int  # 1-based line number of the head line
    head: str
    event: str | None = None
    level: str | None = None
    details: list[str] = field(default_factory=list)

    def lines(self) -> list[tuple[int, str]]:
        return [(self.start + i, text) for i, text in enumerate([self.head, *self.details])]


def _read_lines(log_path: Path) -> list[str]:
    if not log_path.is_file():
        raise HealError(f"log file not found: {log_path}")
    text = log_path.read_text(encoding="utf-8", errors="replace")
    # split("\n") (not splitlines) so numbering matches grep -n / editors.
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return [ln.removesuffix("\r") for ln in lines]


def _records(lines: list[str]) -> list[_Record]:
    out: list[_Record] = []
    for idx, text in enumerate(lines, start=1):
        if text.startswith("  ") and out and out[-1].event is not None:
            out[-1].details.append(text)
            continue
        m = _EVENT_RE.match(text)
        if m:
            out.append(_Record(start=idx, head=text, event=m.group("event"), level=m.group("level")))
        else:
            out.append(_Record(start=idx, head=text))
    return out


def _fmt(line_no: int, text: str) -> str:
    if len(text) > _MAX_LINE_CHARS:
        text = f"{text[:_MAX_LINE_CHARS]} ...[truncated {len(text) - _MAX_LINE_CHARS} chars]"
    return f"{line_no}: {text}"


def _matches(
    rec: _Record, event: str | None, monitor_re: re.Pattern[str] | None, level: str | None, contains: str | None
) -> bool:
    if event is not None and rec.event != event:
        return False
    if level is not None and (rec.level is None or rec.level.upper() != level.upper()):
        return False
    if monitor_re is not None and (rec.event is None or not monitor_re.search(rec.head)):
        return False
    return contains is None or any(contains in text for text in [rec.head, *rec.details])


def grep(
    log_path: Path,
    *,
    event: str | None = None,
    monitor: str | None = None,
    level: str | None = None,
    contains: str | None = None,
    limit: int = 50,
) -> str:
    """Matching event lines (with their exception details), line-numbered, at most `limit`.

    Filters combine with AND: `event` exact, `level` case-insensitive, `monitor`
    matches the `monitor_id=<value>` field, `contains` is a substring of the event
    line or one of its detail lines.
    """
    if limit < 1:
        raise HealError(f"limit must be >= 1, got {limit}")
    monitor_re = (
        re.compile(rf"(?:^|\s)monitor_id={re.escape(monitor.strip())}(?:\s|$)") if monitor is not None else None
    )
    out: list[str] = []
    total = 0
    for rec in _records(_read_lines(log_path)):
        if not _matches(rec, event, monitor_re, level, contains):
            continue
        total += 1
        if total <= limit:
            out.extend(_fmt(n, t) for n, t in rec.lines())
    shown = min(total, limit)
    out.append(f"[{total} matches, showing {shown}]")
    return "\n".join(out)


def around(log_path: Path, line: int, context: int = 5) -> str:
    """Lines [line-context, line+context], line-numbered."""
    lines = _read_lines(log_path)
    if not lines:
        raise HealError(f"log file is empty: {log_path}")
    if line < 1 or line > len(lines):
        raise HealError(f"line {line} out of range: {log_path} has {len(lines)} lines")
    if context < 0:
        raise HealError(f"context must be >= 0, got {context}")
    context = min(context, _MAX_CONTEXT)
    first = max(1, line - context)
    last = min(len(lines), line + context)
    out = [_fmt(n, lines[n - 1]) for n in range(first, last + 1)]
    out.append(f"[lines {first}-{last} of {len(lines)}]")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# SQL helpers
# ---------------------------------------------------------------------------

_ALLOWED_AUTH = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}


def _strip_sql(sql: str) -> list[str]:
    """Remove comments; split on `;` outside quotes. Returns non-empty statements."""
    stmts: list[str] = []
    buf: list[str] = []
    i, n = 0, len(sql)
    closers = {"'": "'", '"': '"', "`": "`", "[": "]"}
    while i < n:
        ch = sql[i]
        if ch in closers:
            close = closers[ch]
            j = i + 1
            while j < n:
                if sql[j] == close:
                    if close != "]" and j + 1 < n and sql[j + 1] == close:  # doubled quote escape
                        j += 2
                        continue
                    break
                j += 1
            if j >= n:
                raise HealError("SQL rejected: unterminated quoted string or identifier")
            buf.append(sql[i : j + 1])
            i = j + 1
        elif sql.startswith("--", i):
            j = sql.find("\n", i)
            i = n if j < 0 else j + 1
            buf.append(" ")
        elif sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            i = n if j < 0 else j + 2
            buf.append(" ")
        elif ch == ";":
            stmts.append("".join(buf))
            buf = []
            i += 1
        else:
            buf.append(ch)
            i += 1
    stmts.append("".join(buf))
    return [s.strip() for s in stmts if s.strip()]


def _validate_sql(sql: str) -> str:
    stmts = _strip_sql(sql)
    if not stmts:
        raise HealError("SQL rejected: empty statement")
    if len(stmts) > 1:
        raise HealError(f"SQL rejected: exactly one statement allowed, got {len(stmts)}")
    stmt = stmts[0]
    first = re.match(r"[A-Za-z]+", stmt)
    keyword = first.group(0).upper() if first else ""
    if keyword not in ("SELECT", "WITH"):
        raise HealError(f"SQL rejected: only SELECT/WITH statements are allowed (got {keyword or stmt[:20]!r})")
    return stmt


def _authorizer(action: int, *_args: object) -> int:
    return sqlite3.SQLITE_OK if action in _ALLOWED_AUTH else sqlite3.SQLITE_DENY


def _open_ro(db_path: Path) -> sqlite3.Connection:
    if not db_path.is_file():
        raise HealError(f"database not found: {db_path}")
    uri = f"file:{urllib.parse.quote(str(db_path.resolve()))}?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True)
        conn.execute("PRAGMA query_only=ON")
    except sqlite3.Error as exc:
        raise HealError(f"cannot open database read-only: {db_path}: {exc}") from exc
    conn.set_authorizer(_authorizer)
    calls = 0

    def _progress() -> int:
        nonlocal calls
        calls += 1
        return 1 if calls > _MAX_PROGRESS_CALLS else 0

    conn.set_progress_handler(_progress, _PROGRESS_EVERY_OPS)
    return conn


def _cell(value: object) -> str:
    if value is None:
        text = "NULL"
    elif isinstance(value, bytes):
        text = f"<blob {len(value)} bytes>"
    else:
        text = str(value).replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
    if len(text) > _MAX_CELL_CHARS:
        text = text[:_MAX_CELL_CHARS] + "..."
    return text


def _table(headers: list[str], rows: list[list[str]]) -> list[str]:
    widths = [len(h) for h in headers]
    for row in rows:
        widths = [max(w, len(c)) for w, c in zip(widths, row, strict=True)]

    def line(cells: list[str]) -> str:
        return " | ".join(c.ljust(w) for c, w in zip(cells, widths, strict=True)).rstrip()

    return [line(headers), "-+-".join("-" * w for w in widths), *(line(r) for r in rows)]


def db_query(db_path: Path, sql: str, limit: int = 200) -> str:
    """Run one read-only SELECT/WITH statement; tabular text, at most `limit` rows."""
    if limit < 1:
        raise HealError(f"limit must be >= 1, got {limit}")
    stmt = _validate_sql(sql)
    conn = _open_ro(db_path)
    try:
        cur = conn.execute(stmt)
        if cur.description is None:
            raise HealError("SQL rejected: statement returns no rows")
        headers = [d[0] for d in cur.description]
        raw = cur.fetchmany(limit + 1)
    except sqlite3.Error as exc:
        raise HealError(f"query failed: {exc}") from exc
    finally:
        conn.close()
    more = len(raw) > limit
    rows = [[_cell(v) for v in r] for r in raw[:limit]]
    out = _table(headers, rows)
    out.append(f"[limit reached: showing {limit} rows, more exist]" if more else f"[{len(rows)} rows]")
    return "\n".join(out)
