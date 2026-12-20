"""heal.evidence.logq: bounded log grep/around and read-only SQL."""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

import pytest

from heal.core.errors import HealError
from heal.evidence import logq

SMALL_LOG = """\
2026-12-16T13:00:00.000Z INFO  app.main service_starting tick_s=1
2026-12-16T13:00:01.000Z ERROR app.services.scheduler check_crashed monitor_id=8 url=http://x/8
  Exception: std::invalid_argument: boom one
2026-12-16T13:00:01.100Z INFO  app.services.scheduler cycle_finished checked=3
2026-12-16T13:00:02.000Z WARNING app.seed seed_entry_invalid index=38 monitor_id=18
2026-12-16T13:00:03.000Z ERROR app.services.scheduler check_crashed monitor_id=18 url=http://x/18
  Exception: std::exception: boom two
  at frame 2
2026-12-16T13:00:04.000Z ERROR app.services.scheduler check_crashed monitor_id=8 url=http://x/8
  Exception: std::invalid_argument: boom three
"""


@pytest.fixture
def small_log(tmp_path: Path) -> Path:
    p = tmp_path / "service.log"
    p.write_text(SMALL_LOG, encoding="utf-8")
    return p


# --------------------------------------------------------------------- grep


def test_grep_event_includes_details_and_line_numbers(small_log: Path) -> None:
    out = logq.grep(small_log, event="check_crashed").splitlines()
    assert out[0].startswith("2: ") and "monitor_id=8" in out[0]
    assert out[1] == "3:   Exception: std::invalid_argument: boom one"
    assert out[2].startswith("6: ")
    assert out[3] == "7:   Exception: std::exception: boom two"
    assert out[4] == "8:   at frame 2"
    assert out[5].startswith("9: ") and out[6].startswith("10: ")
    assert out[-1] == "[3 matches, showing 3]"


def test_grep_limit_respected(small_log: Path) -> None:
    out = logq.grep(small_log, event="check_crashed", limit=1).splitlines()
    assert out == [
        "2: " + SMALL_LOG.splitlines()[1],
        "3:   Exception: std::invalid_argument: boom one",
        "[3 matches, showing 1]",
    ]


def test_grep_monitor_matches_field_exactly(small_log: Path) -> None:
    out = logq.grep(small_log, monitor="8")
    assert "monitor_id=18" not in out
    assert out.splitlines()[-1] == "[2 matches, showing 2]"
    out18 = logq.grep(small_log, monitor="18").splitlines()
    assert [ln.split(":")[0] for ln in out18[:-1]] == ["5", "6", "7", "8"]


def test_grep_level_case_insensitive_and_and_filters(small_log: Path) -> None:
    assert logq.grep(small_log, level="warning").splitlines()[-1] == "[1 matches, showing 1]"
    assert logq.grep(small_log, level="WARNING", event="check_crashed").splitlines() == ["[0 matches, showing 0]"]
    assert logq.grep(small_log, level="error", monitor="8").splitlines()[-1] == "[2 matches, showing 2]"


def test_grep_contains_searches_detail_lines(small_log: Path) -> None:
    out = logq.grep(small_log, contains="boom two").splitlines()
    assert out[0].startswith("6: ") and out[-1] == "[1 matches, showing 1]"


def test_grep_rejects_bad_limit_and_missing_file(small_log: Path, tmp_path: Path) -> None:
    with pytest.raises(HealError):
        logq.grep(small_log, limit=0)
    with pytest.raises(HealError, match="not found"):
        logq.grep(tmp_path / "nope.log")


def test_grep_fixture_line_numbers_match_file(baseline_dir: Path) -> None:
    log = baseline_dir / "service.log"
    file_lines = log.read_text(encoding="utf-8").split("\n")
    out = logq.grep(log, event="check_crashed", limit=5).splitlines()
    assert out[-1].startswith("[") and out[-1].endswith("showing 5]")
    body = out[:-1]
    assert len(body) >= 10  # 5 events, each with its exception line
    for entry in body:
        num, text = entry.split(": ", 1)
        assert file_lines[int(num) - 1] == text
    assert body[0].startswith("159: ") and body[1].startswith("160:   Exception:")


def test_grep_fixture_level_counts(baseline_dir: Path) -> None:
    log = baseline_dir / "service.log"
    expected = sum(1 for ln in log.read_text().splitlines() if " WARNING " in ln[:40])
    assert logq.grep(log, level="warning", limit=1).splitlines()[-1] == f"[{expected} matches, showing 1]"


# ------------------------------------------------------------------- around


def test_around_clamped_and_numbered(small_log: Path) -> None:
    out = logq.around(small_log, 2, context=3).splitlines()
    assert [ln.split(":")[0] for ln in out[:-1]] == ["1", "2", "3", "4", "5"]
    assert out[-1] == "[lines 1-5 of 10]"
    tail = logq.around(small_log, 10, context=2).splitlines()
    assert tail[-2] == "10:   Exception: std::invalid_argument: boom three"
    assert tail[-1] == "[lines 8-10 of 10]"


def test_around_fixture_matches_file(baseline_dir: Path) -> None:
    log = baseline_dir / "service.log"
    file_lines = log.read_text(encoding="utf-8").split("\n")
    out = logq.around(log, 160, context=2).splitlines()
    for entry in out[:-1]:
        num, text = entry.split(": ", 1)
        assert file_lines[int(num) - 1] == text
    assert out[-1] == f"[lines 158-162 of {len(file_lines) - 1}]"


@pytest.mark.parametrize("line", [0, -1, 11])
def test_around_out_of_range(small_log: Path, line: int) -> None:
    with pytest.raises(HealError, match="out of range"):
        logq.around(small_log, line)


def test_around_negative_context(small_log: Path) -> None:
    with pytest.raises(HealError):
        logq.around(small_log, 3, context=-1)


# ----------------------------------------------------------------------- db


@pytest.fixture
def db_copy(tmp_path: Path, baseline_dir: Path) -> Path:
    dst = tmp_path / "url_monitor.db"
    shutil.copyfile(baseline_dir / "url_monitor.db", dst)
    return dst


def _count(db: Path, table: str) -> int:
    with sqlite3.connect(db) as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_db_select_table_and_cap(baseline_dir: Path) -> None:
    out = logq.db_query(baseline_dir / "url_monitor.db", "SELECT id, status FROM monitors ORDER BY id", limit=3)
    lines = out.splitlines()
    assert lines[0].split("|")[0].strip() == "id" and "status" in lines[0]
    assert set(lines[1]) <= {"-", "+"}
    assert [ln.split("|")[0].strip() for ln in lines[2:5]] == ["1", "2", "3"]
    assert lines[-1] == "[limit reached: showing 3 rows, more exist]"
    assert len(lines) == 6


def test_db_with_comments_and_trailing_semicolon(baseline_dir: Path) -> None:
    sql = "-- count\n/* block; with semicolon */ WITH c AS (SELECT COUNT(*) AS n FROM monitors) SELECT n FROM c;  -- done"
    out = logq.db_query(baseline_dir / "url_monitor.db", sql).splitlines()
    assert out[0] == "n" and out[-1] == "[1 rows]"
    assert int(out[2]) == _count(baseline_dir / "url_monitor.db", "monitors")


def test_db_null_rendering_and_semicolon_in_string(db_copy: Path) -> None:
    out = logq.db_query(db_copy, "SELECT NULL AS a, 'x;y' AS b").splitlines()
    assert out[2].split("|")[0].strip() == "NULL" and "x;y" in out[2]


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM monitors",
        "UPDATE monitors SET status='DOWN'",
        "INSERT INTO monitors(url, created_at, updated_at) VALUES ('u', 'a', 'b')",
        "DROP TABLE checks",
        "PRAGMA journal_mode=DELETE",
        "ATTACH DATABASE 'x.db' AS x",
        "SELECT 1; DELETE FROM monitors",
        "SELECT 1; SELECT 2",
        "/* SELECT */ DELETE FROM monitors",
        "",
        "  -- only a comment",
        "SELECT 'unterminated",
    ],
)
def test_db_rejects_non_select(db_copy: Path, sql: str) -> None:
    before = _count(db_copy, "monitors")
    with pytest.raises(HealError, match="rejected"):
        logq.db_query(db_copy, sql)
    assert _count(db_copy, "monitors") == before


def test_db_with_prefixed_write_blocked_by_readonly_guards(db_copy: Path) -> None:
    before = _count(db_copy, "monitors")
    with pytest.raises(HealError):
        logq.db_query(db_copy, "WITH x AS (SELECT 1) DELETE FROM monitors")
    assert _count(db_copy, "monitors") == before


def test_db_opened_read_only(db_copy: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, dict]] = []
    real_connect = sqlite3.connect

    def spy(database, *args, **kwargs):  # type: ignore[no-untyped-def]
        seen.append((str(database), kwargs))
        return real_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", spy)
    logq.db_query(db_copy, "SELECT 1 AS one")
    assert seen and seen[0][0].startswith("file:") and seen[0][0].endswith("?mode=ro")
    assert seen[0][1].get("uri") is True


def test_db_missing_file_and_bad_sql(tmp_path: Path, db_copy: Path) -> None:
    with pytest.raises(HealError, match="not found"):
        logq.db_query(tmp_path / "nope.db", "SELECT 1")
    assert not (tmp_path / "nope.db").exists()
    with pytest.raises(HealError, match="query failed"):
        logq.db_query(db_copy, "SELECT * FROM no_such_table")
    with pytest.raises(HealError):
        logq.db_query(db_copy, "SELECT 1", limit=0)


def test_db_runaway_query_interrupted(db_copy: Path) -> None:
    sql = "WITH RECURSIVE r(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM r) SELECT COUNT(*) FROM r"
    with pytest.raises(HealError, match="query failed"):
        logq.db_query(db_copy, sql)
