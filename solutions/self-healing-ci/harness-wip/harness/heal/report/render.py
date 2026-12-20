"""Render REPORT.md, per-bug reports and the integration report.

OWNER: dev-report. Public signatures below are frozen for wave 2; implement the
bodies (and add private helpers freely). Signature changes go through the lead.
"""

from __future__ import annotations

from pathlib import Path

from heal.contracts.models import IntegrationOutcome
from heal.contracts.paths import RunPaths

from heal.core.errors import NotImplementedYet

_TODO = "heal.report.render is not implemented yet (wave 2, dev-report)"

def render_report(run: RunPaths) -> Path:
    raise NotImplementedYet(_TODO)


def render_bug_report(run: RunPaths, bug_id: str) -> Path:
    raise NotImplementedYet(_TODO)


def render_integration_report(run: RunPaths, outcome: IntegrationOutcome) -> Path:
    raise NotImplementedYet(_TODO)
