"""Fixtures for the agent layer: a run with clusters, flake report, fake Git."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from heal.agents.g1 import record_service_fingerprint
from heal.contracts.models import (
    Cluster,
    Domain,
    FlakeReport,
    FlakeResult,
    Severity,
    Source,
    Stage,
    StepName,
    TriageSnapshot,
)
from heal.contracts.paths import RunPaths
from heal.core.config import HealConfig
from heal.core.io import write_model
from heal.core.state import StateStore
from tests.fixtures.temp_repo import TempRepo

RUN_ID = "20261216-120000"

CLUSTERS = [
    Cluster(id="C-01", domain=Domain.BUILD, source=Source.COMPILER, sig="sig01",
            signature="no member named 'check_url'", count=4, item_ids=["E-00001"],
            excerpts=["tests/test_probe.cpp:12: error: no member named 'check_url'"],
            locations=["tests/test_probe.cpp:12"], masks=[Stage.TEST], severity_hint=Severity.BLOCKER),
    Cluster(id="C-02", domain=Domain.LINT, source=Source.CLANG_TIDY, sig="sig02",
            signature="catch by reference", count=1, item_ids=["E-00002"], locations=["src/app.cpp:3"]),
    Cluster(id="C-03", domain=Domain.TEST, source=Source.TEST_RESULT, sig="sig03",
            signature="Checker.Timeout failed", count=1, item_ids=["E-00003"],
            locations=["junit:Checker.Timeout"]),
    Cluster(id="C-04", domain=Domain.TEST, source=Source.TEST_RESULT, sig="sig04",
            signature="Flaky.Once failed", count=1, item_ids=["E-00004"], locations=["junit:Flaky.Once"]),
    Cluster(id="C-05", domain=Domain.RUNTIME, source=Source.LOG, sig="sig05",
            signature="check_crashed std::invalid_argument", count=12, item_ids=["E-00005"],
            excerpts=["ERROR app.services.scheduler check_crashed"], locations=["service.log:812"]),
]

FLAKE = FlakeReport(runs_per_test=5, results=[
    FlakeResult(test="Checker.Timeout", runs=5, passes=0, fails=5),
    FlakeResult(test="Flaky.Once", runs=5, passes=3, fails=2),
])


@dataclass
class FakeGit:
    """Implements the part of the Git Protocol the gateway uses (diff only)."""

    repo_root: Path
    diffs: dict[Path, str] = field(default_factory=dict)

    def set_diff(self, worktree: Path, diff: str) -> None:
        worktree.mkdir(parents=True, exist_ok=True)
        self.diffs[worktree.resolve()] = diff

    def diff(self, worktree: Path, base: str = "HEAD", paths: Sequence[str] | None = None) -> str:
        assert base == "HEAD"
        return self.diffs.get(worktree.resolve(), "")

    def __getattr__(self, name: str):  # any other git op is a test failure
        raise AssertionError(f"gateway must not call git.{name}")


def make_diff(*files: str, body: str = "+int x = 1;") -> str:
    out = []
    for f in files:
        out += [f"diff --git a/{f} b/{f}", "index 111..222 100644", f"--- a/{f}", f"+++ b/{f}", "@@ -1,1 +1,2 @@",
                " context", body]
    return "\n".join(out) + "\n"


@dataclass
class Env:
    repo: TempRepo
    cfg: HealConfig
    run: RunPaths
    git: FakeGit

    @property
    def store(self) -> StateStore:
        return StateStore(self.run)

    def write_out(self, path: Path, data: object) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return path


@pytest.fixture
def env(temp_repo: TempRepo, frozen_clock) -> Env:
    cfg = temp_repo.config()
    run = cfg.paths.run(RUN_ID)
    store = StateStore.create(run, base_ref="main")
    store.state.sandbox_main_commit = temp_repo.head()  # as pipeline.start records it (G1)
    store.save()
    for s in (StepName.START, StepName.TRIAGE):
        store.done(s)
    write_model(run.clusters, TriageSnapshot(run_id=RUN_ID, clusters=CLUSTERS, evidence_count=5))
    write_model(run.flake, FLAKE)
    for d in ("build", "test", "runtime"):
        (run.evidence_pack / d).mkdir(parents=True, exist_ok=True)
    record_service_fingerprint(cfg, run)
    return Env(temp_repo, cfg, run, FakeGit(temp_repo.root))


# -- valid outputs ---------------------------------------------------------------


def hyp(cid: str) -> dict:
    return {"statement": f"root cause of {cid}", "evidence_refs": [cid], "suspect_locations": ["src/app.cpp:3"]}


def analyst_outputs() -> dict[str, dict]:
    return {
        "analyze-build": {"domain": "build", "findings": [
            {"cluster_id": "C-01", "kind": "bug", "bug_key": "rename", "bug_class": "test_defect",
             "severity": "blocker", "masks_other_stages": True, "spec_ref": "§1 Monitors", "hypotheses": [hyp("C-01")]},
            {"cluster_id": "C-02", "kind": "bug", "bug_key": "lint", "bug_class": "regression",
             "severity": "medium", "spec_ref": "§7", "hypotheses": [hyp("C-02")]},
        ]},
        "analyze-test": {"domain": "test", "findings": [
            {"cluster_id": "C-03", "kind": "bug", "bug_key": "timeout", "bug_class": "regression",
             "severity": "high", "spec_ref": "§3 Status state machine", "hypotheses": [hyp("C-03")]},
            {"cluster_id": "C-04", "kind": "flaky"},
        ]},
        "analyze-runtime": {"domain": "runtime", "findings": [
            {"cluster_id": "C-05", "kind": "bug", "bug_key": "timeout", "bug_class": "regression",
             "severity": "high", "spec_ref": "§7 Logging", "hypotheses": [hyp("C-05")]},
        ]},
    }


def triage_output() -> dict:
    return {
        "dispositions": [
            {"cluster_id": "C-01", "kind": "bug", "bug_id": "B-1"},
            {"cluster_id": "C-02", "kind": "bug", "bug_id": "B-3"},
            {"cluster_id": "C-03", "kind": "bug", "bug_id": "B-2"},
            {"cluster_id": "C-04", "kind": "flaky"},
            {"cluster_id": "C-05", "kind": "bug", "bug_id": "B-2"},
        ],
        "bugs": [
            {"id": "B-1", "title": "tests call check_url", "bug_class": "test_defect", "severity": "blocker",
             "spec_ref": "§1", "clusters": ["C-01"], "hypotheses": [hyp("C-01")]},
            {"id": "B-2", "title": "timeout crashes check", "bug_class": "regression", "severity": "high",
             "spec_ref": "§3 Status state machine", "clusters": ["C-03", "C-05"], "hypotheses": [hyp("C-03")],
             "masked_by": "B-1"},
            {"id": "B-3", "title": "lint", "bug_class": "environment_in_repo", "severity": "medium",
             "clusters": ["C-02"], "hypotheses": []},
        ],
    }
