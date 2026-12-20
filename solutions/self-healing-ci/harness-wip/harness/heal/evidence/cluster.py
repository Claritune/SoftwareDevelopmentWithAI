"""Signature normalisation and clustering (C-nn), masking links, cross-run sig.

OWNER: dev-rules. Public signatures below are frozen for wave 2; implement the
bodies (and add private helpers freely). Signature changes go through the lead.
"""

from __future__ import annotations

from heal.contracts.models import Cluster, EvidenceItem, ParsedArtifacts, Stage

from heal.core.errors import NotImplementedYet

_TODO = "heal.evidence.cluster is not implemented yet (wave 2, dev-rules)"

def signature_hash(source: str, signature: str) -> str:
    """Stable short hash identifying a cluster across runs."""
    raise NotImplementedYet(_TODO)


def build_clusters(items: list[EvidenceItem]) -> list[Cluster]:
    """Group items by (source, signature); ids C-01.. in stable order; masks set."""
    raise NotImplementedYet(_TODO)


def unobserved_stages(artifacts: ParsedArtifacts, clusters: list[Cluster]) -> list[Stage]:
    """Stages whose results are hidden by an earlier failure (e.g. tests NOT_BUILT)."""
    raise NotImplementedYet(_TODO)
