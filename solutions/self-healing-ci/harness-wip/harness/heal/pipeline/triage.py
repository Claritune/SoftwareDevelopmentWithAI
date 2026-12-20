"""`heal triage`: parse -> detect -> cluster -> flake -> packs -> analyst tasks.

OWNER: lead. Public signatures below are frozen for wave 2; implement the
bodies (and add private helpers freely). Signature changes go through the lead.
"""

from __future__ import annotations

from heal.contracts.models import TriageSnapshot
from heal.contracts.paths import RunPaths
from heal.core.config import HealConfig

from heal.core.errors import NotImplementedYet

_TODO = "heal.pipeline.triage is not implemented yet (wave 2, lead)"

def triage(cfg: HealConfig, run: RunPaths) -> TriageSnapshot:
    raise NotImplementedYet(_TODO)
