"""Expected backend behaviour from fake_fleet.py PROFILES (parsed with ast, never imported).

OWNER: dev-rules. Public signatures below are frozen for wave 2; implement the
bodies (and add private helpers freely). Signature changes go through the lead.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from heal.core.errors import NotImplementedYet

_TODO = "heal.evidence.rules.fleet is not implemented yet (wave 2, dev-rules)"

def load_fleet_expectations(fleet_script: Path) -> dict[str, Any]:
    """Fleet service name -> expected behaviour (shape owned by dev-rules)."""
    raise NotImplementedYet(_TODO)
