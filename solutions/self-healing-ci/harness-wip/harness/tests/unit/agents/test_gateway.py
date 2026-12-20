"""Task building and successful accepts."""

from __future__ import annotations

import json

import pytest

from heal.agents import gateway
from heal.agents.gateway import accept, build_tasks, load_tasks
from heal.contracts.models import (
    AgentName,
    Bug,
    Candidate,
    CheckId,
    CheckResult,
    CheckStatus,
    ReproKind,
    ReproSpec,
    StepName,
    StepStatus,
)
from heal.core.errors import StepOrderError
from heal.core.io import read_model, write_model

from .conftest import Env, analyst_outputs, make_diff, triage_output


def accept_analyze(env: Env) -> None:
    build_tasks(StepName.ANALYZE, env.run, env.cfg)
    for tid, data in analyst_outputs().items():
        env.write_out(env.run.output(tid), data)
    assert all(r.ok for r in accept(StepName.ANALYZE, env.run, env.cfg, env.git))


def accept_triage(env: Env) -> None:
    accept_analyze(env)
    env.write_out(env.run.output("triage"), triage_output())
    assert all(r.ok for r in accept(StepName.TRIAGE_LEAD, env.run, env.cfg, env.git))


OTHER_REPROS = {  # valid non-gtest repros: B-1 is a build failure, B-3 a lint (runtime-signature) bug
    "B-1": {"bug_id": "B-1", "kind": "compile"},
    "B-3": {"bug_id": "B-3", "kind": "runtime", "signatures": ["sig02"]},
}


def pass_v3(env: Env, *bugs: str) -> None:
    for b in bugs:
        write_model(env.run.repro_check(b), CheckResult(check=CheckId.V3, status=CheckStatus.PASS))


def accept_repro(env: Env, bug: str = "B-2") -> None:
    build_tasks(StepName.REPRO, env.run, env.cfg)
    for b in ("B-1", "B-2", "B-3"):
        if b == bug:
            env.git.set_diff(env.run.draft_repro(b), make_diff("url-monitor-service/tests/test_repro.cpp"))
            env.write_out(env.run.output(f"repro-{b}"), {"bug_id": b, "kind": "gtest", "tests": ["Repro.Timeout"]})
        else:
            env.git.set_diff(env.run.draft_repro(b), "")
            env.write_out(env.run.output(f"repro-{b}"), OTHER_REPROS[b])
    results = accept(StepName.REPRO, env.run, env.cfg, env.git)
    assert all(r.ok for r in results), [r.problems for r in results]


# -- build_tasks ---------------------------------------------------------------------


def test_analyze_tasks_one_per_domain_with_clusters(env: Env):
    tasks = build_tasks(StepName.ANALYZE, env.run, env.cfg)
    assert [t.task_id for t in tasks] == ["analyze-build", "analyze-runtime", "analyze-test"]
    by_id = {t.task_id: t for t in tasks}
    assert by_id["analyze-build"].item_ids == ["C-01", "C-02"]  # build + lint
    assert by_id["analyze-build"].agent is AgentName.BUILD_ANALYST
    assert by_id["analyze-test"].item_ids == ["C-03", "C-04"]
    t = by_id["analyze-runtime"]
    assert t.inputs["clusters"] == f"runs/{env.run.run_id}/triage/clusters.json"
    assert t.inputs["evidence_pack"] == f"runs/{env.run.run_id}/triage/evidence-pack/runtime"
    assert t.inputs["spec"] == "url-monitor-service/docs/spec.md"
    assert t.output_path == f"runs/{env.run.run_id}/agent/out/analyze-runtime.json"
    assert t.rejected_path is None
    assert env.run.task("analyze-test").is_file()
    assert env.store.status(StepName.ANALYZE) is StepStatus.WAITING_AGENT


def test_build_tasks_is_deterministic_and_removes_stale(env: Env):
    build_tasks(StepName.ANALYZE, env.run, env.cfg)
    first = env.run.task("analyze-build").read_bytes()
    stale = env.run.task("analyze-build").with_name("analyze-old.json")
    stale.write_text(env.run.task("analyze-build").read_text().replace("analyze-build", "analyze-old"))
    build_tasks(StepName.ANALYZE, env.run, env.cfg)
    assert env.run.task("analyze-build").read_bytes() == first
    assert not stale.exists()


def test_rejected_file_is_passed_to_the_next_task(env: Env):
    env.run.rejected("analyze-test").parent.mkdir(parents=True, exist_ok=True)
    env.run.rejected("analyze-test").write_text("x")
    tasks = {t.task_id: t for t in build_tasks(StepName.ANALYZE, env.run, env.cfg)}
    assert tasks["analyze-test"].rejected_path == f"runs/{env.run.run_id}/agent/out/analyze-test.rejected.md"
    assert tasks["analyze-build"].rejected_path is None


def test_analyze_requires_clusters(env: Env):
    env.run.clusters.unlink()
    with pytest.raises(StepOrderError):
        build_tasks(StepName.ANALYZE, env.run, env.cfg)


def test_accept_without_tasks_is_an_error(env: Env):
    with pytest.raises(StepOrderError):
        accept(StepName.ANALYZE, env.run, env.cfg, env.git)


# -- accept: analyze -> triage lead ------------------------------------------------------


def test_accept_analyze_builds_triage_lead_task(env: Env):
    accept_analyze(env)
    assert env.store.status(StepName.ANALYZE) is StepStatus.DONE
    assert env.store.status(StepName.TRIAGE_LEAD) is StepStatus.WAITING_AGENT
    (lead,) = load_tasks(StepName.TRIAGE_LEAD, env.run)
    assert lead.item_ids == ["C-01", "C-02", "C-03", "C-04", "C-05"]
    assert lead.output_path == f"runs/{env.run.run_id}/agent/out/triage.json"
    assert set(lead.inputs) >= {"analyze-build", "analyze-test", "analyze-runtime", "clusters", "flake", "spec"}


def test_accept_triage_writes_bugs(env: Env):
    accept_triage(env)
    bug = read_model(env.run.bug_json("B-2"), Bug)
    assert bug.clusters == ["C-03", "C-05"] and bug.masked_by == "B-1"
    report = env.run.bug_report("B-2").read_text()
    assert "# B-2: timeout crashes check" in report and "| C-05 | runtime | log | 12 |" in report
    assert "masked by: B-1" in report
    assert env.store.status(StepName.TRIAGE_LEAD) is StepStatus.DONE


def test_reaccept_triage_removes_stale_bug_dirs(env: Env):
    accept_triage(env)
    (env.run.bug_dir("B-9")).mkdir()
    (env.run.bug_json("B-9")).write_text("{}")
    build_tasks(StepName.TRIAGE_LEAD, env.run, env.cfg)
    env.write_out(env.run.output("triage"), triage_output())
    accept(StepName.TRIAGE_LEAD, env.run, env.cfg, env.git)
    assert not env.run.bug_dir("B-9").exists()
    assert env.run.bug_json("B-1").is_file()


def test_success_removes_old_rejection_and_reports_written(env: Env):
    build_tasks(StepName.ANALYZE, env.run, env.cfg)
    outs = analyst_outputs()
    for tid, data in outs.items():
        env.write_out(env.run.output(tid), data)
    env.run.rejected("analyze-test").write_text("old")
    results = accept(StepName.ANALYZE, env.run, env.cfg, env.git)
    assert all(r.ok and r.problems == [] and r.notes == [] for r in results)
    assert not env.run.rejected("analyze-test").exists()


def test_claims_are_stripped_and_noted(env: Env):
    build_tasks(StepName.ANALYZE, env.run, env.cfg)
    outs = analyst_outputs()
    outs["analyze-test"]["findings"][0]["verified"] = True
    outs["analyze-test"]["fixed"] = True
    for tid, data in outs.items():
        env.write_out(env.run.output(tid), data)
    results = {r.task_id: r for r in accept(StepName.ANALYZE, env.run, env.cfg, env.git)}
    r = results["analyze-test"]
    assert r.ok and r.problems == []
    assert "ignored agent claim 'findings[0].verified' (only verify/ decides)" in r.notes
    assert "ignored agent claim 'fixed' (only verify/ decides)" in r.notes


# -- accept: repro -------------------------------------------------------------------


def test_repro_tasks_reference_drafts(env: Env):
    accept_triage(env)
    tasks = build_tasks(StepName.REPRO, env.run, env.cfg)
    assert [t.task_id for t in tasks] == ["repro-B-1", "repro-B-2", "repro-B-3"]
    t = tasks[1]
    assert t.draft_worktrees == [f"runs/{env.run.run_id}/drafts/B-2/repro"]
    assert t.allowed_paths == ["tests/**", "CMakeLists.txt"]
    assert t.item_ids == ["B-2"]
    assert not env.run.draft_repro("B-2").exists()  # never created here


def test_accept_repro_writes_patch_and_spec(env: Env):
    accept_triage(env)
    accept_repro(env)
    spec = read_model(env.run.repro_spec("B-2"), ReproSpec)
    assert spec.kind is ReproKind.GTEST and spec.tests == ["Repro.Timeout"]
    assert spec.patch_file == "bugs/B-2/repro.patch"
    assert "test_repro.cpp" in env.run.repro_patch("B-2").read_text()
    compile_spec = read_model(env.run.repro_spec("B-1"), ReproSpec)
    assert compile_spec.patch_file is None and not env.run.repro_patch("B-1").exists()
    assert env.store.status(StepName.REPRO) is StepStatus.DONE


def test_runtime_repro_signatures_must_be_bug_sigs(env: Env):
    accept_triage(env)
    build_tasks(StepName.REPRO, env.run, env.cfg)
    for b in ("B-1", "B-3"):
        env.git.set_diff(env.run.draft_repro(b), "")
        env.write_out(env.run.output(f"repro-{b}"), OTHER_REPROS[b])
    env.git.set_diff(env.run.draft_repro("B-2"), "")
    env.write_out(env.run.output("repro-B-2"), {"bug_id": "B-2", "kind": "runtime", "signatures": ["sig05"]})
    assert all(r.ok for r in accept(StepName.REPRO, env.run, env.cfg, env.git))
    env.store.rejected(StepName.REPRO, "V3 failed for B-2")  # as `heal accept repro` does after V3
    env.write_out(env.run.output("repro-B-2"), {"bug_id": "B-2", "kind": "runtime", "signatures": ["sig01"]})
    res = {r.task_id: r for r in accept(StepName.REPRO, env.run, env.cfg, env.git)}
    assert not res["repro-B-2"].ok
    assert "signature 'sig01' is not the sig of one of B-2's clusters" in env.run.rejected("repro-B-2").read_text()


# -- accept: fix ------------------------------------------------------------------------


def fix_out(bug: str, k: int, strategy: str) -> dict:
    return {"bug_id": bug, "k": k, "strategy": strategy, "rationale": "r", "risk": "low", "spec_ref": "§3"}


def prepare_fix(env: Env) -> None:
    accept_triage(env)
    accept_repro(env)
    pass_v3(env, "B-1", "B-2")
    write_model(env.run.repro_check("B-3"), CheckResult(check=CheckId.V3, status=CheckStatus.FAIL))
    tasks = build_tasks(StepName.FIX, env.run, env.cfg)
    assert [t.task_id for t in tasks] == ["fix-B-1", "fix-B-2"]  # B-3: V3 failed
    t = tasks[1]
    assert t.draft_worktrees == [f"runs/{env.run.run_id}/drafts/B-2/cand-{k}" for k in (1, 2, 3)]
    assert t.output_path == f"runs/{env.run.run_id}/agent/out/fix-B-2"
    env.write_out(env.run.fix_output("B-1", 1).parent / "no-fix.json", {"bug_id": "B-1", "no_fix_reason": "n/a"})


def test_accept_fix_writes_candidates_and_collapses_identical(env: Env):
    prepare_fix(env)
    src = "url-monitor-service/src/app.cpp"
    env.git.set_diff(env.run.draft_cand("B-2", 1), make_diff(src, body="+int  x = 1;"))
    env.git.set_diff(env.run.draft_cand("B-2", 2), make_diff(src, body="+int x=1;"))  # same, whitespace only
    env.git.set_diff(env.run.draft_cand("B-2", 3), "")  # unused draft
    env.write_out(env.run.fix_output("B-2", 1), fix_out("B-2", 1, "align code with spec"))
    env.write_out(env.run.fix_output("B-2", 2), fix_out("B-2", 2, "structural fix") | {"verified": True})
    results = {r.task_id: r for r in accept(StepName.FIX, env.run, env.cfg, env.git)}
    r = results["fix-B-2"]
    assert r.ok, r.problems
    assert "B-2/cand-2 collapsed into cand-1 (identical diff ignoring whitespace)" in r.notes
    assert any("ignored agent claim 'verified'" in n for n in r.notes)
    cand = read_model(env.run.candidate_json("B-2", 1), Candidate)
    assert cand.patch_file == "bugs/B-2/cand-1.patch" and cand.diffstat.files == [src]
    assert cand.diffstat.insertions == 1
    assert not env.run.candidate_json("B-2", 2).exists()
    assert results["fix-B-1"].ok  # no-fix.json
    assert env.store.status(StepName.FIX) is StepStatus.DONE


def test_fix_without_candidate_or_no_fix_reason_is_rejected(env: Env):
    prepare_fix(env)
    for k in (1, 2, 3):
        env.git.set_diff(env.run.draft_cand("B-2", k), "")
    res = {r.task_id: r for r in accept(StepName.FIX, env.run, env.cfg, env.git)}
    assert not res["fix-B-2"].ok
    assert "no candidate" in env.run.rejected("fix-B-2").read_text()


def test_fix_output_without_changes_and_changes_without_output(env: Env):
    prepare_fix(env)
    env.git.set_diff(env.run.draft_cand("B-2", 1), "")
    env.write_out(env.run.fix_output("B-2", 1), fix_out("B-2", 1, "a"))
    env.git.set_diff(env.run.draft_cand("B-2", 2), make_diff("url-monitor-service/src/app.cpp"))
    accept(StepName.FIX, env.run, env.cfg, env.git)
    text = env.run.rejected("fix-B-2").read_text()
    assert "cand-1.json exists but draft" in text and "has no changes" in text
    assert "B-2/cand-2: draft has changes but" in text


# -- accept: review ----------------------------------------------------------------------


def test_review_task_and_accept(env: Env):
    accept_triage(env)
    (task,) = build_tasks(StepName.REVIEW, env.run, env.cfg)
    assert task.item_ids == ["B-1", "B-2", "B-3"]
    for b in task.item_ids:
        p = env.run.review_output(b)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"{b}: cand-1 is the minimal change.\n")
    (r,) = accept(StepName.REVIEW, env.run, env.cfg, env.git)
    assert r.ok
    build_tasks(StepName.REVIEW, env.run, env.cfg)
    env.run.review_output("B-1").write_text("B-1: cand-1 is the minimal change.\n")
    env.run.review_output("B-2").write_text("\n".join(f"line {i}" for i in range(9)))
    env.run.review_output("B-3").write_text("  \n")
    (r,) = accept(StepName.REVIEW, env.run, env.cfg, env.git)
    text = env.run.rejected("review").read_text()
    assert not r.ok and "B-2.md has 9 lines (max 6)" in text and "B-3.md is empty" in text


# -- G1 -------------------------------------------------------------------------------------


def test_g1_violation_rejects_every_task(env: Env):
    build_tasks(StepName.ANALYZE, env.run, env.cfg)
    for tid, data in analyst_outputs().items():
        env.write_out(env.run.output(tid), data)
    (env.cfg.paths.service / "src" / "app.cpp").write_text("// edited by hand\n")
    results = accept(StepName.ANALYZE, env.run, env.cfg, env.git)
    assert not any(r.ok for r in results)
    assert "G1: the workspace service tree changed since heal start (modified src/app.cpp)" in \
        env.run.rejected("analyze-build").read_text()
    assert env.store.status(StepName.ANALYZE) is StepStatus.REJECTED


def test_g1_check_is_replaceable(env: Env, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(gateway, "G1_CHECK", lambda cfg, run: ["G1: fake"])
    build_tasks(StepName.ANALYZE, env.run, env.cfg)
    results = accept(StepName.ANALYZE, env.run, env.cfg, env.git)
    assert all("G1: fake" in r.problems for r in results)


def test_g1_build_dirs_are_ignored(env: Env):
    build_tasks(StepName.ANALYZE, env.run, env.cfg)
    for tid, data in analyst_outputs().items():
        env.write_out(env.run.output(tid), data)
    (env.cfg.paths.service / "build").mkdir()
    (env.cfg.paths.service / "build" / "x.o").write_text("obj")
    assert all(r.ok for r in accept(StepName.ANALYZE, env.run, env.cfg, env.git))


def test_accept_invalidates_later_steps(env: Env):
    accept_triage(env)
    accept_analyze(env)
    # TRIAGE_LEAD re-issued; nothing later had progressed
    assert env.store.status(StepName.TRIAGE_LEAD) is StepStatus.WAITING_AGENT
    assert json.loads(env.run.task("triage-lead").read_text())["step"] == "triage_lead"
