"""Artifact parsers: one module per format, plus parse_artifacts().

OWNER: dev-parsers. Public signatures below are frozen for wave 1; implement the
bodies (and add private helpers freely). Signature changes go through the lead.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from pydantic import ValidationError

from heal.contracts.models import ParsedArtifacts, StageResult, TestCaseResult
from heal.core.io import read_models
from heal.evidence.parsers import clang_tidy, compiler, gtest_text, junit, load_txt, service_log

BUILD_TXT = "build.txt"
TEST_TXT = "test.txt"
LINT_TXT = "lint.txt"
JUNIT_XML = "junit.xml"
LOAD_TXT = "load.txt"
SERVICE_LOG = "service.log"
DB_FILE = "url_monitor.db"
STAGES_JSON = "stages.json"


def _read(path: Path) -> str | None:
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _load_stages(artifacts_dir: Path) -> list[StageResult]:
    for candidate in (artifacts_dir / STAGES_JSON, artifacts_dir.parent / STAGES_JSON):
        if candidate.is_file():
            try:
                return read_models(candidate, StageResult)
            except (ValidationError, ValueError):
                return []
    return []


def merge_tests(
    junit_results: list[TestCaseResult], text_results: list[TestCaseResult]
) -> list[TestCaseResult]:
    """junit.xml is authoritative for the case list and status; test.txt fills in the
    assertion message and file:line where junit lacks them. Cases only in test.txt
    (e.g. junit.xml missing or truncated) are appended in test.txt order."""
    by_name = {r.full_name: r for r in text_results}
    merged: list[TestCaseResult] = []
    seen: set[str] = set()
    for r in junit_results:
        seen.add(r.full_name)
        t = by_name.get(r.full_name)
        if t is None:
            merged.append(r)
            continue
        update: dict[str, object] = {}
        if r.file is None and t.file is not None:
            update.update(file=t.file, line=t.line, message=t.message or r.message)
        elif not r.message and t.message:
            update["message"] = t.message
        if r.duration_s is None and t.duration_s is not None:
            update["duration_s"] = t.duration_s
        merged.append(r.model_copy(update=update) if update else r)
    merged.extend(t for t in text_results if t.full_name not in seen)
    return merged


def parse_artifacts(artifacts_dir: Path, stages: list[StageResult] | None = None) -> ParsedArtifacts:
    """Parse every known file in a ci-artifacts dir; missing files yield empty fields."""
    d = Path(artifacts_dir)
    result = ParsedArtifacts(
        artifacts_dir=str(artifacts_dir),
        stages=list(stages) if stages is not None else _load_stages(d),
    )

    if (text := _read(d / BUILD_TXT)) is not None:
        result.build_diagnostics = compiler.parse(text, BUILD_TXT)

    text_tests: list[TestCaseResult] = []
    if (text := _read(d / TEST_TXT)) is not None:
        result.test_build_diagnostics = compiler.parse(text, TEST_TXT)
        text_tests = gtest_text.parse(text)

    if (text := _read(d / LINT_TXT)) is not None:
        result.lint = clang_tidy.parse(text)

    try:
        junit_tests = junit.parse(d / JUNIT_XML)
    except ET.ParseError:
        junit_tests = []  # truncated/corrupt junit.xml: fall back to test.txt alone
    result.tests = merge_tests(junit_tests, text_tests)

    if (text := _read(d / LOAD_TXT)) is not None:
        result.load = load_txt.parse(text)

    if (text := _read(d / SERVICE_LOG)) is not None:
        result.log, result.log_unparsed = service_log.parse(text)

    if (d / DB_FILE).is_file():
        result.db_path = str(d / DB_FILE)

    return result
