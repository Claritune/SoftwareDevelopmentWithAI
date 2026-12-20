"""Shared data contracts for the heal harness.

FROZEN per wave: only the lead edits this file. Workers request changes in their report.

Every artifact the harness writes to `runs/<id>/` is one of these models serialised
as JSON (``model.model_dump_json(indent=2)``) or JSON Lines. Agent *output* schemas
live in ``heal/agents/definitions/`` and are converted into these models on accept.
"""

from __future__ import annotations

import re
from enum import Enum
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

SCHEMA_VERSION = 1

BUG_ID_RE = re.compile(r"^B-\d+$")
CLUSTER_ID_RE = re.compile(r"^C-\d{2,}$")
CAND_RE = re.compile(r"^cand-\d+$")


class Model(BaseModel):
    """Base for all contracts: unknown fields are an error, enums dump as values."""

    model_config = ConfigDict(extra="forbid", use_enum_values=False)


# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------


class Stage(str, Enum):
    BUILD = "build"
    LINT = "lint"
    TEST = "test"
    LOAD = "load"


STAGE_ORDER: tuple[Stage, ...] = (Stage.BUILD, Stage.LINT, Stage.TEST, Stage.LOAD)


class StageStatus(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    SKIPPED = "skipped"  # not run (e.g. load disabled)


class Domain(str, Enum):
    """Evidence domain of a cluster."""

    BUILD = "build"  # service or test-binary compile errors
    LINT = "lint"
    TEST = "test"  # failing test cases (suite compiled)
    RUNTIME = "runtime"  # log, log invariants, DB, load client


class AnalystDomain(str, Enum):
    """Which domain analyst handles a cluster (design.md §3.1)."""

    BUILD = "build"  # build + lint
    TEST = "test"
    RUNTIME = "runtime"


ANALYST_FOR_DOMAIN: dict[Domain, AnalystDomain] = {
    Domain.BUILD: AnalystDomain.BUILD,
    Domain.LINT: AnalystDomain.BUILD,
    Domain.TEST: AnalystDomain.TEST,
    Domain.RUNTIME: AnalystDomain.RUNTIME,
}


class Source(str, Enum):
    """Detector that produced an evidence item (spec §5.2 table)."""

    COMPILER = "compiler"
    CLANG_TIDY = "clang_tidy"
    TEST_RESULT = "test_result"
    LOG = "log"
    LOG_INVARIANT = "log_invariant"
    DB_INVARIANT = "db_invariant"
    LOAD_CLIENT = "load_client"


class Severity(str, Enum):
    BLOCKER = "blocker"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


SEVERITY_ORDER: tuple[Severity, ...] = (Severity.BLOCKER, Severity.HIGH, Severity.MEDIUM, Severity.LOW)


class DispositionKind(str, Enum):
    BUG = "bug"
    FLAKY = "flaky"
    ENVIRONMENT = "environment"
    EXPECTED = "expected"
    UNDETERMINED = "undetermined"


class BugClass(str, Enum):
    REGRESSION = "regression"
    TEST_DEFECT = "test_defect"
    ENVIRONMENT_IN_REPO = "environment_in_repo"
    UNDETERMINED = "undetermined"


class ReproKind(str, Enum):
    GTEST = "gtest"  # new/changed GoogleTest case that fails on base
    EXISTING_TEST = "existing_test"  # test_defect: the existing failing test
    COMPILE = "compile"  # test binary / service failing to build is the repro
    RUNTIME = "runtime"  # 60 s load + log/DB signature must be present on base


class CheckId(str, Enum):
    V1 = "V1"  # applies, allowed paths, repro untouched
    V2 = "V2"  # builds
    V3 = "V3"  # repro fails before
    V4 = "V4"  # repro passes after (x5)
    V5 = "V5"  # no regressions
    V6 = "V6"  # lint on changed files
    V7 = "V7"  # log/DB signatures gone in 60 s load
    V8 = "V8"  # scope / assertion changes


ALL_CHECKS: tuple[CheckId, ...] = tuple(CheckId)


class CheckStatus(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    SKIPPED = "skipped"  # not run because an earlier check failed
    NA = "na"  # not applicable to this bug


class StepName(str, Enum):
    START = "start"
    TRIAGE = "triage"
    ANALYZE = "analyze"
    TRIAGE_LEAD = "triage_lead"
    REPRO = "repro"
    FIX = "fix"
    VERIFY = "verify"
    REVIEW = "review"
    RECOMMEND = "recommend"
    INTEGRATE = "integrate"


STEP_ORDER: tuple[StepName, ...] = tuple(StepName)


class StepStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    WAITING_AGENT = "waiting_agent"  # task files written, agent output expected
    REJECTED = "rejected"  # agent output failed validation (see *.rejected.md)
    PAUSED = "paused"  # human action needed (merge conflict)
    DONE = "done"
    FAILED = "failed"  # harness error
    INVALIDATED = "invalidated"  # an earlier step was re-run


class AgentName(str, Enum):
    BUILD_ANALYST = "build-analyst"
    TEST_ANALYST = "test-analyst"
    RUNTIME_ANALYST = "runtime-analyst"
    TRIAGE_LEAD = "triage-lead"
    REPRODUCER = "reproducer"
    FIXER = "fixer"
    REVIEWER = "reviewer"


ANALYST_AGENT: dict[AnalystDomain, AgentName] = {
    AnalystDomain.BUILD: AgentName.BUILD_ANALYST,
    AnalystDomain.TEST: AgentName.TEST_ANALYST,
    AnalystDomain.RUNTIME: AgentName.RUNTIME_ANALYST,
}


# ---------------------------------------------------------------------------
# CI
# ---------------------------------------------------------------------------


class PortPair(Model):
    service: int
    fleet: int


class CiOptions(Model):
    build_dir: str = "build"  # relative to the service dir in the worktree
    stages: list[Stage] = Field(default_factory=lambda: list(STAGE_ORDER))
    load_seconds: int = 180
    load_rps: float = 15.0
    load_seed: int = 42
    ports: PortPair | None = None  # None = the service defaults (8000/8900)
    lint_files: list[str] | None = None  # service-relative paths; None = all of src/


class StageResult(Model):
    stage: Stage
    status: StageStatus
    exit_code: int | None = None
    duration_s: float = 0.0
    log_file: str | None = None  # file name inside the ci-artifacts dir


class CiRun(Model):
    worktree: str
    artifacts_dir: str
    options: CiOptions
    stages: list[StageResult]


# ---------------------------------------------------------------------------
# Parser records (evidence/parsers -> detectors)
# ---------------------------------------------------------------------------


class CompilerDiagnostic(Model):
    artifact: str  # "build.txt" | "test.txt"
    artifact_line: int  # 1-based line in the artifact
    file: str  # as printed (absolute); detectors make it service-relative
    line: int
    col: int | None = None
    severity: Literal["error", "warning", "note", "fatal error"]
    message: str
    context: list[str] = Field(default_factory=list)  # following source/caret lines


class LintFinding(Model):
    artifact_line: int
    file: str
    line: int
    col: int | None = None
    severity: Literal["error", "warning", "note"]
    message: str
    check: str  # e.g. "misc-throw-by-value-catch-by-reference"
    as_error: bool = False  # promoted by -warnings-as-errors


class TestCaseResult(Model):
    __test__: ClassVar[bool] = False  # not a pytest test class

    suite: str
    name: str
    status: Literal["passed", "failed", "not_run", "skipped"]
    message: str = ""  # assertion text / failure output
    file: str | None = None
    line: int | None = None
    duration_s: float | None = None
    not_built: bool = False  # the ctest *_NOT_BUILT placeholder

    @computed_field  # type: ignore[prop-decorator]
    @property
    def full_name(self) -> str:
        return f"{self.suite}.{self.name}" if self.suite else self.name


class LoadSummary(Model):
    client_status_counts: dict[str, int] = Field(default_factory=dict)
    service_exit_codes: list[int] = Field(default_factory=list)
    log_lines: int | None = None


class LogRecord(Model):
    line_no: int  # 1-based line of the event line in service.log
    ts: str
    level: str  # DEBUG | INFO | WARNING | ERROR
    logger: str
    event: str
    fields: dict[str, str] = Field(default_factory=dict)  # quotes removed
    exception: list[str] = Field(default_factory=list)  # indented detail lines, stripped
    raw: str


class UnparsedLine(Model):
    line_no: int
    raw: str


class ParsedArtifacts(Model):
    """Everything the parsers extract from one ci-artifacts directory."""

    artifacts_dir: str
    stages: list[StageResult] = Field(default_factory=list)
    build_diagnostics: list[CompilerDiagnostic] = Field(default_factory=list)  # build.txt
    test_build_diagnostics: list[CompilerDiagnostic] = Field(default_factory=list)  # test.txt
    lint: list[LintFinding] = Field(default_factory=list)
    tests: list[TestCaseResult] = Field(default_factory=list)
    load: LoadSummary | None = None
    log: list[LogRecord] = Field(default_factory=list)
    log_unparsed: list[UnparsedLine] = Field(default_factory=list)
    db_path: str | None = None


# ---------------------------------------------------------------------------
# Evidence and clusters
# ---------------------------------------------------------------------------


class EvidenceItem(Model):
    id: str  # "E-00001", assigned in stable order
    domain: Domain
    source: Source
    signature: str  # normalised, human-readable
    location: str | None = None  # "src/app.cpp:112" | "service.log:812" | "junit:Suite.name"
    excerpt: str
    count: int = 1
    attrs: dict[str, str] = Field(default_factory=dict)
    severity_hint: Severity = Severity.MEDIUM


class Cluster(Model):
    id: str  # "C-01"
    domain: Domain
    source: Source
    sig: str  # stable hash of (source, signature); comparable across runs
    signature: str
    count: int
    item_ids: list[str]
    excerpts: list[str] = Field(default_factory=list)  # <= 10 representatives
    locations: list[str] = Field(default_factory=list)
    masks: list[Stage] = Field(default_factory=list)  # stages this cluster makes unobservable
    severity_hint: Severity = Severity.MEDIUM

    @computed_field  # type: ignore[prop-decorator]
    @property
    def analyst(self) -> AnalystDomain:
        return ANALYST_FOR_DOMAIN[self.domain]


class FilteredCount(Model):
    """Expected noise removed by a rule; kept so filtering is auditable."""

    rule: str
    reason: str
    count: int


class TriageSnapshot(Model):
    """triage/clusters.json"""

    run_id: str
    unobserved_stages: list[Stage] = Field(default_factory=list)
    clusters: list[Cluster]
    filtered: list[FilteredCount] = Field(default_factory=list)
    evidence_count: int


class FlakeResult(Model):
    test: str  # Suite.name
    runs: int
    passes: int
    fails: int
    note: str | None = None  # crash / timeout / filter matched no test

    @computed_field  # type: ignore[prop-decorator]
    @property
    def flaky(self) -> bool:
        return self.passes > 0 and self.fails > 0


class FlakeReport(Model):
    runs_per_test: int
    skipped_reason: str | None = None
    results: list[FlakeResult] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Triage results (from accepted agent output)
# ---------------------------------------------------------------------------


class Hypothesis(Model):
    statement: str
    evidence_refs: list[str] = Field(default_factory=list)  # cluster/item ids, file:line
    suspect_locations: list[str] = Field(default_factory=list)


class Disposition(Model):
    cluster_id: str
    kind: DispositionKind
    bug_id: str | None = None
    remediation: str | None = None
    spec_ref: str | None = None
    reason: str | None = None


class Bug(Model):
    id: str  # "B-1"
    title: str
    bug_class: BugClass
    severity: Severity
    spec_ref: str | None = None
    clusters: list[str]
    hypotheses: list[Hypothesis]
    masked_by: str | None = None

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not BUG_ID_RE.match(v):
            raise ValueError(f"bug id must match B-<n>: {v!r}")
        return v


class TriageResult(Model):
    dispositions: list[Disposition]
    bugs: list[Bug]


# ---------------------------------------------------------------------------
# Reproduction, candidates, verification
# ---------------------------------------------------------------------------


class ReproSpec(Model):
    bug_id: str
    kind: ReproKind
    tests: list[str] = Field(default_factory=list)  # gtest full names (Suite.name)
    patch_file: str | None = None  # run-relative path to repro.patch (gtest kind)
    signatures: list[str] = Field(default_factory=list)  # cluster sigs (runtime kind)
    commit: str | None = None  # repro commit sha once applied on the repro branch


class DiffStat(Model):
    files: list[str] = Field(default_factory=list)
    insertions: int = 0
    deletions: int = 0


class Candidate(Model):
    bug_id: str
    k: int
    strategy: str
    rationale: str
    risk: str
    spec_ref: str | None = None
    patch_file: str  # run-relative path to fix.patch
    diffstat: DiffStat = Field(default_factory=DiffStat)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def name(self) -> str:
        return f"cand-{self.k}"


class CheckResult(Model):
    check: CheckId
    status: CheckStatus
    command: str | None = None
    exit_code: int | None = None
    duration_s: float | None = None
    log_file: str | None = None  # run-relative
    detail: str = ""


class VerifyResult(Model):
    bug_id: str
    k: int
    branch: str
    checks: list[CheckResult]
    newly_revealed: list[str] = Field(default_factory=list)  # failing tests/sigs first observable here
    diffstat: DiffStat = Field(default_factory=DiffStat)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def verified(self) -> bool:
        """Computed by the harness only; never read from agent output (G3)."""
        by_id = {c.check: c.status for c in self.checks}
        return all(by_id.get(c) in (CheckStatus.PASS, CheckStatus.NA) for c in ALL_CHECKS)


# ---------------------------------------------------------------------------
# Recommendation, selection, integration
# ---------------------------------------------------------------------------


class MergeConflict(Model):
    a: str  # "B-1/cand-2"
    b: str
    files: list[str]


class Interaction(Model):
    candidates: list[str]  # ["B-1/cand-1", "B-3/cand-2"]
    tests: list[str]  # pass alone, fail together


class Recommendation(Model):
    picks: dict[str, str]  # bug id -> "cand-k" | "none"
    order: list[str]  # bug ids in merge order (severity)
    conflicts: list[MergeConflict] = Field(default_factory=list)
    interactions: list[Interaction] = Field(default_factory=list)
    trial_build_ok: bool | None = None
    trial_tests_ok: bool | None = None


class Selection(Model):
    run: str
    picks: dict[str, str]

    @field_validator("picks")
    @classmethod
    def _picks(cls, v: dict[str, str]) -> dict[str, str]:
        for bug, pick in v.items():
            if not BUG_ID_RE.match(bug):
                raise ValueError(f"unknown bug id format: {bug!r}")
            if pick != "none" and not CAND_RE.match(pick):
                raise ValueError(f"{bug}: pick must be 'cand-<k>' or 'none', got {pick!r}")
        return v


class MergeResult(Model):
    ok: bool
    conflicts: list[str] = Field(default_factory=list)  # conflicting file paths
    commit: str | None = None


class SigStatus(str, Enum):
    GONE = "gone"
    STILL_PRESENT = "still_present"
    NEW = "new"


class IntegrationOutcome(Model):
    branch: str
    merged: list[str]  # "B-1/cand-1"
    paused_on: str | None = None  # candidate whose merge conflicted
    bug_status: dict[str, SigStatus] = Field(default_factory=dict)  # per selected bug
    new_clusters: list[str] = Field(default_factory=list)  # sigs
    green: bool | None = None
    next_command: str | None = None


# ---------------------------------------------------------------------------
# Agents
# ---------------------------------------------------------------------------


class AgentTask(Model):
    """agent/tasks/<task_id>.json — what one agent invocation must do."""

    schema_version: int = SCHEMA_VERSION
    task_id: str  # "analyze-runtime", "triage-lead", "repro-B-1", "fix-B-1", "review"
    step: StepName
    agent: AgentName
    run_id: str
    inputs: dict[str, str]  # name -> workspace-relative path
    item_ids: list[str] = Field(default_factory=list)  # ids the output must cover exactly once
    output_path: str  # workspace-relative
    draft_worktrees: list[str] = Field(default_factory=list)  # workspace-relative, editable
    allowed_paths: list[str] = Field(default_factory=list)  # globs relative to the service dir
    rejected_path: str | None = None  # previous rejection to address, if any
    instructions: str = ""


class AgentDispatch(Model):
    """What the runner tells the operator / orchestrating session to do."""

    task_id: str
    agent: AgentName
    subagent: str  # host-specific name, e.g. "heal-runtime-analyst"
    task_path: str
    output_path: str
    message: str


class AcceptResult(Model):
    step: StepName
    task_id: str
    ok: bool
    problems: list[str] = Field(default_factory=list)  # real problems only; any => ok is False
    notes: list[str] = Field(default_factory=list)  # informational (stripped claims, collapsed duplicates)
    written: list[str] = Field(default_factory=list)  # run-relative files produced


# ---------------------------------------------------------------------------
# Run state
# ---------------------------------------------------------------------------


class StepState(Model):
    status: StepStatus = StepStatus.PENDING
    started: str | None = None
    finished: str | None = None
    note: str = ""


class RunState(Model):
    schema_version: int = SCHEMA_VERSION
    run_id: str
    created: str
    base_ref: str
    base_commit: str | None = None
    base_branch: str
    sandbox_main_commit: str | None = None  # G1: sandbox main must still point here at every accept
    from_run: str | None = None
    steps: dict[StepName, StepState] = Field(
        default_factory=lambda: {s: StepState() for s in STEP_ORDER}
    )
