"""Build agent task files and accept (validate + convert) agent outputs.

OWNER: dev-agents. Public signatures (`build_tasks`, `accept`) are frozen for wave 1.

Task building (``build_tasks``) — one task file per agent invocation, all paths
workspace-relative:

* ANALYZE: one ``analyze-<domain>`` task per analyst domain that has clusters
  (item_ids = that domain's cluster ids; inputs = clusters.json, its evidence-pack
  dir, flake.json, the service spec). Stale analyze tasks are removed.
* TRIAGE_LEAD: one ``triage-lead`` task over every cluster id, pointing at the
  accepted analyst outputs; output ``agent/out/triage.json``. Built automatically
  when ``accept(ANALYZE)`` succeeds.
* REPRO: one ``repro-B-<n>`` per bug (draft ``drafts/B-<n>/repro``, allowed paths
  ``cfg.allowed_paths.repro``).
* FIX: one ``fix-B-<n>`` per bug with an accepted repro whose V3 result
  (``bugs/B-n/v3.json``) exists and is PASS. A missing V3 means "not proven": the bug
  is skipped and the skip is named in the step note (drafts ``cand-1..max_candidates``;
  output dir ``agent/out/fix-B-<n>/``).
* REVIEW: one ``review`` task over every bug; output dir ``agent/out/review/``.

Drafts are referenced, never created here (pipeline.repro/propose create them).
If ``*.rejected.md`` exists for a task it is passed as ``rejected_path``.

Accept (``accept``): only while the step is WAITING_AGENT or REJECTED. The harness
rebuilds the step's tasks from the run's own data (clusters.json, bugs/, v3.json) and
uses *those*, never the task file's content: coverage ids come from the run, and a
task file that differs from the rebuilt task (edited by an agent, or stale) is
rejected. Per task: load the output (rejected as stale if older than its task file),
strip agent claims, validate, and only if valid write the derived files
(bugs/B-n/bug.json + report.md, repro.json + repro.patch, cand-k.json +
cand-k.patch). Invalid tasks get ``agent/out/<task>.rejected.md`` listing every
problem. The step becomes DONE (and later steps INVALIDATED) or REJECTED. G1 is
checked at every accept via :data:`G1_CHECK`.

``AcceptResult.problems`` holds real problems only; informational items (claims
stripped, collapsed duplicate candidates, G1 not checkable) go to
``AcceptResult.notes``.
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from pydantic import BaseModel

from heal.contracts.interfaces import Git
from heal.contracts.models import (
    ANALYST_AGENT,
    AcceptResult,
    AgentName,
    AgentTask,
    AnalystDomain,
    Bug,
    BugClass,
    Candidate,
    CheckResult,
    CheckStatus,
    Cluster,
    DispositionKind,
    Domain,
    FlakeReport,
    ReproKind,
    ReproSpec,
    Source,
    StepName,
    StepStatus,
    TriageResult,
    TriageSnapshot,
)
from heal.contracts.paths import (
    REVIEW_TASK_ID,
    TRIAGE_LEAD_TASK_ID,
    RunPaths,
    analyze_task_id,
    fix_task_id,
    repro_task_id,
    service_in,
)
from heal.core.config import HealConfig
from heal.core.errors import HealError, StepOrderError
from heal.core.io import read_model, write_model
from heal.core.state import StateStore

from . import validators as v
from .g1 import check_service_unchanged
from .outputs import (
    NO_FIX_FILE,
    REVIEW_MAX_LINES,
    AnalystOutput,
    FixCandidateOutput,
    NoFixOutput,
    ReproOutput,
)

AGENT_STEPS: tuple[StepName, ...] = (
    StepName.ANALYZE, StepName.TRIAGE_LEAD, StepName.REPRO, StepName.FIX, StepName.REVIEW,
)
# `heal accept <name>` per step (mirrors cli.ACCEPT_STEPS).
ACCEPT_NAME: dict[StepName, str] = {
    StepName.ANALYZE: "analyze",
    StepName.TRIAGE_LEAD: "triage",
    StepName.REPRO: "repro",
    StepName.FIX: "fix",
    StepName.REVIEW: "review",
}
TRIAGE_OUTPUT_ID = "triage"  # agent/out/triage.json (spec §5.3)
DOMAIN_FOR_AGENT: dict[AgentName, AnalystDomain] = {a: d for d, a in ANALYST_AGENT.items()}
_BUG_DIR_RE = re.compile(r"^B-\d+$")

G1Check = Callable[[HealConfig, RunPaths], list[str]]
# Replaceable hook so the lead can wire a different G1 mechanism (and tests a fake).
G1_CHECK: G1Check = check_service_unchanged

INSTRUCTIONS: dict[StepName, str] = {
    StepName.ANALYZE: (
        "For every cluster id in item_ids write exactly one finding (kind, spec_ref, hypotheses, and "
        "bug_key/remediation/reason as the kind requires). Read the evidence pack, not raw artifacts; use "
        "`uv run --project harness heal log|db` for queries. Write only output_path."
    ),
    StepName.TRIAGE_LEAD: (
        "Merge the analyst findings into agent/out/triage.json: exactly one disposition per cluster id in "
        "item_ids, bugs B-1..B-n (merge clusters sharing a root cause), class, severity, masked_by, ranked "
        "hypotheses. Do not invent or drop clusters. Write only output_path."
    ),
    StepName.REPRO: (
        "Write a minimal reproduction for the bug in the draft worktree (allowed_paths only, relative to "
        "url-monitor-service/), then describe it in output_path (kind, tests, signatures). Never fix the bug; "
        "never run git, cmake, ctest or ci.sh."
    ),
    StepName.FIX: (
        "Edit drafts cand-1..cand-k (base + accepted repro), one distinct strategy each; for every edited "
        "draft write <output_path>/cand-<k>.json. Leave unused drafts untouched. If no fix is possible write "
        f"<output_path>/{NO_FIX_FILE} with no_fix_reason. Never change the repro's files; never claim "
        "verification."
    ),
    StepName.REVIEW: (
        f"For every bug in item_ids write <output_path>/<bug>.md: at most {REVIEW_MAX_LINES} lines comparing "
        "its candidates (risk, what each changes, spec fit) using verify/ results. Advisory only."
    ),
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _natural_key(text: str) -> tuple[object, ...]:
    return tuple(int(p) if p.isdigit() else p for p in re.split(r"(\d+)", text))


def _ws_rel(cfg: HealConfig, path: Path) -> str:
    return cfg.paths.rel(path)


def bug_ids(run: RunPaths) -> list[str]:
    """Bugs written by the accepted triage (bugs/B-n/bug.json), in numeric order."""
    if not run.bugs.is_dir():
        return []
    ids = [d.name for d in run.bugs.iterdir() if _BUG_DIR_RE.match(d.name) and run.bug_json(d.name).is_file()]
    return sorted(ids, key=v.bug_sort_key)


def _read_task(path: Path) -> AgentTask | None:
    try:
        return read_model(path, AgentTask)
    except (OSError, ValueError):
        return None


def load_tasks(step: StepName, run: RunPaths) -> list[AgentTask]:
    """Task files currently on disk for `step`, sorted naturally by task id.
    Unreadable task files are skipped (accept reports them against the rebuilt task)."""
    if not run.agent_tasks.is_dir():
        return []
    tasks = [t for p in sorted(run.agent_tasks.glob("*.json")) if (t := _read_task(p)) is not None]
    return sorted((t for t in tasks if t.step is step), key=lambda t: _natural_key(t.task_id))


def task_output(run: RunPaths, task: AgentTask) -> Path:
    """Absolute path of a task's output (file or, for fix/review, a directory)."""
    return run.ws.root / task.output_path


def _snapshot(run: RunPaths) -> TriageSnapshot:
    if not run.clusters.is_file():
        raise StepOrderError(f"{run.clusters} missing: run `heal triage` first")
    return read_model(run.clusters, TriageSnapshot)


# ---------------------------------------------------------------------------
# build_tasks
# ---------------------------------------------------------------------------


def _task(cfg: HealConfig, run: RunPaths, step: StepName, agent: AgentName, task_id: str,
          inputs: dict[str, Path], output: Path, item_ids: list[str],
          drafts: list[Path] | None = None, allowed: list[str] | None = None) -> AgentTask:
    return AgentTask(
        task_id=task_id, step=step, agent=agent, run_id=run.run_id,
        inputs={k: _ws_rel(cfg, p) for k, p in sorted(inputs.items())},
        item_ids=item_ids, output_path=_ws_rel(cfg, output),
        draft_worktrees=[_ws_rel(cfg, d) for d in drafts or []],
        allowed_paths=list(allowed or []),
        instructions=INSTRUCTIONS[step],
    )


def _common_inputs(cfg: HealConfig, run: RunPaths) -> dict[str, Path]:
    inputs = {"clusters": run.clusters, "spec": cfg.paths.service_spec}
    if run.flake.is_file():
        inputs["flake"] = run.flake
    return inputs


def _build_analyze(run: RunPaths, cfg: HealConfig) -> list[AgentTask]:
    snap = _snapshot(run)
    tasks = []
    for domain in AnalystDomain:
        ids = sorted(c.id for c in snap.clusters if c.analyst is domain)
        if not ids:
            continue
        inputs = _common_inputs(cfg, run) | {"evidence_pack": run.pack_dir(domain)}
        tid = analyze_task_id(domain)
        tasks.append(_task(cfg, run, StepName.ANALYZE, ANALYST_AGENT[domain], tid, inputs, run.output(tid), ids))
    return tasks


def _build_triage_lead(run: RunPaths, cfg: HealConfig) -> list[AgentTask]:
    snap = _snapshot(run)
    inputs = _common_inputs(cfg, run)
    for t in load_tasks(StepName.ANALYZE, run):
        inputs[t.task_id] = run.output(t.task_id)
    ids = sorted(c.id for c in snap.clusters)
    return [_task(cfg, run, StepName.TRIAGE_LEAD, AgentName.TRIAGE_LEAD, TRIAGE_LEAD_TASK_ID, inputs,
                  run.output(TRIAGE_OUTPUT_ID), ids)]


def _build_repro(run: RunPaths, cfg: HealConfig) -> list[AgentTask]:
    tasks = []
    for bug in bug_ids(run):
        draft = run.draft_repro(bug)
        inputs = {
            "bug": run.bug_json(bug), "bug_report": run.bug_report(bug), "clusters": run.clusters,
            "evidence_pack": run.evidence_pack, "spec": cfg.paths.service_spec,
            "test_support": service_in(draft) / "tests" / "support.hpp",
        }
        tid = repro_task_id(bug)
        tasks.append(_task(cfg, run, StepName.REPRO, AgentName.REPRODUCER, tid, inputs, run.output(tid), [bug],
                           [draft], cfg.allowed_paths.repro))
    return tasks


def fix_skip_reason(run: RunPaths, bug: str) -> str | None:
    """Why `bug` gets no fix task, or None when its repro is proven (V3 PASS)."""
    if not run.repro_spec(bug).is_file():
        return f"{bug}: no accepted repro"
    path = run.repro_check(bug)
    if not path.is_file():
        return f"{bug}: repro not proven (no V3 result {run.rel(path)})"
    try:
        status = read_model(path, CheckResult).status
    except (OSError, ValueError):
        return f"{bug}: repro not proven (unreadable V3 result {run.rel(path)})"
    if status is not CheckStatus.PASS:
        return f"{bug}: repro not proven (V3 {status.value})"
    return None


def _build_fix(run: RunPaths, cfg: HealConfig) -> list[AgentTask]:
    tasks = []
    for bug in bug_ids(run):
        if fix_skip_reason(run, bug) is not None:
            continue
        inputs = {"bug": run.bug_json(bug), "bug_report": run.bug_report(bug), "repro": run.repro_spec(bug),
                  "spec": cfg.paths.service_spec}
        if run.repro_patch(bug).is_file():
            inputs["repro_patch"] = run.repro_patch(bug)
        drafts = [run.draft_cand(bug, k) for k in range(1, cfg.max_candidates + 1)]
        tid = fix_task_id(bug)
        tasks.append(_task(cfg, run, StepName.FIX, AgentName.FIXER, tid, inputs, run.fix_output(bug, 1).parent,
                           [bug], drafts, cfg.allowed_paths.fix))
    return tasks


def _build_review(run: RunPaths, cfg: HealConfig) -> list[AgentTask]:
    bugs = bug_ids(run)
    if not bugs:
        return []
    inputs: dict[str, Path] = {"spec": cfg.paths.service_spec, "verify": run.verify}
    for bug in bugs:
        inputs[f"{bug}.bug"] = run.bug_json(bug)
        inputs[f"{bug}.report"] = run.bug_report(bug)
    out_dir = run.review_output(bugs[0]).parent
    return [_task(cfg, run, StepName.REVIEW, AgentName.REVIEWER, REVIEW_TASK_ID, inputs, out_dir, bugs)]


_BUILDERS: dict[StepName, Callable[[RunPaths, HealConfig], list[AgentTask]]] = {
    StepName.ANALYZE: _build_analyze,
    StepName.TRIAGE_LEAD: _build_triage_lead,
    StepName.REPRO: _build_repro,
    StepName.FIX: _build_fix,
    StepName.REVIEW: _build_review,
}


def build_tasks(step: StepName, run: RunPaths, cfg: HealConfig) -> list[AgentTask]:
    """Write agent/tasks/*.json for `step` (ANALYZE, TRIAGE_LEAD, REPRO, FIX, REVIEW)
    from the run's files; set the state to WAITING_AGENT (DONE when there is nothing
    to do). Drafts for REPRO/FIX are created by pipeline.repro/propose before this is called."""
    if step not in _BUILDERS:
        raise HealError(f"{step.value} is not an agent step")
    tasks = sorted(_BUILDERS[step](run, cfg), key=lambda t: _natural_key(t.task_id))
    keep = {t.task_id for t in tasks}
    for old in load_tasks(step, run):
        if old.task_id not in keep:
            run.task(old.task_id).unlink()
    out: list[AgentTask] = []
    for t in tasks:
        rej = run.rejected(t.task_id)
        if rej.is_file():
            t = t.model_copy(update={"rejected_path": _ws_rel(cfg, rej)})
        write_model(run.task(t.task_id), t)
        out.append(t)
    skipped = [r for b in bug_ids(run) if (r := fix_skip_reason(run, b))] if step is StepName.FIX else []
    suffix = f"; skipped {'; '.join(skipped)}" if skipped else ""
    store = StateStore(run)
    if out:
        store.waiting_agent(step, f"{len(out)} task(s): {', '.join(t.task_id for t in out)}{suffix}")
    else:
        store.done(step, f"no tasks{suffix}")
    return out


# ---------------------------------------------------------------------------
# accept
# ---------------------------------------------------------------------------


@dataclass
class _Outcome:
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    files: dict[Path, BaseModel | str] = field(default_factory=dict)
    remove: list[Path] = field(default_factory=list)


@dataclass
class _Ctx:
    run: RunPaths
    cfg: HealConfig
    git: Git

    @cached_property
    def snapshot(self) -> TriageSnapshot:
        return _snapshot(self.run)

    @cached_property
    def clusters(self) -> dict[str, Cluster]:
        return {c.id: c for c in self.snapshot.clusters}

    @cached_property
    def flake(self) -> FlakeReport | None:
        return read_model(self.run.flake, FlakeReport) if self.run.flake.is_file() else None

    @cached_property
    def bugs(self) -> list[str]:
        return bug_ids(self.run)

    def domain_cluster_ids(self, domain: AnalystDomain) -> list[str]:
        return sorted(c.id for c in self.snapshot.clusters if c.analyst is domain)

    @cached_property
    def sections(self) -> dict[str, str]:
        spec = self.cfg.paths.service_spec
        return v.spec_sections(spec.read_text(encoding="utf-8")) if spec.is_file() else {}

    def rel(self, path: Path) -> str:
        return _ws_rel(self.cfg, path)


def _stale(path: Path, task: AgentTask, ctx: _Ctx) -> str | None:
    """A problem if `path` is older than the task file (written before the task was
    (re)issued, e.g. left over from an earlier attempt)."""
    task_file = ctx.run.task(task.task_id)
    if task_file.is_file() and path.stat().st_mtime_ns < task_file.stat().st_mtime_ns:
        return (f"output stale: {ctx.rel(path)} is older than its task file {ctx.rel(task_file)}; "
                "it predates the current task, so write it again for this task")
    return None


def _load_output(path: Path, task: AgentTask, ctx: _Ctx, out: _Outcome) -> object | None:
    """Read JSON output (missing or stale = problem) and strip claims; record problems/notes."""
    if not path.is_file():
        out.problems.append(f"output missing: {ctx.rel(path)}")
        return None
    stale = _stale(path, task, ctx)
    if stale:
        out.problems.append(stale)
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        out.problems.append(f"schema: {ctx.rel(path)} is not valid JSON ({exc.msg} at line {exc.lineno})")
        return None
    cleaned, notes = v.strip_claims(data)
    out.notes.extend(notes)
    return cleaned


def _accept_analyze(task: AgentTask, ctx: _Ctx) -> _Outcome:
    out = _Outcome()
    data = _load_output(ctx.run.output(task.task_id), task, ctx, out)
    if data is None:
        return out
    model, problems = v.validate_schema(data, AnalystOutput, task.task_id)
    out.problems.extend(problems)
    if model is None:
        return out
    expected = DOMAIN_FOR_AGENT.get(task.agent)
    if model.domain is not expected:
        out.problems.append(f"schema: domain is {model.domain.value!r}, task is for {expected.value if expected else '?'!r}")
    expected_ids = ctx.domain_cluster_ids(expected) if expected else []
    out.problems.extend(v.check_coverage([f.cluster_id for f in model.findings], expected_ids, ctx.clusters))
    for f in model.findings:
        where = f"finding {f.cluster_id}"
        fields = {"bug_key": f.bug_key, "remediation": f.remediation, "spec_ref": f.spec_ref, "reason": f.reason}
        out.problems.extend(v.check_disposition_fields(f.cluster_id, f.kind, fields, "finding", bug_field="bug_key"))
        if f.kind is DispositionKind.BUG and f.bug_class in v.SPEC_REQUIRED_CLASSES and not (f.spec_ref or "").strip():
            out.problems.append(f"disposition: {where}: bug_class '{f.bug_class.value}' requires 'spec_ref'")
        out.problems.extend(v.check_spec_ref(f.spec_ref, ctx.sections, where))
        out.problems.extend(v.check_hypotheses(f.hypotheses, where))
    out.problems.extend(v.check_flaky([(f.cluster_id, f.kind) for f in model.findings], ctx.clusters, ctx.flake, "finding"))
    return out


def _bug_report(bug: Bug, clusters: dict[str, Cluster]) -> str:
    lines = [f"# {bug.id}: {bug.title}", "",
             f"- class: {bug.bug_class.value}", f"- severity: {bug.severity.value}",
             f"- spec: {bug.spec_ref or '-'}"]
    if bug.masked_by:
        lines.append(f"- masked by: {bug.masked_by}")
    members = [clusters[c] for c in bug.clusters if c in clusters]
    total = sum(c.count for c in members)
    lines += ["", f"## Clusters ({len(members)}, {total} evidence items)", "",
              "| id | domain | source | count | signature |", "|----|--------|--------|-------|-----------|"]
    for c in members:
        sig = c.signature.replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {c.id} | {c.domain.value} | {c.source.value} | {c.count} | {sig} |")
    for c in members:
        if c.excerpts or c.locations:
            lines += ["", f"### {c.id} evidence", ""]
            lines += [f"- location: `{loc}`" for loc in c.locations[:5]]
            for ex in c.excerpts[:3]:
                lines += ["", "```", ex.rstrip(), "```"]
    lines += ["", "## Hypotheses (ranked)", ""]
    for i, h in enumerate(bug.hypotheses, 1):
        lines.append(f"{i}. {h.statement}")
        if h.evidence_refs:
            lines.append(f"   - evidence: {', '.join(h.evidence_refs)}")
        if h.suspect_locations:
            lines.append(f"   - suspect: {', '.join(h.suspect_locations)}")
    if not bug.hypotheses:
        lines.append("(none)")
    return "\n".join(lines) + "\n"


def _accept_triage_lead(task: AgentTask, ctx: _Ctx) -> _Outcome:
    out = _Outcome()
    data = _load_output(ctx.run.output(TRIAGE_OUTPUT_ID), task, ctx, out)
    if data is None:
        return out
    model, problems = v.validate_schema(data, TriageResult, "triage.json")
    out.problems.extend(problems)
    if model is None:
        return out
    out.problems.extend(v.check_coverage([d.cluster_id for d in model.dispositions], sorted(ctx.clusters), ctx.clusters))
    for d in model.dispositions:
        fields = {"bug_id": d.bug_id, "remediation": d.remediation, "spec_ref": d.spec_ref, "reason": d.reason}
        out.problems.extend(v.check_disposition_fields(d.cluster_id, d.kind, fields, "disposition"))
        out.problems.extend(v.check_spec_ref(d.spec_ref, ctx.sections, f"disposition {d.cluster_id}"))
    out.problems.extend(v.check_bugs(model.dispositions, model.bugs))
    for b in model.bugs:
        out.problems.extend(v.check_spec_ref(b.spec_ref, ctx.sections, f"bug {b.id}"))
        out.problems.extend(v.check_hypotheses(b.hypotheses, f"bug {b.id}"))
        unknown = sorted(c for c in b.clusters if c not in ctx.clusters)
        out.problems.extend(f"coverage: bug {b.id} lists unknown cluster {c}" for c in unknown)
    out.problems.extend(v.check_flaky([(d.cluster_id, d.kind) for d in model.dispositions], ctx.clusters,
                                      ctx.flake, "disposition"))
    if out.problems:
        return out
    if ctx.run.bugs.is_dir():
        out.remove.extend(sorted(d for d in ctx.run.bugs.iterdir() if d.is_dir() and _BUG_DIR_RE.match(d.name)))
    for b in sorted(model.bugs, key=lambda b: v.bug_sort_key(b.id)):
        out.files[ctx.run.bug_json(b.id)] = b
        out.files[ctx.run.bug_report(b.id)] = _bug_report(b, ctx.clusters)
    return out


def _load_bug(ctx: _Ctx, bug_id: str, out: _Outcome) -> Bug | None:
    path = ctx.run.bug_json(bug_id)
    if bug_id not in ctx.bugs or not path.is_file():
        out.problems.append(f"bug {bug_id}: {ctx.rel(path)} missing (accept triage first)")
        return None
    return read_model(path, Bug)


def _is_build_cluster(cluster: Cluster) -> bool:
    return cluster.domain is Domain.BUILD or cluster.source is Source.COMPILER


def _draft_diff(ctx: _Ctx, draft: Path) -> str:
    return ctx.git.diff(draft, base="HEAD")


def _accept_repro(task: AgentTask, ctx: _Ctx) -> _Outcome:
    out = _Outcome()
    bug_id = task.item_ids[0]
    bug = _load_bug(ctx, bug_id, out)
    data = _load_output(ctx.run.output(task.task_id), task, ctx, out)
    model: ReproOutput | None = None
    if data is not None:
        model, problems = v.validate_schema(data, ReproOutput, task.task_id)
        out.problems.extend(problems)
    draft = ctx.run.draft_repro(bug_id)
    if not draft.is_dir():
        out.problems.append(f"repro: draft worktree {ctx.rel(draft)} missing (run `heal repro`)")
        return out
    diff = _draft_diff(ctx, draft)
    files = v.diff_files(diff)
    out.problems.extend(v.check_paths(files, ctx.cfg.allowed_paths.repro, ctx.cfg.allowed_paths.read_only, bug_id))
    if model is None or bug is None:
        return out
    where = f"{bug_id} ({model.kind.value})"
    if model.bug_id != bug_id:
        out.problems.append(f"repro: bug_id is {model.bug_id!r}, task is for {bug_id}")
    out.problems.extend(v.check_gtest_names(model.tests, where))
    has_diff = bool(diff.strip())
    if model.kind is ReproKind.GTEST:
        if not has_diff:
            out.problems.append(f"repro: {where}: kind 'gtest' needs a test change in the draft, but the draft is unchanged")
        if not model.tests:
            out.problems.append(f"repro: {where}: kind 'gtest' must name the failing test(s) in 'tests'")
    elif model.kind is ReproKind.EXISTING_TEST:
        if has_diff:
            out.problems.append(f"repro: {where}: kind 'existing_test' must leave the draft unchanged")
        if not model.tests:
            out.problems.append(f"repro: {where}: kind 'existing_test' must name the existing failing test(s)")
        if bug.bug_class is not BugClass.TEST_DEFECT:
            out.problems.append(f"repro: {where}: kind 'existing_test' is only for test_defect bugs (bug is {bug.bug_class.value})")
    elif model.kind is ReproKind.COMPILE:
        if not any(_is_build_cluster(ctx.clusters[c]) for c in bug.clusters if c in ctx.clusters):
            out.problems.append(f"repro: {where}: kind 'compile' needs a build-failure cluster (domain build or "
                                f"source compiler), but none of {bug_id}'s clusters ({', '.join(bug.clusters)}) is one")
    elif model.kind is ReproKind.RUNTIME:
        sigs = {ctx.clusters[c].sig for c in bug.clusters if c in ctx.clusters}
        if not model.signatures:
            out.problems.append(f"repro: {where}: kind 'runtime' needs at least one cluster sig in 'signatures'")
        for s in model.signatures:
            if s not in sigs:
                out.problems.append(f"repro: {where}: signature {s!r} is not the sig of one of {bug_id}'s clusters")
    if out.problems:
        return out
    patch = ctx.run.repro_patch(bug_id)
    if has_diff:
        out.files[patch] = diff
    else:
        out.remove.append(patch)
    out.remove.append(ctx.run.repro_check(bug_id))  # any earlier V3 is stale
    out.files[ctx.run.repro_spec(bug_id)] = ReproSpec(
        bug_id=bug_id, kind=model.kind, tests=model.tests,
        patch_file=ctx.run.rel(patch) if has_diff else None, signatures=model.signatures,
    )
    return out


def _accept_fix(task: AgentTask, ctx: _Ctx) -> _Outcome:
    out = _Outcome()
    bug_id = task.item_ids[0]
    run, cfg = ctx.run, ctx.cfg
    _load_bug(ctx, bug_id, out)
    repro_patch = run.repro_patch(bug_id)
    repro_files = v.diff_files(repro_patch.read_text(encoding="utf-8")) if repro_patch.is_file() else []
    out_dir = run.fix_output(bug_id, 1).parent
    cands: dict[int, tuple[FixCandidateOutput, str]] = {}
    for k in range(1, cfg.max_candidates + 1):
        draft, path, name = run.draft_cand(bug_id, k), run.fix_output(bug_id, k), f"{bug_id}/cand-{k}"
        if not draft.is_dir():
            if path.is_file():
                out.problems.append(f"fix: {name}: {ctx.rel(path)} exists but there is no draft {ctx.rel(draft)}")
            continue
        diff = _draft_diff(ctx, draft)
        if not diff.strip():
            if path.is_file():
                out.problems.append(f"fix: {name}: {path.name} exists but draft {ctx.rel(draft)} has no changes")
            continue
        if not path.is_file():
            out.problems.append(f"fix: {name}: draft has changes but {ctx.rel(path)} is missing")
            continue
        data = _load_output(path, task, ctx, out)
        if data is None:
            continue
        model, problems = v.validate_schema(data, FixCandidateOutput, name)
        out.problems.extend(problems)
        if model is None:
            continue
        if model.bug_id != bug_id or model.k != k:
            out.problems.append(f"fix: {name}: output says {model.bug_id}/cand-{model.k}")
        out.problems.extend(v.check_spec_ref(model.spec_ref, ctx.sections, name))
        files = v.diff_files(diff)
        out.problems.extend(v.check_paths(files, cfg.allowed_paths.fix, cfg.allowed_paths.read_only, name))
        out.problems.extend(v.check_repro_untouched(files, repro_files, name))
        cands[k] = (model, diff)
    if out_dir.is_dir():
        for p in sorted(out_dir.glob("cand-*.json")):
            tail = p.stem.removeprefix("cand-")
            if not tail.isdigit() or not 1 <= int(tail) <= cfg.max_candidates:
                out.problems.append(f"fix: {bug_id}: {p.name} is beyond max_candidates={cfg.max_candidates}")
    no_fix_path = run.fix_no_fix(bug_id)
    no_fix: NoFixOutput | None = None
    if no_fix_path.is_file():
        data = _load_output(no_fix_path, task, ctx, out)
        if data is not None:
            no_fix, problems = v.validate_schema(data, NoFixOutput, f"{bug_id}/{NO_FIX_FILE}")
            out.problems.extend(problems)
            if no_fix is not None and no_fix.bug_id != bug_id:
                out.problems.append(f"fix: {bug_id}: {NO_FIX_FILE} names bug {no_fix.bug_id}")
    if not cands and no_fix is None and not out.problems:
        out.problems.append(f"fix: {bug_id}: no candidate (no edited draft with cand-<k>.json) and no {NO_FIX_FILE}")
    if cands and no_fix is not None:
        out.notes.append(f"{bug_id}: {NO_FIX_FILE} ignored because candidates exist")
    out.problems.extend(v.check_distinct_strategies({k: m.strategy for k, (m, _) in cands.items()}, bug_id))
    kept, dropped = v.collapse_identical({k: d for k, (_, d) in cands.items()})
    for k, into in sorted(dropped.items()):
        out.notes.append(f"{bug_id}/cand-{k} collapsed into cand-{into} (identical diff ignoring whitespace)")
    if out.problems:
        return out
    for k in range(1, cfg.max_candidates + 1):
        if k not in kept:
            out.remove += [run.fix_patch(bug_id, k), run.candidate_json(bug_id, k)]
    for k in kept:
        model, diff = cands[k]
        patch = run.fix_patch(bug_id, k)
        out.files[patch] = diff
        out.files[run.candidate_json(bug_id, k)] = Candidate(
            bug_id=bug_id, k=k, strategy=model.strategy, rationale=model.rationale, risk=model.risk,
            spec_ref=model.spec_ref, patch_file=run.rel(patch), diffstat=v.diff_stat(diff),
        )
    return out


def _accept_review(task: AgentTask, ctx: _Ctx) -> _Outcome:
    out = _Outcome()
    for bug in ctx.bugs:
        path = ctx.run.review_output(bug)
        if not path.is_file():
            out.problems.append(f"review: {ctx.rel(path)} missing")
            continue
        stale = _stale(path, task, ctx)
        if stale:
            out.problems.append(stale)
            continue
        lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if not lines:
            out.problems.append(f"review: {ctx.rel(path)} is empty")
        elif len(lines) > REVIEW_MAX_LINES:
            out.problems.append(f"review: {ctx.rel(path)} has {len(lines)} lines (max {REVIEW_MAX_LINES})")
    review_dir = task_output(ctx.run, task)
    if review_dir.is_dir():
        for p in sorted(review_dir.glob("*.md")):
            if p.stem not in ctx.bugs:
                out.problems.append(f"review: {ctx.rel(p)} is not for a bug of this run")
    return out


_ACCEPTORS: dict[StepName, Callable[[AgentTask, _Ctx], _Outcome]] = {
    StepName.ANALYZE: _accept_analyze,
    StepName.TRIAGE_LEAD: _accept_triage_lead,
    StepName.REPRO: _accept_repro,
    StepName.FIX: _accept_fix,
    StepName.REVIEW: _accept_review,
}


def _rejection_text(step: StepName, task: AgentTask, problems: list[str], notes: list[str]) -> str:
    lines = [f"# Rejected: {task.task_id}", "",
             f"`heal accept {ACCEPT_NAME[step]}` rejected the output at `{task.output_path}`.",
             "Fix every problem below, rewrite the output, and change nothing else.", "",
             "## Problems", ""]
    lines += [f"- {p}" for p in problems]
    if notes:
        lines += ["", "## Notes (not errors)", ""] + [f"- {n}" for n in notes]
    return "\n".join(lines) + "\n"


def _apply(run: RunPaths, out: _Outcome) -> list[str]:
    for p in out.remove:
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
    written = []
    for path, content in out.files.items():
        if isinstance(content, BaseModel):
            write_model(path, content)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        written.append(run.rel(path))
    return sorted(written)


ACCEPTABLE: tuple[StepStatus, ...] = (StepStatus.WAITING_AGENT, StepStatus.REJECTED)
REBUILD_HINT: dict[StepName, str] = {
    StepName.ANALYZE: "heal triage",
    StepName.TRIAGE_LEAD: "heal accept analyze",
    StepName.REPRO: "heal repro",
    StepName.FIX: "heal propose",
    StepName.REVIEW: "heal verify",
}


def _task_problems(expected: AgentTask, run: RunPaths, cfg: HealConfig) -> list[str]:
    """The on-disk task file must be exactly what the harness issues from the run's
    current data (``rejected_path`` aside); anything else was edited or is stale."""
    path = run.task(expected.task_id)
    rel = _ws_rel(cfg, path)
    if not path.is_file():
        return [f"task: {rel} is missing; rebuild the tasks with `{REBUILD_HINT[expected.step]}`"]
    disk = _read_task(path)
    if disk is None or disk.model_copy(update={"rejected_path": None}) != expected.model_copy(
            update={"rejected_path": None}):
        return [f"task: {rel} differs from the task the harness issues for the current run data "
                f"(edited or stale); task files are harness-owned, rebuild with `{REBUILD_HINT[expected.step]}`"]
    return []


def _result(step: StepName, run: RunPaths, task: AgentTask, problems: list[str], notes: list[str],
            out: _Outcome | None) -> AcceptResult:
    rejected = run.rejected(task.task_id)
    if problems or out is None:
        rejected.parent.mkdir(parents=True, exist_ok=True)
        rejected.write_text(_rejection_text(step, task, problems, notes), encoding="utf-8")
        return AcceptResult(step=step, task_id=task.task_id, ok=False, problems=problems, notes=notes,
                            written=[run.rel(rejected)])
    written = _apply(run, out)
    if rejected.exists():
        rejected.unlink()
    return AcceptResult(step=step, task_id=task.task_id, ok=True, notes=notes, written=written)


def accept(step: StepName, run: RunPaths, cfg: HealConfig, git: Git) -> list[AcceptResult]:
    """Validate every task output of `step`. On success write the derived files
    (bugs/B-n/bug.json, repro.patch + repro.json, cand-k.patch + cand-k.json, ...);
    on failure write *.rejected.md. Updates the step state (DONE or REJECTED).

    Raises StepOrderError unless the step is WAITING_AGENT or REJECTED and has tasks."""
    if step not in _ACCEPTORS:
        raise HealError(f"{step.value} is not an agent step")
    store = StateStore(run)
    status = store.status(step)
    if status not in ACCEPTABLE:
        raise StepOrderError(
            f"cannot accept {step.value}: the step is {status.value}, not waiting for agent output "
            f"(only {' or '.join(s.value for s in ACCEPTABLE)} can be accepted); "
            f"issue new tasks with `{REBUILD_HINT[step]}` first")
    on_disk = load_tasks(step, run)
    if not on_disk:
        raise StepOrderError(f"no {step.value} tasks in {run.agent_tasks}; build them first")
    expected = sorted(_BUILDERS[step](run, cfg), key=lambda t: _natural_key(t.task_id))
    g1 = G1_CHECK(cfg, run)
    g1_problems = [p for p in g1 if not v.is_note(p)]
    g1_notes = [p.removeprefix(v.NOTE_PREFIX) for p in g1 if v.is_note(p)]
    ctx = _Ctx(run, cfg, git)
    results: list[AcceptResult] = []
    for task in expected:
        task_problems = _task_problems(task, run, cfg)
        out = _ACCEPTORS[step](task, ctx)
        results.append(_result(step, run, task, g1_problems + task_problems + out.problems,
                               g1_notes + out.notes, out))
    known = {t.task_id for t in expected}
    for stray in on_disk:
        if stray.task_id not in known:
            msg = (f"task: {_ws_rel(cfg, run.task(stray.task_id))} was not issued by the harness for the current "
                   f"run data; rebuild the tasks with `{REBUILD_HINT[step]}`")
            results.append(_result(step, run, stray, [msg], [], None))
    results.sort(key=lambda r: _natural_key(r.task_id))
    failed = [r.task_id for r in results if not r.ok]
    if failed:
        store.rejected(step, f"rejected: {', '.join(failed)}")
        return results
    store.invalidate_after(step)
    store.done(step, f"accepted {len(results)} task(s)")
    if step is StepName.ANALYZE:
        build_tasks(StepName.TRIAGE_LEAD, run, cfg)
    return results
