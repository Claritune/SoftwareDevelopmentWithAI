"""Placeholder AgentRunner for a future LLM API host (interface only).

OWNER: dev-agents. A real implementation would load ``definitions/<agent>/role.md``
as the system prompt, send the task file, expose ``heal log|db`` as tools, write the
task's output file and return the dispatch. Nothing else in the harness changes.
"""

from __future__ import annotations

from pathlib import Path

from heal.contracts.models import AgentDispatch, AgentTask
from heal.core.errors import NotImplementedYet


class ApiRunner:
    host = "api"

    def dispatch(self, task: AgentTask, task_path: Path) -> AgentDispatch:
        raise NotImplementedYet(
            f"the API agent host is not implemented: run task {task.task_id} ({task_path.as_posix()}) "
            f"with Claude Code instead (subagent heal-{task.agent.value})"
        )
