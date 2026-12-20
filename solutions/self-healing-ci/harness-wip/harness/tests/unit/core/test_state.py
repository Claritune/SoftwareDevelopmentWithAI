from __future__ import annotations

import pytest

from heal.contracts.models import STEP_ORDER, StepName, StepStatus
from heal.contracts.paths import WorkspacePaths
from heal.core.errors import NoRunError, StepOrderError
from heal.core.state import StateStore, list_runs, resolve_run


def _store(tmp_path, run_id="20261216-120000"):
    ws = WorkspacePaths(tmp_path)
    return ws, StateStore.create(ws.run(run_id), base_ref="HEAD")


def test_create_persists_all_steps_pending(tmp_path, frozen_clock):
    ws, store = _store(tmp_path)
    reloaded = StateStore(ws.run("20261216-120000")).state
    assert reloaded.base_branch == "heal/20261216-120000/base"
    assert reloaded.created == "2026-12-16T12:00:00Z"
    assert all(reloaded.steps[s].status is StepStatus.PENDING for s in STEP_ORDER)
    assert store.current_step() is StepName.START
    assert store.next_action() == "heal start"


def test_done_advances_current_step(tmp_path):
    _, store = _store(tmp_path)
    store.begin(StepName.START)
    store.done(StepName.START)
    assert store.current_step() is StepName.TRIAGE
    store.require_done(StepName.START)
    with pytest.raises(StepOrderError):
        store.require_previous_done(StepName.ANALYZE)


def test_rerun_invalidates_later_steps(tmp_path):
    _, store = _store(tmp_path)
    for s in (StepName.START, StepName.TRIAGE, StepName.ANALYZE):
        store.begin(s)
        store.done(s)
    store.begin(StepName.TRIAGE)
    assert store.status(StepName.ANALYZE) is StepStatus.INVALIDATED
    assert store.status(StepName.TRIAGE_LEAD) is StepStatus.PENDING  # never progressed
    assert store.status(StepName.START) is StepStatus.DONE


def test_rejected_and_paused_messages(tmp_path):
    _, store = _store(tmp_path)
    store.begin(StepName.START)
    store.done(StepName.START)
    store.rejected(StepName.TRIAGE, "2 problems")
    assert "rejected" in store.next_action()
    store.paused(StepName.TRIAGE, "merge conflict")
    assert "paused" in store.next_action()


def test_resolve_run_latest_and_missing(tmp_path):
    ws = WorkspacePaths(tmp_path)
    with pytest.raises(NoRunError):
        resolve_run(ws)
    StateStore.create(ws.run("20261216-100000"), "HEAD")
    StateStore.create(ws.run("20261216-110000"), "HEAD")
    assert list_runs(ws) == ["20261216-100000", "20261216-110000"]
    assert resolve_run(ws).run_id == "20261216-110000"
    with pytest.raises(NoRunError):
        resolve_run(ws, "nope")
