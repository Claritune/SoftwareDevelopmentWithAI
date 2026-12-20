"""Parsers against the real baseline artifacts and synthetic samples of real formats."""

from __future__ import annotations

import re
import shutil
import sqlite3
from pathlib import Path

import pytest

from heal.contracts.models import StageResult, StageStatus, TestCaseResult
from heal.evidence.parsers import (
    clang_tidy,
    compiler,
    gtest_text,
    junit,
    load_txt,
    merge_tests,
    parse_artifacts,
    service_log,
    sqlite_db,
)

DATA = Path(__file__).parent / "data"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# compiler
# ---------------------------------------------------------------------------


def test_compiler_baseline_build_txt_has_no_diagnostics(baseline_dir: Path) -> None:
    assert compiler.parse(_text(baseline_dir / "build.txt"), "build.txt") == []


def test_compiler_baseline_test_txt(baseline_dir: Path) -> None:
    text = _text(baseline_dir / "test.txt")
    diags = compiler.parse(text, "test.txt")
    grep_count = len(re.findall(r"^\S+:\d+:\d+: error: ", text, flags=re.M))
    assert len(diags) == grep_count == 5
    first = diags[0]
    assert first.artifact == "test.txt"
    assert first.file.startswith("/") and first.file.endswith("/url-monitor-service/tests/test_fleet_smoke.cpp")
    assert (first.line, first.col, first.severity) == (14, 30, "error")
    assert first.message == "use of undeclared identifier 'check_url'"
    assert len(first.context) == 2 and first.context[1].strip() == "|                              ^"
    assert text.splitlines()[first.artifact_line - 1].startswith(first.file + ":14:30:")
    assert [d.line for d in diags[1:]] == [20, 35, 49, 63]
    # make noise and "N errors generated." never leak into context
    assert all(not c.lstrip().startswith(("make", "1 error", "4 errors")) for d in diags for c in d.context)


def test_compiler_gcc_formats() -> None:
    diags = compiler.parse(_text(DATA / "gcc_build.txt"), "build.txt")
    assert [(d.severity, d.line, d.col) for d in diags] == [
        ("fatal error", 9, 10),
        ("warning", 30, 7),
        ("note", 12, 6),
        ("error", 5, None),
    ]
    assert diags[0].message == "missing_header.hpp: No such file or directory"
    assert len(diags[0].context) == 2  # "compilation terminated." is not context
    assert diags[1].message == "unused variable 'x' [-Wunused-variable]"
    assert diags[2].context == []


# ---------------------------------------------------------------------------
# clang-tidy
# ---------------------------------------------------------------------------


def test_clang_tidy_baseline(baseline_dir: Path) -> None:
    text = _text(baseline_dir / "lint.txt")
    findings = clang_tidy.parse(text)
    assert len(findings) == len(re.findall(r"^\S+:\d+:\d+: (error|warning): .*\]$", text, flags=re.M)) == 1
    f = findings[0]
    assert f.file.startswith("/") and f.file.endswith("/url-monitor-service/src/app.cpp")
    assert (f.line, f.col, f.severity) == (112, 12, "error")
    assert f.check == "misc-throw-by-value-catch-by-reference"
    assert f.as_error is True
    assert f.message == "catch handler catches by value; should catch by reference instead"
    assert f.artifact_line == 26


def test_clang_tidy_multi_check_notes_and_brackets_in_message() -> None:
    findings = clang_tidy.parse(_text(DATA / "lint_multi.txt"))
    assert [(x.severity, x.check, x.as_error) for x in findings] == [
        ("error", "misc-throw-by-value-catch-by-reference", True),
        ("warning", "llvm-else-after-return,readability-else-after-return", False),
        ("note", "", False),
        ("error", "bugprone-x", False),
    ]
    assert findings[3].message == "'x' is a [weird] name"


# ---------------------------------------------------------------------------
# junit + gtest text
# ---------------------------------------------------------------------------


def test_junit_baseline_not_built(baseline_dir: Path) -> None:
    results = junit.parse(baseline_dir / "junit.xml")
    assert len(results) == 1
    r = results[0]
    assert r.full_name == "url_monitor_tests_NOT_BUILT"
    assert r.status == "not_run"
    assert r.not_built is True
    assert r.message == "Unable to find executable"


def test_gtest_text_baseline_not_built(baseline_dir: Path) -> None:
    results = gtest_text.parse(_text(baseline_dir / "test.txt"))
    assert len(results) == 1
    r = results[0]
    assert (r.full_name, r.status, r.not_built, r.duration_s) == (
        "url_monitor_tests_NOT_BUILT",
        "not_run",
        True,
        0.0,
    )
    assert r.message == "Unable to find executable: url_monitor_tests_NOT_BUILT"


def test_junit_missing_file(tmp_path: Path) -> None:
    assert junit.parse(tmp_path / "junit.xml") == []


def test_junit_failures_sample() -> None:
    results = {r.full_name: r for r in junit.parse(DATA / "junit_failures.xml")}
    assert list(results) == [
        "HealthTest.ReturnsOk",
        "StateMachineTest.GoesDownAfterThreshold",
        "SchedulerTest.StopsOnSignal",
        "PaginationTest.Clamps/0",
        "LoggingTest.DISABLED_Verbose",
    ]
    ok = results["HealthTest.ReturnsOk"]
    assert (ok.suite, ok.name, ok.status, ok.message, ok.duration_s) == ("HealthTest", "ReturnsOk", "passed", "", 0.01)
    fail = results["StateMachineTest.GoesDownAfterThreshold"]
    assert fail.status == "failed"
    assert (fail.file, fail.line) == ("/work/url-monitor-service/tests/test_checker.cpp", 42)
    assert fail.message.splitlines()[0] == "Expected equality of these values:"
    assert '"DOWN"' in fail.message
    assert results["SchedulerTest.StopsOnSignal"].message == "Timeout"
    assert results["PaginationTest.Clamps/0"].suite == "PaginationTest"
    assert results["PaginationTest.Clamps/0"].name == "Clamps/0"
    assert results["LoggingTest.DISABLED_Verbose"].status == "skipped"
    assert not any(r.not_built for r in results.values())


def test_gtest_text_failures_sample() -> None:
    text = _text(DATA / "ctest_failures.txt")
    results = {r.full_name: r for r in gtest_text.parse(text)}
    assert len(results) == len(re.findall(r"^\s*\d+/\d+ Test\s+#", text, flags=re.M)) == 5
    assert results["HealthTest.ReturnsOk"].status == "passed"
    fail = results["StateMachineTest.GoesDownAfterThreshold"]
    assert fail.status == "failed"
    assert (fail.file, fail.line, fail.duration_s) == ("/work/url-monitor-service/tests/test_checker.cpp", 42, 0.02)
    # both assertion blocks, in order, without the gtest [ TAG ] lines
    assert fail.message == (
        "Expected equality of these values:\n"
        "  tracker.status()\n"
        '    Which is: "UP"\n'
        '  "DOWN"\n'
        "\n"
        "Value of: transition.has_value()\n"
        "  Actual: false\n"
        "Expected: true"
    )
    timeout = results["SchedulerTest.StopsOnSignal"]
    assert (timeout.status, timeout.message, timeout.file, timeout.duration_s) == ("failed", "Timeout", None, 60.01)
    seg = results["PaginationTest.Clamps/0"]
    assert (seg.status, seg.message) == ("failed", "Exception: SegFault")
    assert results["LoggingTest.DISABLED_Verbose"].status == "skipped"


def test_merge_enriches_junit_with_text() -> None:
    j = [
        TestCaseResult(suite="S", name="a", status="failed", message="Failed"),
        TestCaseResult(suite="S", name="b", status="passed", duration_s=0.1),
    ]
    t = [
        TestCaseResult(suite="S", name="a", status="failed", message="boom", file="/x.cpp", line=3),
        TestCaseResult(suite="S", name="c", status="failed", message="only in text"),
    ]
    merged = merge_tests(j, t)
    assert [m.full_name for m in merged] == ["S.a", "S.b", "S.c"]
    assert (merged[0].message, merged[0].file, merged[0].line) == ("boom", "/x.cpp", 3)
    assert merged[1] == j[1]


# ---------------------------------------------------------------------------
# load.txt
# ---------------------------------------------------------------------------


def test_load_txt_baseline(baseline_dir: Path) -> None:
    s = load_txt.parse(_text(baseline_dir / "load.txt"))
    assert s.client_status_counts == {"200": 747, "201": 37, "204": 12, "404": 70, "409": 11, "422": 21, "500": 2}
    assert s.service_exit_codes == [0, 0]
    assert s.log_lines == 1416


def test_load_txt_empty_and_odd() -> None:
    assert load_txt.parse("") == load_txt.parse("nothing here")
    s = load_txt.parse("service exit codes: [-15, 1]\nclient-side responses: {500: 3, 'error': 2}\n")
    assert s.service_exit_codes == [-15, 1]
    assert s.client_status_counts == {"500": 3, "error": 2}
    assert s.log_lines is None


# ---------------------------------------------------------------------------
# service.log
# ---------------------------------------------------------------------------


def test_service_log_baseline_accounts_for_every_line(baseline_dir: Path) -> None:
    text = _text(baseline_dir / "service.log")
    total = text.count("\n")  # == wc -l
    indented = len(re.findall(r"^  \S", text, flags=re.M))
    records, unparsed = service_log.parse(text)
    attached = sum(len(r.exception) for r in records)
    assert total == 1416
    assert attached == indented == 24
    assert unparsed == []
    assert len(records) + attached + len(unparsed) == total
    levels = {lvl: sum(1 for r in records if r.level == lvl) for lvl in ("INFO", "WARNING", "ERROR")}
    assert levels == {"INFO": 1352, "WARNING": 15, "ERROR": 25}
    lines = text.split("\n")
    assert all(lines[r.line_no - 1] == r.raw for r in records)


def test_service_log_baseline_exception_attaches_to_owner(baseline_dir: Path) -> None:
    records, _ = service_log.parse(_text(baseline_dir / "service.log"))
    by_line = {r.line_no: r for r in records}
    crash = by_line[159]
    assert (crash.event, crash.logger, crash.level) == ("check_crashed", "app.services.scheduler", "ERROR")
    assert crash.fields == {"monitor_id": "8", "url": "http://127.0.0.1:8900/user-profile/health"}
    assert crash.exception == [
        "Exception: std::invalid_argument: 1 validation error for CheckResult: "
        "response_time_ms should be greater than or equal to 0 [input_value=-2006]"
    ]
    failed = by_line[697]
    assert failed.event == "request_failed"
    assert failed.exception == ["Exception: std::exception: std::exception"]
    assert 160 not in by_line and 698 not in by_line


def test_service_log_baseline_quoted_values(baseline_dir: Path) -> None:
    records, _ = service_log.parse(_text(baseline_dir / "service.log"))
    by_line = {r.line_no: r for r in records}
    assert by_line[11].fields["name"] == "Search API"
    assert by_line[45].fields["query"] == ""
    assert by_line[52].fields["query"] == "limit=10&offset=0"
    assert by_line[52].fields["status"] == "200"
    assert by_line[40].fields["first_error"] == "URL scheme should be 'http' or 'https'"
    assert by_line[1].ts == "2026-12-16T13:27:58.819Z" and by_line[1].level == "INFO"


def test_service_log_edge_cases() -> None:
    text = _text(DATA / "service_edge.log")
    records, unparsed = service_log.parse(text)
    total = text.count("\n")
    assert len(records) + sum(len(r.exception) for r in records) + len(unparsed) == total == 17
    by_event = {r.event: r for r in records}
    assert by_event["seed_monitor_created"].fields == {"name": "it's a \\path\nnext", "tags": "None"}
    crashed = by_event["cycle_crashed"]
    assert crashed.fields == {}
    assert crashed.exception == [
        "Exception: std::runtime_error: cycle failed",
        "Caused by: std::system_error: database is locked",
    ]
    assert [u.line_no for u in unparsed] == [12, 13, 14, 15, 16]
    assert unparsed[0].raw == "garbage line without a header"
    assert unparsed[1].raw == ""
    assert unparsed[2].raw == "  orphan detail line after garbage"  # no owner -> unparsed
    assert records[-1].event == "service_stopped" and records[-1].line_no == 17


def test_parse_fields_direct() -> None:
    assert service_log.parse_fields("a=1 b='x y=z' c=\"it's\" d=") == {"a": "1", "b": "x y=z", "c": "it's", "d": ""}
    with pytest.raises(ValueError):
        service_log.parse_fields("free text")


def test_service_log_leading_indented_line_is_unparsed() -> None:
    records, unparsed = service_log.parse("  Exception: x\n2026-12-16T00:00:00.000Z INFO  a b\n")
    assert [u.line_no for u in unparsed] == [1]
    assert records[0].exception == []


# ---------------------------------------------------------------------------
# sqlite
# ---------------------------------------------------------------------------


def test_sqlite_query_baseline(baseline_dir: Path) -> None:
    rows = sqlite_db.query(baseline_dir / "url_monitor.db", "SELECT COUNT(*) AS n FROM monitors")
    assert rows[0]["n"] > 0
    rows = sqlite_db.query(
        baseline_dir / "url_monitor.db", "SELECT id, status FROM monitors WHERE id = ?", (1,)
    )
    assert rows == [{"id": 1, "status": rows[0]["status"]}]


def test_sqlite_is_read_only(tmp_path: Path, baseline_dir: Path) -> None:
    db = tmp_path / "copy.db"
    shutil.copyfile(baseline_dir / "url_monitor.db", db)
    with pytest.raises(sqlite3.OperationalError):
        sqlite_db.query(db, "DELETE FROM monitors")
    with pytest.raises(FileNotFoundError):
        sqlite_db.query(tmp_path / "missing.db", "SELECT 1")
    assert not (tmp_path / "missing.db").exists()


# ---------------------------------------------------------------------------
# parse_artifacts
# ---------------------------------------------------------------------------


def test_parse_artifacts_baseline(baseline_dir: Path) -> None:
    p = parse_artifacts(baseline_dir)
    assert [(s.stage.value, s.status.value) for s in p.stages] == [
        ("build", "pass"),
        ("lint", "fail"),
        ("test", "fail"),
        ("load", "pass"),
    ]
    assert p.build_diagnostics == []
    assert len(p.test_build_diagnostics) == 5
    assert len(p.lint) == 1
    assert len(p.tests) == 1 and p.tests[0].not_built and p.tests[0].status == "not_run"
    assert p.load is not None and p.load.log_lines == 1416
    assert len(p.log) == 1392 and p.log_unparsed == []
    assert p.db_path == str(baseline_dir / "url_monitor.db")
    assert p.artifacts_dir == str(baseline_dir)


def test_parse_artifacts_is_deterministic(baseline_dir: Path) -> None:
    a = parse_artifacts(baseline_dir)
    b = parse_artifacts(baseline_dir)
    assert a == b
    assert a.model_dump_json() == b.model_dump_json()


def test_parse_artifacts_empty_dir(tmp_path: Path) -> None:
    p = parse_artifacts(tmp_path)
    assert p.stages == [] and p.tests == [] and p.log == [] and p.load is None and p.db_path is None


def test_parse_artifacts_stages_arg_and_parent_stages(tmp_path: Path, baseline_dir: Path) -> None:
    art = tmp_path / "ci-artifacts"
    art.mkdir()
    shutil.copyfile(baseline_dir / "stages.json", tmp_path / "stages.json")
    assert len(parse_artifacts(art).stages) == 4
    given = [StageResult(stage="build", status=StageStatus.FAIL)]
    assert parse_artifacts(art, given).stages == given


def test_parse_artifacts_merges_junit_and_text(tmp_path: Path) -> None:
    shutil.copyfile(DATA / "ctest_failures.txt", tmp_path / "test.txt")
    shutil.copyfile(DATA / "junit_failures.xml", tmp_path / "junit.xml")
    p = parse_artifacts(tmp_path)
    by = {t.full_name: t for t in p.tests}
    assert len(by) == 5
    fail = by["StateMachineTest.GoesDownAfterThreshold"]
    assert (fail.file, fail.line) == ("/work/url-monitor-service/tests/test_checker.cpp", 42)
    assert by["SchedulerTest.StopsOnSignal"].message == "Timeout"
    assert p.test_build_diagnostics == []


def test_parse_artifacts_corrupt_junit_falls_back_to_text(tmp_path: Path) -> None:
    shutil.copyfile(DATA / "ctest_failures.txt", tmp_path / "test.txt")
    (tmp_path / "junit.xml").write_text("<testsuite><testcase name=", encoding="utf-8")
    p = parse_artifacts(tmp_path)
    assert len(p.tests) == 5
    assert p.tests[1].message.startswith("Expected equality")
