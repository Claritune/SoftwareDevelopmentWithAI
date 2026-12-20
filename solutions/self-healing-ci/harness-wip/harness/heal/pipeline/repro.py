"""`heal repro` drafts + V3 for each accepted reproduction.

OWNER: dev-verify. Public signatures below are frozen for wave 2; implement the
bodies (and add private helpers freely). Signature changes go through the lead.
"""

from __future__ import annotations

from heal.contracts.models import AgentTask, CheckResult
from heal.contracts.interfaces import CiRunner, Git
from heal.contracts.paths import RunPaths
from heal.core.config import HealConfig

from heal.core.errors import NotImplementedYet

_TODO = "heal.pipeline.repro is not implemented yet (wave 2, dev-verify)"

def prepare(run: RunPaths, cfg: HealConfig, git: Git) -> list[AgentTask]:
    """Create drafts/B-n/repro worktrees (detached at base) and the repro tasks."""
    raise NotImplementedYet(_TODO)


def check_v3(run: RunPaths, cfg: HealConfig, git: Git, ci: CiRunner, bug_id: str) -> CheckResult:
    """Commit the accepted repro on heal/<id>/B-n/repro and require it to FAIL on base;
    write RunPaths.repro_check(bug_id)."""
    raise NotImplementedYet(_TODO)
