"""Spec §7 rules as data (spec_events.yaml) and fleet expectations (fleet.py).

OWNER: dev-rules. Public signatures below are frozen for wave 2; implement the
bodies (and add private helpers freely). Signature changes go through the lead.
"""

from __future__ import annotations

from typing import Any

from heal.contracts.paths import WorkspacePaths

from heal.core.errors import NotImplementedYet

_TODO = "heal.evidence.rules is not implemented yet (wave 2, dev-rules)"

def load_spec_rules(ws: WorkspacePaths) -> Any:
    """Parsed spec_events.yaml (shape owned by dev-rules)."""
    raise NotImplementedYet(_TODO)
