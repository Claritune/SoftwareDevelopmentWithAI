"""`heal verify`: V1–V8 per candidate, in parallel worktrees.

OWNER: dev-verify. Public signatures below are frozen for wave 2; implement the
bodies (and add private helpers freely). Signature changes go through the lead.
"""

from __future__ import annotations

from heal.contracts.models import VerifyResult
from heal.contracts.interfaces import CiRunner, Git
from heal.contracts.paths import RunPaths
from heal.core.config import HealConfig

from heal.core.errors import NotImplementedYet

_TODO = "heal.pipeline.verify is not implemented yet (wave 2, dev-verify)"

def verify_all(run: RunPaths, cfg: HealConfig, git: Git, ci: CiRunner) -> list[VerifyResult]:
    """Verify every accepted candidate; write RunPaths.verify_result for each."""
    raise NotImplementedYet(_TODO)
