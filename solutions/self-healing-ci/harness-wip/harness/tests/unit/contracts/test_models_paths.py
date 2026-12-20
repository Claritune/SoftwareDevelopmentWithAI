from __future__ import annotations

import pytest
from pydantic import ValidationError

from heal.contracts.models import (
    ALL_CHECKS, Bug, BugClass, CheckResult, CheckStatus, Cluster, Domain, AnalystDomain,
    Selection, Severity, Source, StageResult, TestCaseResult, VerifyResult,
)
from heal.contracts.paths import WorkspacePaths, candidate_branch
from heal.core.io import read_models


def _result(statuses):
    return VerifyResult(bug_id="B-1", k=1, branch="b",
                        checks=[CheckResult(check=c, status=s) for c, s in zip(ALL_CHECKS, statuses)])


def test_verified_is_computed_and_requires_all_checks():
    assert _result([CheckStatus.PASS] * 6 + [CheckStatus.NA, CheckStatus.PASS]).verified
    assert not _result([CheckStatus.PASS] * 7 + [CheckStatus.SKIPPED]).verified
    assert not _result([CheckStatus.PASS] * 7).verified  # V8 missing


def test_verified_cannot_be_injected():
    with pytest.raises(ValidationError):
        VerifyResult.model_validate({"bug_id": "B-1", "k": 1, "branch": "b", "checks": [], "verified": True,
                                     "extra": 1})
    r = VerifyResult.model_validate({"bug_id": "B-1", "k": 1, "branch": "b", "checks": []})
    assert r.verified is False


def test_selection_validation():
    Selection(run="r", picks={"B-1": "cand-2", "B-2": "none"})
    with pytest.raises(ValidationError):
        Selection(run="r", picks={"B-1": "candidate-2"})
    with pytest.raises(ValidationError):
        Selection(run="r", picks={"bug1": "none"})


def test_bug_id_format_and_cluster_analyst():
    with pytest.raises(ValidationError):
        Bug(id="BUG-1", title="t", bug_class=BugClass.REGRESSION, severity=Severity.HIGH, clusters=[], hypotheses=[])
    c = Cluster(id="C-01", domain=Domain.LINT, source=Source.CLANG_TIDY, sig="x", signature="s", count=1, item_ids=[])
    assert c.analyst is AnalystDomain.BUILD


def test_testcase_full_name():
    assert TestCaseResult(suite="S", name="n", status="failed").full_name == "S.n"


def test_baseline_stages_fixture_parses(baseline_dir):
    stages = read_models(baseline_dir / "stages.json", StageResult)
    assert [s.status.value for s in stages] == ["pass", "fail", "fail", "pass"]


def test_run_paths_layout(tmp_path):
    rp = WorkspacePaths(tmp_path).run("R")
    assert rp.verify_result("B-1", 2) == tmp_path / "runs/R/verify/B-1/cand-2/result.json"
    assert rp.draft_cand("B-1", 2) == tmp_path / "runs/R/drafts/B-1/cand-2"
    assert rp.rel(rp.report) == "REPORT.md"
    assert candidate_branch("R", "B-1", 2) == "heal/R/B-1/cand-2"
