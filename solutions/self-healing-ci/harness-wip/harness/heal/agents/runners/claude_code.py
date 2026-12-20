"""AgentRunner for Claude Code subagents (manual / orchestrated dispatch).

OWNER: dev-agents. ``dispatch`` does not run anything: it tells the operator (or the
``/heal-cycle`` command) which generated subagent to start on which task file.
:func:`pending_dispatches` lists the dispatches for the run's current agent step, so
``heal next`` can print them (the CLI does the printing).
"""

from __future__ import annotations

from pathlib import Path

from heal.contracts.models import AgentDispatch, AgentName, AgentTask, StepStatus
from heal.contracts.paths import RunPaths
from heal.core.state import StateStore

SUBAGENT_PREFIX = "heal-"


def subagent_name(agent: AgentName) -> str:
    return f"{SUBAGENT_PREFIX}{agent.value}"


class ClaudeCodeRunner:
    host = "claude-code"

    def dispatch(self, task: AgentTask, task_path: Path) -> AgentDispatch:
        sub = subagent_name(task.agent)
        msg = f"run subagent {sub} on task {task_path.as_posix()} (writes {task.output_path})"
        if task.rejected_path:
            msg += f"; address {task.rejected_path} first"
        return AgentDispatch(
            task_id=task.task_id, agent=task.agent, subagent=sub, task_path=task_path.as_posix(),
            output_path=task.output_path, message=msg,
        )


def pending_dispatches(run: RunPaths, runner: ClaudeCodeRunner | None = None) -> list[AgentDispatch]:
    """Dispatches for the current step when it waits for (or rejected) agent output.

    Task paths are workspace-relative, as the subagents run from the workspace root."""
    from heal.agents.gateway import AGENT_STEPS, load_tasks

    store = StateStore(run)
    step = store.current_step()
    if step not in AGENT_STEPS or store.status(step) not in (StepStatus.WAITING_AGENT, StepStatus.REJECTED):
        return []
    runner = runner or ClaudeCodeRunner()
    out = []
    for task in load_tasks(step, run):
        if store.status(step) is StepStatus.REJECTED and not run.rejected(task.task_id).is_file():
            continue  # accepted already; only re-run the rejected tasks
        out.append(runner.dispatch(task, Path(run.ws.rel(run.task(task.task_id)))))
    return out
