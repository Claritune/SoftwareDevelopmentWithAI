"""Evidence packs per analyst domain and cluster (size-capped Markdown).

OWNER: dev-rules. Public signatures below are frozen for wave 2; implement the
bodies (and add private helpers freely). Signature changes go through the lead.
"""

from __future__ import annotations

from pathlib import Path

from heal.contracts.models import Cluster, EvidenceItem
from heal.contracts.paths import RunPaths

from heal.core.errors import NotImplementedYet

_TODO = "heal.evidence.packs is not implemented yet (wave 2, dev-rules)"

def write_packs(run: RunPaths, clusters: list[Cluster], items: list[EvidenceItem]) -> list[Path]:
    """Write RunPaths.pack_file(analyst, cluster_id) for every cluster; return paths."""
    raise NotImplementedYet(_TODO)
