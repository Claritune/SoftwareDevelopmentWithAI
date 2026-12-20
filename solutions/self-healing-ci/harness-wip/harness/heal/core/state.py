"""Run state: which step is done, what a re-run invalidates, what to do next."""

from __future__ import annotations

from pathlib import Path

from heal.contracts.models import STEP_ORDER, RunState, StepName, StepState, StepStatus
from heal.contracts.paths import RunPaths, WorkspacePaths, base_branch

from . import clock
from .errors import NoRunError, StepOrderError
from .io import read_model, write_model

# What the operator (or /heal-cycle) runs to advance each step.
NEXT_COMMAND: dict[StepName, str] = {
    StepName.START: "heal start",
    StepName.TRIAGE: "heal triage",
    StepName.ANALYZE: "run the analyst subagents listed by `heal next`, then `heal accept analyze`",
    StepName.TRIAGE_LEAD: "run heal-triage-lead, then `heal accept triage`",
    StepName.REPRO: "heal repro; run heal-reproducer per bug, then `heal accept repro`",
    StepName.FIX: "heal propose; run heal-fixer per bug, then `heal accept fix`",
    StepName.VERIFY: "heal verify",
    StepName.REVIEW: "run heal-reviewer, then `heal accept review`",
    StepName.RECOMMEND: "heal recommend",
    StepName.INTEGRATE: "edit selection.yaml, then `heal integrate`",
}


def list_runs(ws: WorkspacePaths) -> list[str]:
    if not ws.runs.is_dir():
        return []
    return sorted(d.name for d in ws.runs.iterdir() if (d / "state.json").is_file())


def resolve_run(ws: WorkspacePaths, run_id: str | None = None) -> RunPaths:
    """The named run, or the latest one."""
    runs = list_runs(ws)
    if run_id:
        if run_id not in runs:
            raise NoRunError(f"no run {run_id!r} under {ws.runs}")
        return ws.run(run_id)
    if not runs:
        raise NoRunError("no run yet: start one with `heal start`")
    return ws.run(runs[-1])


class StateStore:
    """Load/modify/save runs/<id>/state.json. Every mutation is saved immediately."""

    def __init__(self, run: RunPaths) -> None:
        self.run = run
        self._state: RunState | None = None

    # -- persistence -----------------------------------------------------------
    @classmethod
    def create(cls, run: RunPaths, base_ref: str, from_run: str | None = None) -> "StateStore":
        store = cls(run)
        store._state = RunState(
            run_id=run.run_id, created=clock.now_iso(), base_ref=base_ref,
            base_branch=base_branch(run.run_id), from_run=from_run,
        )
        store.save()
        return store

    @property
    def state(self) -> RunState:
        if self._state is None:
            if not self.run.state.is_file():
                raise NoRunError(f"run {self.run.run_id} has no state.json")
            self._state = read_model(self.run.state, RunState)
        return self._state

    def save(self) -> Path:
        return write_model(self.run.state, self.state)

    # -- queries -----------------------------------------------------------------
    def status(self, step: StepName) -> StepStatus:
        return self.state.steps[step].status

    def require_done(self, *steps: StepName) -> None:
        missing = [s.value for s in steps if self.status(s) is not StepStatus.DONE]
        if missing:
            raise StepOrderError(f"steps not done yet: {', '.join(missing)}")

    def require_previous_done(self, step: StepName) -> None:
        idx = STEP_ORDER.index(step)
        self.require_done(*STEP_ORDER[:idx])

    def current_step(self) -> StepName | None:
        """First step that is not DONE (None when the whole run is done)."""
        for s in STEP_ORDER:
            if self.status(s) is not StepStatus.DONE:
                return s
        return None

    def next_action(self) -> str:
        step = self.current_step()
        if step is None:
            return f"run complete: start the next iteration with `heal start --from heal/{self.run.run_id}/integration`"
        st = self.state.steps[step]
        if st.status is StepStatus.REJECTED:
            return f"{step.value}: agent output rejected ({st.note}); re-run the agent with the *.rejected.md file, then accept again"
        if st.status is StepStatus.PAUSED:
            return f"{step.value}: paused ({st.note})"
        if st.status is StepStatus.FAILED:
            return f"{step.value}: failed ({st.note}); fix the cause and re-run `{NEXT_COMMAND[step]}`"
        return NEXT_COMMAND[step]

    # -- mutations ---------------------------------------------------------------
    def _set(self, step: StepName, status: StepStatus, note: str = "") -> None:
        st = self.state.steps[step]
        if status is StepStatus.RUNNING:
            st.started, st.finished = clock.now_iso(), None
        if status in (StepStatus.DONE, StepStatus.FAILED, StepStatus.REJECTED, StepStatus.PAUSED,
                      StepStatus.WAITING_AGENT):
            st.finished = clock.now_iso()
        st.status, st.note = status, note
        self.save()

    def begin(self, step: StepName, note: str = "") -> None:
        """Start (or re-start) a step: later steps that had progressed become INVALIDATED."""
        self.invalidate_after(step)
        self._set(step, StepStatus.RUNNING, note)

    def waiting_agent(self, step: StepName, note: str = "") -> None:
        self._set(step, StepStatus.WAITING_AGENT, note)

    def done(self, step: StepName, note: str = "") -> None:
        self._set(step, StepStatus.DONE, note)

    def failed(self, step: StepName, note: str) -> None:
        self._set(step, StepStatus.FAILED, note)

    def rejected(self, step: StepName, note: str) -> None:
        self._set(step, StepStatus.REJECTED, note)

    def paused(self, step: StepName, note: str) -> None:
        self._set(step, StepStatus.PAUSED, note)

    def invalidate_after(self, step: StepName) -> list[StepName]:
        idx = STEP_ORDER.index(step)
        changed: list[StepName] = []
        for s in STEP_ORDER[idx + 1:]:
            st = self.state.steps[s]
            if st.status is not StepStatus.PENDING:
                self.state.steps[s] = StepState(status=StepStatus.INVALIDATED, note=f"invalidated by re-run of {step.value}")
                changed.append(s)
        if changed:
            self.save()
        return changed
