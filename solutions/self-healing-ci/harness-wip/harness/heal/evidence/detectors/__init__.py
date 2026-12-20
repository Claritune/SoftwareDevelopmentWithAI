"""Detectors: parsed artifacts -> evidence items (+ filtered-noise counts).

OWNER: dev-rules. Public signatures below are frozen for wave 2; implement the
bodies (and add private helpers freely). Signature changes go through the lead.
"""

from __future__ import annotations

from heal.contracts.models import EvidenceItem, FilteredCount, ParsedArtifacts
from heal.contracts.paths import WorkspacePaths

from heal.core.errors import NotImplementedYet

_TODO = "heal.evidence.detectors is not implemented yet (wave 2, dev-rules)"

def detect_all(artifacts: ParsedArtifacts, ws: WorkspacePaths) -> tuple[list[EvidenceItem], list[FilteredCount]]:
    """Run every detector; return items with ids E-00001.. in stable order, and the
    filtered expected-noise counts (written to triage/filtered.json by the caller)."""
    raise NotImplementedYet(_TODO)
