"""Rejection matrix: every invalid output is rejected with a specific message in
*.rejected.md, and the step goes to REJECTED."""

from __future__ import annotations

import copy
from collections.abc import Callable

import pytest

from heal.agents.gateway import accept, build_tasks
from heal.contracts.models import FlakeReport, StepName, StepStatus
from heal.core.io import write_model

from .conftest import Env, analyst_outputs, make_diff, triage_output
from .test_gateway import OTHER_REPROS, accept_analyze, accept_triage, fix_out, prepare_fix


def _reject_analyze(env: Env, mutate: Callable[[dict[str, dict]], None], task_id: str) -> str:
    build_tasks(StepName.ANALYZE, env.run, env.cfg)
    outs = copy.deepcopy(analyst_outputs())
    mutate(outs)
    for tid, data in outs.items():
        env.write_out(env.run.output(tid), data)
    results = {r.task_id: r for r in accept(StepName.ANALYZE, env.run, env.cfg, env.git)}
    assert not results[task_id].ok
    assert env.store.status(StepName.ANALYZE) is StepStatus.REJECTED
    assert results[task_id].written == [f"agent/out/{task_id}.rejected.md"]
    return env.run.rejected(task_id).read_text()


def _reject_triage(env: Env, mutate: Callable[[dict], None]) -> str:
    accept_analyze(env)
    data = copy.deepcopy(triage_output())
    mutate(data)
    env.write_out(env.run.output("triage"), data)
    (r,) = accept(StepName.TRIAGE_LEAD, env.run, env.cfg, env.git)
    assert not r.ok
    assert env.store.status(StepName.TRIAGE_LEAD) is StepStatus.REJECTED
    assert not env.run.bugs.exists()  # nothing derived from a rejected output
    return env.run.rejected("triage-lead").read_text()


def _findings(outs: dict[str, dict], tid: str) -> list[dict]:
    return outs[tid]["findings"]


ANALYZE_CASES = [
    ("missing cluster", "analyze-build",
     lambda o: _findings(o, "analyze-build").pop(1), "coverage: missing cluster C-02"),
    ("duplicate", "analyze-build",
     lambda o: _findings(o, "analyze-build").append(dict(_findings(o, "analyze-build")[0])),
     "coverage: duplicate cluster C-01 (appears 2 times)"),
    ("unknown id", "analyze-runtime",
     lambda o: _findings(o, "analyze-runtime").append({"cluster_id": "C-99", "kind": "undetermined", "reason": "?"}),
     "coverage: unknown cluster C-99"),
    ("out-of-domain id", "analyze-runtime",
     lambda o: _findings(o, "analyze-runtime").append({"cluster_id": "C-01", "kind": "undetermined", "reason": "?"}),
     "coverage: out-of-domain cluster C-01 (not part of this task)"),
    ("unresolved spec ref", "analyze-test",
     lambda o: _findings(o, "analyze-test")[0].update(spec_ref="§9 Nowhere"),
     "spec_ref: finding C-03: '§9 Nowhere' does not resolve to a spec section (known: §1, §3, §7)"),
    ("malformed spec ref", "analyze-test",
     lambda o: _findings(o, "analyze-test")[0].update(spec_ref="section three"),
     "spec_ref: finding C-03: 'section three' is not in canonical form"),
    ("flaky contradicts flake.json", "analyze-test",
     lambda o: _findings(o, "analyze-test")[0].update(kind="flaky"),
     "flaky: finding C-03: 'flaky' contradicts flake.json (no test of this cluster is flaky)"),
    ("flaky test not called flaky", "analyze-test",
     lambda o: _findings(o, "analyze-test")[1].update(kind="undetermined", reason="?"),
     "flaky: finding C-04: flake.json reports Flaky.Once as flaky, but kind is 'undetermined'"),
    ("bug without bug_key", "analyze-runtime",
     lambda o: _findings(o, "analyze-runtime")[0].pop("bug_key"),
     "disposition: finding C-05: kind 'bug' requires 'bug_key'"),
    ("environment without remediation", "analyze-build",
     lambda o: _findings(o, "analyze-build")[1].update(kind="environment"),
     "disposition: finding C-02: kind 'environment' requires 'remediation'"),
    ("regression without spec ref", "analyze-runtime",
     lambda o: _findings(o, "analyze-runtime")[0].pop("spec_ref"),
     "disposition: finding C-05: bug_class 'regression' requires 'spec_ref'"),
    ("wrong domain", "analyze-runtime",
     lambda o: o["analyze-runtime"].update(domain="test"), "schema: domain is 'test', task is for 'runtime'"),
    ("schema error", "analyze-build",
     lambda o: _findings(o, "analyze-build")[0].update(kind="maybe"), "schema: analyze-build: findings.0.kind:"),
    ("unknown field", "analyze-build",
     lambda o: _findings(o, "analyze-build")[0].update(confidence=0.9), "schema: analyze-build: findings.0.confidence:"),
]


@pytest.mark.parametrize("case,task_id,mutate,message", ANALYZE_CASES, ids=[c[0] for c in ANALYZE_CASES])
def test_analyze_rejections(env: Env, case, task_id, mutate, message):
    assert message in _reject_analyze(env, mutate, task_id)


def test_missing_output_is_rejected(env: Env):
    build_tasks(StepName.ANALYZE, env.run, env.cfg)
    results = accept(StepName.ANALYZE, env.run, env.cfg, env.git)
    assert not any(r.ok for r in results)
    assert f"output missing: runs/{env.run.run_id}/agent/out/analyze-test.json" in \
        env.run.rejected("analyze-test").read_text()


def test_invalid_json_is_rejected(env: Env):
    build_tasks(StepName.ANALYZE, env.run, env.cfg)
    env.run.output("analyze-test").parent.mkdir(parents=True, exist_ok=True)
    env.run.output("analyze-test").write_text("{not json")
    accept(StepName.ANALYZE, env.run, env.cfg, env.git)
    assert "is not valid JSON" in env.run.rejected("analyze-test").read_text()


def test_flaky_rejected_when_flake_check_skipped(env: Env):
    write_model(env.run.flake, FlakeReport(runs_per_test=0, skipped_reason="test stage masked"))
    text = _reject_analyze(env, lambda o: None, "analyze-test")
    assert "flaky: finding C-04: 'flaky' rejected because flake check was skipped (test stage masked)" in text


def test_rejection_lists_every_problem(env: Env):
    def mutate(o: dict[str, dict]) -> None:
        _findings(o, "analyze-build").pop(1)
        _findings(o, "analyze-build")[0].update(spec_ref="§42")
    text = _reject_analyze(env, mutate, "analyze-build")
    assert "coverage: missing cluster C-02" in text and "'§42' does not resolve" in text
    assert text.startswith("# Rejected: analyze-build\n")


TRIAGE_CASES = [
    ("missing cluster", lambda d: d["dispositions"].pop(3), "coverage: missing cluster C-04"),
    ("duplicate", lambda d: d["dispositions"].append({"cluster_id": "C-04", "kind": "flaky"}),
     "coverage: duplicate cluster C-04 (appears 2 times)"),
    ("unknown id", lambda d: d["dispositions"].append({"cluster_id": "C-77", "kind": "expected", "spec_ref": "§1"}),
     "coverage: unknown cluster C-77"),
    ("bad spec ref", lambda d: d["bugs"][1].update(spec_ref="§5"),
     "spec_ref: bug B-2: '§5' does not resolve to a spec section"),
    ("flaky contradiction", lambda d: d["dispositions"][2].update(kind="flaky", bug_id=None),
     "flaky: disposition C-03: 'flaky' contradicts flake.json"),
    ("expected without spec ref", lambda d: d["dispositions"][3].update(kind="expected"),
     "disposition: disposition C-04: kind 'expected' requires 'spec_ref'"),
    ("regression without spec ref", lambda d: d["bugs"][1].pop("spec_ref"),
     "bugs: B-2 has class 'regression' and requires spec_ref"),
    ("bug id not in bugs", lambda d: d["dispositions"][0].update(bug_id="B-7"),
     "bugs: cluster C-01 maps to B-7, which is not in bugs[]"),
    ("bug lists unmapped cluster", lambda d: d["bugs"][0]["clusters"].append("C-02"),
     "bugs: B-1 lists cluster C-02, but its disposition does not map it to B-1"),
    ("mapped cluster not listed", lambda d: d["bugs"][1]["clusters"].remove("C-05"),
     "bugs: cluster C-05 maps to B-2, but B-2.clusters does not list it"),
    ("bad masked_by", lambda d: d["bugs"][0].update(masked_by="B-1"), "bugs: B-1.masked_by 'B-1' must be another bug id"),
    ("duplicate bug id", lambda d: d["bugs"][2].update(id="B-2"), "bugs: duplicate bug id B-2"),
    ("bad bug id", lambda d: d["bugs"][2].update(id="bug3"), "schema: triage.json: bugs.2.id:"),
]


@pytest.mark.parametrize("case,mutate,message", TRIAGE_CASES, ids=[c[0] for c in TRIAGE_CASES])
def test_triage_rejections(env: Env, case, mutate, message):
    assert message in _reject_triage(env, mutate)


# -- repro ------------------------------------------------------------------------------


def _reject_repro(env: Env, bug: str, diff: str, out: dict) -> str:
    accept_triage(env)
    build_tasks(StepName.REPRO, env.run, env.cfg)
    for b in ("B-1", "B-3"):
        env.git.set_diff(env.run.draft_repro(b), "")
        env.write_out(env.run.output(f"repro-{b}"), OTHER_REPROS[b])
    env.git.set_diff(env.run.draft_repro(bug), diff)
    env.write_out(env.run.output(f"repro-{bug}"), out)
    res = {r.task_id: r for r in accept(StepName.REPRO, env.run, env.cfg, env.git)}
    assert not res[f"repro-{bug}"].ok
    assert not env.run.repro_spec(bug).exists()
    assert env.store.status(StepName.REPRO) is StepStatus.REJECTED
    return env.run.rejected(f"repro-{bug}").read_text()


REPRO_CASES = [
    ("path violation src", "B-2", make_diff("url-monitor-service/src/app.cpp"),
     {"bug_id": "B-2", "kind": "gtest", "tests": ["A.B"]},
     "paths: B-2: url-monitor-service/src/app.cpp is not in the allowed paths (tests/**, CMakeLists.txt)"),
    ("read-only path", "B-2", make_diff("url-monitor-service/docs/spec.md", "url-monitor-service/tests/t.cpp"),
     {"bug_id": "B-2", "kind": "gtest", "tests": ["A.B"]},
     "paths: B-2: url-monitor-service/docs/spec.md is read-only"),
    ("outside service", "B-2", make_diff("README.md"), {"bug_id": "B-2", "kind": "gtest", "tests": ["A.B"]},
     "paths: B-2: README.md is outside url-monitor-service/"),
    ("gtest without diff", "B-2", "", {"bug_id": "B-2", "kind": "gtest", "tests": ["A.B"]},
     "kind 'gtest' needs a test change in the draft"),
    ("gtest without tests", "B-2", make_diff("url-monitor-service/tests/t.cpp"), {"bug_id": "B-2", "kind": "gtest"},
     "kind 'gtest' must name the failing test(s)"),
    ("bad test name", "B-2", make_diff("url-monitor-service/tests/t.cpp"),
     {"bug_id": "B-2", "kind": "gtest", "tests": ["just a name"]}, "'just a name' is not a GoogleTest full name"),
    ("existing_test on regression", "B-2", "", {"bug_id": "B-2", "kind": "existing_test", "tests": ["A.B"]},
     "kind 'existing_test' is only for test_defect bugs (bug is regression)"),
    ("wrong bug id", "B-2", "", {"bug_id": "B-1", "kind": "compile"}, "repro: bug_id is 'B-1', task is for B-2"),
    ("compile repro without a build cluster", "B-3", "", {"bug_id": "B-3", "kind": "compile"},
     "repro: B-3 (compile): kind 'compile' needs a build-failure cluster (domain build or source compiler), "
     "but none of B-3's clusters (C-02) is one"),
]


@pytest.mark.parametrize("case,bug,diff,out,message", REPRO_CASES, ids=[c[0] for c in REPRO_CASES])
def test_repro_rejections(env: Env, case, bug, diff, out, message):
    assert message in _reject_repro(env, bug, diff, out)


def test_repro_draft_missing(env: Env):
    accept_triage(env)
    build_tasks(StepName.REPRO, env.run, env.cfg)
    env.write_out(env.run.output("repro-B-1"), {"bug_id": "B-1", "kind": "compile"})
    accept(StepName.REPRO, env.run, env.cfg, env.git)
    assert f"draft worktree runs/{env.run.run_id}/drafts/B-1/repro missing" in env.run.rejected("repro-B-1").read_text()


# -- fix --------------------------------------------------------------------------------------


def _reject_fix(env: Env, setup: Callable[[Env], None]) -> str:
    prepare_fix(env)
    setup(env)
    res = {r.task_id: r for r in accept(StepName.FIX, env.run, env.cfg, env.git)}
    assert not res["fix-B-2"].ok
    assert not env.run.candidate_json("B-2", 1).exists()
    assert env.store.status(StepName.FIX) is StepStatus.REJECTED
    return env.run.rejected("fix-B-2").read_text()


def _cands(*specs: tuple[int, str, str]) -> Callable[[Env], None]:
    def setup(env: Env) -> None:
        for k in (1, 2, 3):
            env.git.set_diff(env.run.draft_cand("B-2", k), "")
        for k, file, strategy in specs:
            env.git.set_diff(env.run.draft_cand("B-2", k), make_diff(file, body=f"+change {k}"))
            env.write_out(env.run.fix_output("B-2", k), fix_out("B-2", k, strategy))
    return setup


SRC = "url-monitor-service/src/app.cpp"

FIX_CASES = [
    ("path violation", _cands((1, "url-monitor-service/scripts/ci.sh", "a")),
     "paths: B-2/cand-1: url-monitor-service/scripts/ci.sh is read-only"),
    ("repro touched by fix", _cands((1, "url-monitor-service/tests/test_repro.cpp", "a")),
     "repro: B-2/cand-1: changes url-monitor-service/tests/test_repro.cpp, which belongs to the accepted repro"),
    ("identical strategies", _cands((1, SRC, "Align code with spec"), (2, SRC, "align  code with SPEC")),
     "strategy: B-2: cand-2 repeats the strategy of cand-1"),
]


@pytest.mark.parametrize("case,setup,message", FIX_CASES, ids=[c[0] for c in FIX_CASES])
def test_fix_rejections(env: Env, case, setup, message):
    assert message in _reject_fix(env, setup)


def test_fix_bad_spec_ref_and_wrong_k(env: Env):
    def setup(env: Env) -> None:
        _cands((1, SRC, "a"))(env)
        env.write_out(env.run.fix_output("B-2", 1), fix_out("B-2", 2, "a") | {"spec_ref": "§8"})
    text = _reject_fix(env, setup)
    assert "fix: B-2/cand-1: output says B-2/cand-2" in text
    assert "spec_ref: B-2/cand-1: '§8' does not resolve" in text


def test_fix_output_beyond_max_candidates(env: Env):
    def setup(env: Env) -> None:
        _cands((1, SRC, "a"))(env)
        env.write_out(env.run.fix_output("B-2", 4), fix_out("B-2", 4, "d"))
    assert "fix: B-2: cand-4.json is beyond max_candidates=3" in _reject_fix(env, setup)
