"""Agent *output* models (what each heal-* subagent writes under agent/out/).

OWNER: dev-agents. These shapes are the agent-facing contract; the JSON schemas in
``definitions/<agent>/output.schema.json`` are generated from them (see ``schemas.py``).
On accept the gateway converts them into the frozen ``heal.contracts`` models.

Shapes per agent:

* analysts (``agent/out/analyze-<domain>.json``): :class:`AnalystOutput` — one
  :class:`AnalystFinding` per cluster id of the task, with a proposed disposition.
  ``bug_key`` is an analyst-local label that groups the analyst's own clusters into
  one suspected bug; the triage lead assigns the real ``B-<n>`` ids.
* triage lead (``agent/out/triage.json``): exactly :class:`heal.contracts.models.TriageResult`.
* reproducer (``agent/out/repro-B-<n>.json``): :class:`ReproOutput`; the code change
  itself lives in the draft worktree and is captured as a diff at accept.
* fixer (``agent/out/fix-B-<n>/cand-<k>.json``): :class:`FixCandidateOutput` per used
  draft, or ``agent/out/fix-B-<n>/no-fix.json`` (:class:`NoFixOutput`) when it can
  offer no candidate at all.
* reviewer (``agent/out/review/B-<n>.md``): plain markdown, non-empty, at most
  :data:`REVIEW_MAX_LINES` non-blank lines per bug.

Agents never report verification: any ``verified``/``fixed`` key is stripped
before validation (G3) and the strip is noted in the accept result.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from heal.contracts.models import (
    AnalystDomain,
    BugClass,
    DispositionKind,
    Hypothesis,
    Model,
    ReproKind,
    Severity,
    TriageResult,
)

OUTPUT_SCHEMA_VERSION = 1
REVIEW_MAX_LINES = 6  # "3-5 lines" per bug, with one line of slack for a heading
NO_FIX_FILE = "no-fix.json"  # inside agent/out/fix-B-<n>/ (next to cand-<k>.json)

SpecRef = Annotated[
    str,
    Field(
        description="Section of url-monitor-service/docs/spec.md in canonical form: "
        "'§<n>' or '§<n>.<m>', optionally followed by a space and the section title, "
        "e.g. '§3 Status state machine'.",
        examples=["§3", "§7 Logging"],
    ),
]


class AnalystFinding(Model):
    """The analyst's proposal for one cluster."""

    cluster_id: str
    kind: DispositionKind
    bug_key: str | None = Field(
        default=None,
        description="Required when kind == 'bug': analyst-local label grouping clusters "
        "that share one root cause (e.g. 'probe-rename'). Not a B-<n> id.",
    )
    bug_class: BugClass | None = Field(default=None, description="Suggested class when kind == 'bug'.")
    severity: Severity | None = Field(default=None, description="Suggested severity when kind == 'bug'.")
    masks_other_stages: bool = Field(
        default=False, description="True if this cluster makes later CI stages unobservable."
    )
    spec_ref: SpecRef | None = None
    hypotheses: list[Hypothesis] = Field(default_factory=list, description="Ranked, most likely first.")
    remediation: str | None = Field(default=None, description="Required when kind == 'environment'.")
    reason: str | None = Field(default=None, description="Required when kind == 'undetermined'.")
    notes: str = ""


class AnalystOutput(Model):
    """agent/out/analyze-<domain>.json"""

    schema_version: int = OUTPUT_SCHEMA_VERSION
    domain: AnalystDomain
    findings: list[AnalystFinding]


# The triage lead writes the contracts model verbatim.
TriageLeadOutput = TriageResult


class ReproOutput(Model):
    """agent/out/repro-B-<n>.json — describes the reproduction in the draft worktree."""

    schema_version: int = OUTPUT_SCHEMA_VERSION
    bug_id: str
    kind: ReproKind = Field(
        description="gtest: new/changed test in the draft (diff required); existing_test: "
        "test_defect bug, name the existing failing test, no diff; compile: the build failure "
        "itself is the repro; runtime: load run + log/DB signatures that must be present on base."
    )
    tests: list[str] = Field(
        default_factory=list, description="GoogleTest full names 'Suite.Name' that must fail on base."
    )
    signatures: list[str] = Field(
        default_factory=list, description="runtime kind: cluster sigs (from clusters.json) of this bug."
    )
    notes: str = ""


class FixCandidateOutput(Model):
    """agent/out/fix-B-<n>/cand-<k>.json — one per non-empty draft cand-<k>."""

    schema_version: int = OUTPUT_SCHEMA_VERSION
    bug_id: str
    k: int = Field(ge=1)
    strategy: str = Field(min_length=1, description="One line: how this candidate differs from the others.")
    rationale: str = Field(min_length=1)
    risk: str = Field(min_length=1)
    spec_ref: SpecRef | None = None


class NoFixOutput(Model):
    """agent/out/fix-B-<n>/no-fix.json — the fixer's explicit no_fix_reason."""

    schema_version: int = OUTPUT_SCHEMA_VERSION
    bug_id: str
    no_fix_reason: str = Field(min_length=1)


ReviewMarkdown = Annotated[
    str,
    Field(
        min_length=1,
        title="ReviewMarkdown",
        description=f"agent/out/review/B-<n>.md: markdown comparing the bug's candidates "
        f"(risk, what each changes, spec fit); at most {REVIEW_MAX_LINES} non-blank lines. Advisory only.",
    ),
]
