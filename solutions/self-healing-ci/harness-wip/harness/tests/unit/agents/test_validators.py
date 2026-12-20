"""Pure validator functions."""

from __future__ import annotations

import pytest

from heal.agents import validators as v
from heal.contracts.models import FlakeReport, TriageSnapshot
from heal.core.io import read_model, write_model
from tests.fixtures.temp_repo import SPEC

from .conftest import CLUSTERS, FLAKE, make_diff


def test_spec_sections_from_service_style_headings():
    sections = v.spec_sections(SPEC + "\n### 3.2 Sub section\n```\n## 9. In a fence\n```\n")
    assert sections == {"1": "Monitors", "3": "Status state machine", "7": "Logging", "3.2": "Sub section"}


def test_real_service_spec_resolves(real_workspace):
    text = (real_workspace / "url-monitor-service" / "docs" / "spec.md").read_text()
    sections = v.spec_sections(text)
    assert {"1", "2", "3", "7"} <= set(sections)


@pytest.mark.parametrize("ref,number", [
    ("§3", "3"), ("§3.2", "3.2"), ("§3 Status state machine", "3"), ("§ 7. Logging", "7"),
    ("3", None), ("spec 3", None), ("§x", None), ("", None),
])
def test_parse_spec_ref(ref, number):
    assert v.parse_spec_ref(ref) == number


def test_check_spec_ref_messages():
    sections = v.spec_sections(SPEC)
    assert v.check_spec_ref("§3 anything", sections, "x") == []
    assert v.check_spec_ref(None, sections, "x") == []
    assert "does not resolve" in v.check_spec_ref("§4", sections, "x")[0]
    assert "canonical form" in v.check_spec_ref("chapter 3", sections, "x")[0]


@pytest.mark.parametrize("path,pattern,ok", [
    ("tests/a.cpp", "tests/**", True), ("tests/sub/a.cpp", "tests/**", True),
    ("CMakeLists.txt", "CMakeLists.txt", True), ("tests/CMakeLists.txt", "CMakeLists.txt", False),
    ("src/a.cpp", "tests/**", False), ("src/a.cpp", "src/*.cpp", True), ("src/x/a.cpp", "src/*.cpp", False),
    (".clang-tidy", ".clang-tidy", True), ("docs/spec.md", "docs/**", True),
])
def test_glob_match(path, pattern, ok):
    assert v.glob_match(path, pattern) is ok


def test_coverage_categories():
    problems = v.check_coverage(["C-01", "C-01", "C-03", "C-99"], ["C-01", "C-02"], ["C-01", "C-02", "C-03"])
    assert problems == [
        "coverage: missing cluster C-02",
        "coverage: duplicate cluster C-01 (appears 2 times)",
        "coverage: out-of-domain cluster C-03 (not part of this task)",
        "coverage: unknown cluster C-99",
    ]


def test_strip_claims_recursive():
    data, notes = v.strip_claims({"a": [{"Verified": 1, "b": 2}], "fixed": True})
    assert data == {"a": [{"b": 2}]}
    assert notes == ["ignored agent claim 'a[0].Verified' (only verify/ decides)",
                     "ignored agent claim 'fixed' (only verify/ decides)"]


def test_diff_files_stat_and_normalization():
    d = make_diff("url-monitor-service/src/a.cpp", "url-monitor-service/tests/b.cpp")
    assert v.diff_files(d) == ["url-monitor-service/src/a.cpp", "url-monitor-service/tests/b.cpp"]
    st = v.diff_stat(d)
    assert (st.insertions, st.deletions) == (2, 0)
    a = make_diff("x/a.cpp", body="+int   y;")
    b = make_diff("x/a.cpp", body="+int y ;").replace("index 111..222", "index 333..444")
    kept, dropped = v.collapse_identical({1: a, 2: b, 3: make_diff("x/a.cpp", body="+int z;")})
    assert kept == [1, 3] and dropped == {2: 1}


def test_flaky_rules():
    clusters = {c.id: c for c in CLUSTERS}
    from heal.contracts.models import DispositionKind as K
    assert v.check_flaky([("C-04", K.FLAKY), ("C-03", K.BUG), ("C-01", K.BUG)], clusters, FLAKE, "d") == []
    assert v.check_flaky([("C-04", K.FLAKY)], clusters, None, "d") == [
        "flaky: d C-04: 'flaky' rejected because flake.json is missing"]
    # without a flake report a non-flaky verdict is never forced
    assert v.check_flaky([("C-04", K.BUG)], clusters, FlakeReport(runs_per_test=0, skipped_reason="x"), "d") == []


def test_contract_files_with_computed_fields_round_trip(tmp_path):
    p = write_model(tmp_path / "c.json", TriageSnapshot(run_id="r", clusters=CLUSTERS, evidence_count=5))
    assert '"analyst"' not in p.read_text()  # computed fields are derived on read, never stored
    assert read_model(p, TriageSnapshot).clusters == CLUSTERS
    f = write_model(tmp_path / "f.json", FLAKE)
    assert read_model(f, FlakeReport) == FLAKE
