"""`heal recommend`: pick rule, trial merge, REPORT.md, selection.yaml.

OWNER: dev-report. Public signatures below are frozen for wave 2; implement the
bodies (and add private helpers freely). Signature changes go through the lead.
"""

from __future__ import annotations

from heal.contracts.models import Recommendation
from heal.contracts.interfaces import CiRunner, Git
from heal.contracts.paths import RunPaths
from heal.core.config import HealConfig

from heal.core.errors import NotImplementedYet

_TODO = "heal.pipeline.recommend is not implemented yet (wave 2, dev-report)"

def recommend(run: RunPaths, cfg: HealConfig, git: Git, ci: CiRunner) -> Recommendation:
    raise NotImplementedYet(_TODO)
