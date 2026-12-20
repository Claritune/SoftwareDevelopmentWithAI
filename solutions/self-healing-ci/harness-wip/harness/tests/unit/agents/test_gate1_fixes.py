"""Gate-1 review fixes: proven repros only, harness-owned coverage and task files,
G1 (sandbox main, ignored files), quoted diff paths, accept staleness."""

from __future__ import annotations

import json
import os

import pytest

from heal.agents import g1
from heal.agents import validators as v
from heal.agents.gateway import accept, build_tasks, load_tasks
from heal.contracts.models import CheckId, CheckResult, CheckStatus, StepName, StepStatus
from heal.core.errors import StepOrderError
from heal.core.io import write_model

from .conftest import Env, analyst_outputs, make_diff, triage_output
from .test_gateway import accept_analyze, accept_repro, accept_triage, fix_out, pass_v3


def _write_analyst_outputs(env: Env) -> None:
    for tid, data in analyst_outputs().items():
        env.write_out(env.run.output(tid), data)


def _edit_task(env: Env, task_id: str, **changes: object) -> None:
    path = env.run.task(task_id)
    data = json.loads(path.read_text())
    data.update(changes)
    path.write_text(json.dumps(data))


def _age(path, seconds: int = 60) -> None:
    st = path.stat()
    os.utime(path, ns=(st.st_atime_ns - seconds * 10**9, st.st_mtime_ns - seconds * 10**9))


# -- 1: fix tasks need a proven repro (V3 PASS) ---------------------------------------


def test_fix_task_requires_v3_pass_and_names_skipped_bugs(env: Env):
    accept_triage(env)
    accept_repro(env)
    pass_v3(env, "B-1")  # B-2: no v3.json at all; B-3: V3 skipped
    write_model(env.run.repro_check("B-3"), CheckResult(check=CheckId.V3, status=CheckStatus.SKIPPED))
    tasks = build_tasks(StepName.FIX, env.run, env.cfg)
    assert [t.task_id for t in tasks] == ["fix-B-1"]
    note = env.store.state.steps[StepName.FIX].note
    assert "skipped B-2: repro not proven (no V3 result bugs/B-2/v3.json)" in note
    assert "B-3: repro not proven (V3 skipped)" in note


def test_fix_step_without_any_proven_repro_has_no_tasks(env: Env):
    accept_triage(env)
    accept_repro(env)
    assert build_tasks(StepName.FIX, env.run, env.cfg) == []
    assert env.store.status(StepName.FIX) is StepStatus.DONE
    assert "no tasks; skipped B-1: repro not proven" in env.store.state.steps[StepName.FIX].note


# -- 2b: coverage comes from the run, task files are harness-owned ------------------------


def test_analyze_coverage_ignores_a_shrunk_task_file(env: Env):
    build_tasks(StepName.ANALYZE, env.run, env.cfg)
    _edit_task(env, "analyze-build", item_ids=["C-01"])
    outs = analyst_outputs()
    outs["analyze-build"]["findings"].pop(1)  # C-02 dropped, matching the edited task
    for tid, data in outs.items():
        env.write_out(env.run.output(tid), data)
    res = {r.task_id: r for r in accept(StepName.ANALYZE, env.run, env.cfg, env.git)}
    assert not res["analyze-build"].ok
    assert "coverage: missing cluster C-02" in res["analyze-build"].problems
    text = env.run.rejected("analyze-build").read_text()
    assert f"task: runs/{env.run.run_id}/agent/tasks/analyze-build.json differs from the task the harness issues" in text
    assert res["analyze-test"].ok


def test_triage_coverage_ignores_a_shrunk_task_file(env: Env):
    accept_analyze(env)
    _edit_task(env, "triage-lead", item_ids=["C-01", "C-02", "C-03", "C-05"])
    data = triage_output()
    data["dispositions"] = [d for d in data["dispositions"] if d["cluster_id"] != "C-04"]
    env.write_out(env.run.output("triage"), data)
    (r,) = accept(StepName.TRIAGE_LEAD, env.run, env.cfg, env.git)
    assert not r.ok and "coverage: missing cluster C-04" in r.problems
    assert not env.run.bugs.exists()


def test_task_file_with_widened_allowed_paths_is_rejected(env: Env):
    accept_triage(env)
    build_tasks(StepName.REPRO, env.run, env.cfg)
    _edit_task(env, "repro-B-2", allowed_paths=["**"])
    for b in ("B-1", "B-2", "B-3"):
        env.git.set_diff(env.run.draft_repro(b), "")
    env.write_out(env.run.output("repro-B-1"), {"bug_id": "B-1", "kind": "compile"})
    env.write_out(env.run.output("repro-B-2"), {"bug_id": "B-2", "kind": "runtime", "signatures": ["sig05"]})
    env.write_out(env.run.output("repro-B-3"), {"bug_id": "B-3", "kind": "runtime", "signatures": ["sig02"]})
    res = {r.task_id: r for r in accept(StepName.REPRO, env.run, env.cfg, env.git)}
    assert not res["repro-B-2"].ok and res["repro-B-1"].ok
    assert "differs from the task the harness issues" in res["repro-B-2"].problems[0]


def test_task_file_not_issued_by_the_harness_is_rejected(env: Env):
    accept_triage(env)
    build_tasks(StepName.REPRO, env.run, env.cfg)
    forged = json.loads(env.run.task("repro-B-1").read_text()) | {"task_id": "repro-B-9", "item_ids": ["B-9"]}
    env.run.task("repro-B-9").write_text(json.dumps(forged))
    for b in ("B-1", "B-2", "B-3"):
        env.git.set_diff(env.run.draft_repro(b), "")
    env.write_out(env.run.output("repro-B-1"), {"bug_id": "B-1", "kind": "compile"})
    res = {r.task_id: r for r in accept(StepName.REPRO, env.run, env.cfg, env.git)}
    assert not res["repro-B-9"].ok
    assert "was not issued by the harness" in env.run.rejected("repro-B-9").read_text()
    assert env.store.status(StepName.REPRO) is StepStatus.REJECTED


def test_unreadable_task_file_is_rejected_not_a_crash(env: Env):
    build_tasks(StepName.ANALYZE, env.run, env.cfg)
    _write_analyst_outputs(env)
    env.run.task("analyze-test").write_text("{broken")
    res = {r.task_id: r for r in accept(StepName.ANALYZE, env.run, env.cfg, env.git)}
    assert not res["analyze-test"].ok and res["analyze-build"].ok


# -- 6: accept order and staleness ------------------------------------------------------


@pytest.mark.parametrize("status", [StepStatus.DONE, StepStatus.PENDING, StepStatus.INVALIDATED])
def test_accept_requires_waiting_or_rejected(env: Env, status: StepStatus):
    build_tasks(StepName.ANALYZE, env.run, env.cfg)
    _write_analyst_outputs(env)
    store = env.store
    store.state.steps[StepName.ANALYZE].status = status
    store.save()
    with pytest.raises(StepOrderError, match=f"cannot accept analyze: the step is {status.value}"):
        accept(StepName.ANALYZE, env.run, env.cfg, env.git)


def test_reaccept_after_rejection_is_allowed(env: Env):
    build_tasks(StepName.ANALYZE, env.run, env.cfg)
    assert not any(r.ok for r in accept(StepName.ANALYZE, env.run, env.cfg, env.git))  # outputs missing
    _write_analyst_outputs(env)
    assert all(r.ok for r in accept(StepName.ANALYZE, env.run, env.cfg, env.git))


def test_output_older_than_its_task_is_stale(env: Env):
    build_tasks(StepName.ANALYZE, env.run, env.cfg)
    _write_analyst_outputs(env)
    _age(env.run.output("analyze-test"))
    res = {r.task_id: r for r in accept(StepName.ANALYZE, env.run, env.cfg, env.git)}
    assert not res["analyze-test"].ok and res["analyze-build"].ok
    assert (f"output stale: runs/{env.run.run_id}/agent/out/analyze-test.json is older than its task file "
            f"runs/{env.run.run_id}/agent/tasks/analyze-test.json") in env.run.rejected("analyze-test").read_text()


def test_stale_fix_and_review_outputs(env: Env):
    accept_triage(env)
    accept_repro(env)
    pass_v3(env, "B-2")
    build_tasks(StepName.FIX, env.run, env.cfg)
    env.git.set_diff(env.run.draft_cand("B-2", 1), make_diff("url-monitor-service/src/app.cpp"))
    _age(env.write_out(env.run.fix_output("B-2", 1), fix_out("B-2", 1, "a")))
    (r,) = accept(StepName.FIX, env.run, env.cfg, env.git)
    assert not r.ok and any(p.startswith("output stale:") and "cand-1.json" in p for p in r.problems)

    (task,) = build_tasks(StepName.REVIEW, env.run, env.cfg)
    for b in task.item_ids:
        env.run.review_output(b).parent.mkdir(parents=True, exist_ok=True)
        env.run.review_output(b).write_text(f"{b}: fine\n")
    _age(env.run.review_output("B-3"))
    (r,) = accept(StepName.REVIEW, env.run, env.cfg, env.git)
    assert not r.ok and any("review/B-3.md is older than its task file" in p for p in r.problems)


# -- 3a/3b: G1 ------------------------------------------------------------------------


def test_g1_sandbox_main_moved_rejects(env: Env):
    build_tasks(StepName.ANALYZE, env.run, env.cfg)
    _write_analyst_outputs(env)
    env.repo.write("url-monitor-service/src/new.cpp", "// sneaked in\n")
    env.repo.commit("move main")
    results = accept(StepName.ANALYZE, env.run, env.cfg, env.git)
    assert not any(r.ok for r in results)
    assert any(p.startswith("G1: sandbox branch main moved since heal start") for p in results[0].problems)


def test_g1_sandbox_main_unchecked_without_record_is_a_note(env: Env):
    store = env.store
    store.state.sandbox_main_commit = None
    store.save()
    problems = g1.check_service_unchanged(env.cfg, env.run)
    assert problems == ["note: G1 sandbox main not checked: no sandbox_main_commit recorded at heal start"]


def test_g1_ignores_gitignored_files(env: Env):
    service = env.cfg.paths.service
    (service / ".gitignore").write_text("build/\n# comment\n*.tmp\n/local-only/\n")
    g1.record_service_fingerprint(env.cfg, env.run)
    (service / "url_monitor.db").write_text("sqlite")
    (service / "logs").mkdir()
    (service / "logs" / "service.log").write_text("x")
    (service / "src" / "scratch.tmp").write_text("x")
    (service / "local-only").mkdir()
    (service / "local-only" / "a.txt").write_text("x")
    assert g1.check_service_unchanged(env.cfg, env.run) == []
    (service / "src" / "real.cpp").write_text("x")
    (problem,) = g1.check_service_unchanged(env.cfg, env.run)
    assert "(added src/real.cpp)" in problem


def test_g1_old_manifest_with_ignored_entries_still_passes(env: Env):
    (env.cfg.paths.service / "url_monitor.db").write_text("v1")
    manifest = g1.service_manifest(env.cfg.paths.service) | {"url_monitor.db": "0" * 64}
    env.run.service_fingerprint.write_text(json.dumps(manifest))
    assert g1.check_service_unchanged(env.cfg, env.run) == []


# -- 5: quoted / spaced paths reach the path check ----------------------------------------

QUOTED = '''diff --git "a/url-monitor-service/docs/top-\\303\\251.md" "b/url-monitor-service/docs/top-\\303\\251.md"
new file mode 100644
index 0000000..1111111
--- /dev/null
+++ "b/url-monitor-service/docs/top-\\303\\251.md"
@@ -0,0 +1 @@
+x
'''
SPACED = '''diff --git a/url-monitor-service/docs/my notes.md b/url-monitor-service/docs/my notes.md
index 1111111..2222222 100644
--- a/url-monitor-service/docs/my notes.md
+++ b/url-monitor-service/docs/my notes.md
@@ -1 +1 @@
-a
+b
'''


def test_quoted_and_spaced_paths_in_read_only_area_are_rejected(env: Env):
    accept_triage(env)
    accept_repro(env)
    pass_v3(env, "B-2")
    build_tasks(StepName.FIX, env.run, env.cfg)
    env.git.set_diff(env.run.draft_cand("B-2", 1), make_diff("url-monitor-service/src/app.cpp") + QUOTED + SPACED)
    env.write_out(env.run.fix_output("B-2", 1), fix_out("B-2", 1, "a"))
    (r,) = accept(StepName.FIX, env.run, env.cfg, env.git)
    assert not r.ok
    assert "paths: B-2/cand-1: url-monitor-service/docs/top-é.md is read-only" in r.problems
    assert "paths: B-2/cand-1: url-monitor-service/docs/my notes.md is read-only" in r.problems


def test_diff_files_parses_every_header_form():
    rename = ("diff --git a/url-monitor-service/src/a.cpp b/url-monitor-service/tests/b.cpp\n"
              "similarity index 95%\nrename from url-monitor-service/src/a.cpp\nrename to url-monitor-service/tests/b.cpp\n")
    mixed = ('diff --git a/x/plain.cpp "b/x/tab\\there.cpp"\n')
    assert v.diff_files(QUOTED) == ["url-monitor-service/docs/top-é.md"]
    assert v.diff_files(SPACED) == ["url-monitor-service/docs/my notes.md"]
    assert v.diff_files(rename) == ["url-monitor-service/src/a.cpp", "url-monitor-service/tests/b.cpp"]
    assert v.diff_files(mixed) == ["x/plain.cpp", "x/tab\there.cpp"]
    # a deleted file only shows its old path in the --- header
    deleted = "--- a/url-monitor-service/docs/gone.md\n+++ /dev/null\n@@ -1 +0,0 @@\n-x\n"
    assert v.diff_files(deleted) == ["url-monitor-service/docs/gone.md"]


# -- 7: diff_stat counts hunk lines only -------------------------------------------------


def test_diff_stat_counts_lines_that_look_like_headers():
    d = ("diff --git a/s/a.cpp b/s/a.cpp\n--- a/s/a.cpp\n+++ b/s/a.cpp\n@@ -1,3 +1,3 @@\n"
         " int i;\n---i;\n+++i;\n-x\n+y\n")
    st = v.diff_stat(d)
    assert (st.insertions, st.deletions, st.files) == (2, 2, ["s/a.cpp"])
    # the identity used to collapse duplicates sees them too
    assert {"---i;", "+++i;"} <= set(v.normalized_diff(d).splitlines())
