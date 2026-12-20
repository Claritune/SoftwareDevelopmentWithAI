"""`heal integrate`: merge selection, pause on conflict, full CI, verdict.

OWNER: dev-report. Public signatures below are frozen for wave 2; implement the
bodies (and add private helpers freely). Signature changes go through the lead.
"""

from __future__ import annotations

from heal.contracts.models import IntegrationOutcome
from heal.contracts.interfaces import CiRunner, Git
from heal.contracts.paths import RunPaths
from heal.core.config import HealConfig

from heal.core.errors import NotImplementedYet

_TODO = "heal.pipeline.integrate is not implemented yet (wave 2, dev-report)"

def integrate(run: RunPaths, cfg: HealConfig, git: Git, ci: CiRunner, *, resume: bool = False) -> IntegrationOutcome:
    raise NotImplementedYet(_TODO)
