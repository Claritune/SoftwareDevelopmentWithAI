"""`heal propose`: candidate drafts (base + repro commit) and fix tasks.

OWNER: dev-verify. Public signatures below are frozen for wave 2; implement the
bodies (and add private helpers freely). Signature changes go through the lead.
"""

from __future__ import annotations

from heal.contracts.models import AgentTask
from heal.contracts.interfaces import CiRunner, Git
from heal.contracts.paths import RunPaths
from heal.core.config import HealConfig

from heal.core.errors import NotImplementedYet

_TODO = "heal.pipeline.propose is not implemented yet (wave 2, dev-verify)"

def prepare(run: RunPaths, cfg: HealConfig, git: Git) -> list[AgentTask]:
    raise NotImplementedYet(_TODO)
