"""Single source of truth for file locations and branch names.

FROZEN per wave: only the lead edits this file. Never build a run path by hand
elsewhere; add a property here instead (via a request to the lead).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .models import AnalystDomain, Domain, StepName

SERVICE_SUBDIR = "url-monitor-service"
RUNS_SUBDIR = "runs"
SANDBOX_SUBDIR = "sandbox"
SANDBOX_MAIN = "main"


def service_in(checkout: Path) -> Path:
    """The service directory inside any checkout (sandbox repo or one of its worktrees)."""
    return checkout / SERVICE_SUBDIR


@dataclass(frozen=True)
class WorkspacePaths:
    """Fixed locations in the workspace (exercises/cpp/self-healing-ci/)."""

    root: Path

    @property
    def service(self) -> Path:
        return self.root / SERVICE_SUBDIR

    @property
    def service_spec(self) -> Path:
        return self.service / "docs" / "spec.md"

    @property
    def fleet_script(self) -> Path:
        return self.service / "scripts" / "fake_fleet.py"

    @property
    def load_script(self) -> Path:
        return self.service / "scripts" / "generate_load.py"

    @property
    def ci_script(self) -> Path:
        return self.service / "scripts" / "ci.sh"

    @property
    def shared_deps(self) -> Path:
        """FetchContent sources already downloaded by the main checkout's build."""
        return self.service / "build" / "_deps"

    @property
    def sandbox(self) -> Path:
        return self.root / SANDBOX_SUBDIR

    @property
    def sandbox_repo(self) -> Path:
        """Standalone git repo emulating the real one: <repo>/url-monitor-service/...

        Created by `heal sandbox init` from the tracked files of the real service.
        Every heal branch and worktree belongs to this repo; the exercise repo is
        only read (G1). Its `main` branch is never modified by the harness.
        """
        return self.sandbox / "repo"

    @property
    def harness(self) -> Path:
        return self.root / "harness"

    @property
    def agent_definitions(self) -> Path:
        return self.harness / "heal" / "agents" / "definitions"

    @property
    def runs(self) -> Path:
        return self.root / RUNS_SUBDIR

    @property
    def claude_dir(self) -> Path:
        return self.root / ".claude"

    @property
    def claude_md(self) -> Path:
        return self.root / "CLAUDE.md"

    def run(self, run_id: str) -> "RunPaths":
        return RunPaths(self, run_id)

    def rel(self, path: Path) -> str:
        """Workspace-relative POSIX path (used in task files and reports)."""
        return path.resolve().relative_to(self.root.resolve()).as_posix()


@dataclass(frozen=True)
class RunPaths:
    """Everything under runs/<run_id>/ (spec §8)."""

    ws: WorkspacePaths
    run_id: str

    # -- root -----------------------------------------------------------------
    @property
    def dir(self) -> Path:
        return self.ws.runs / self.run_id

    @property
    def state(self) -> Path:
        return self.dir / "state.json"

    def rel(self, path: Path) -> str:
        """Run-relative POSIX path (used inside run artifacts)."""
        return path.resolve().relative_to(self.dir.resolve()).as_posix()

    # -- baseline ---------------------------------------------------------------
    @property
    def baseline(self) -> Path:
        return self.dir / "baseline"

    @property
    def baseline_artifacts(self) -> Path:
        return self.baseline / "ci-artifacts"

    @property
    def baseline_stages(self) -> Path:
        return self.baseline / "stages.json"

    @property
    def service_fingerprint(self) -> Path:
        """sha256 manifest of the real service tree, recorded at heal start (G1)."""
        return self.baseline / "service-fingerprint.json"

    # -- triage -----------------------------------------------------------------
    @property
    def triage(self) -> Path:
        return self.dir / "triage"

    @property
    def evidence(self) -> Path:
        return self.triage / "evidence.jsonl"

    @property
    def clusters(self) -> Path:
        return self.triage / "clusters.json"

    @property
    def filtered(self) -> Path:
        return self.triage / "filtered.json"

    @property
    def flake(self) -> Path:
        return self.triage / "flake.json"

    @property
    def evidence_pack(self) -> Path:
        return self.triage / "evidence-pack"

    def pack_dir(self, analyst: AnalystDomain) -> Path:
        return self.evidence_pack / analyst.value

    def pack_file(self, analyst: AnalystDomain, cluster_id: str) -> Path:
        return self.pack_dir(analyst) / f"{cluster_id}.md"

    # -- agent hand-off ------------------------------------------------------------
    @property
    def agent(self) -> Path:
        return self.dir / "agent"

    @property
    def agent_tasks(self) -> Path:
        return self.agent / "tasks"

    @property
    def agent_out(self) -> Path:
        return self.agent / "out"

    def task(self, task_id: str) -> Path:
        return self.agent_tasks / f"{task_id}.json"

    def output(self, task_id: str) -> Path:
        """Default JSON output of a task (fix tasks use fix_output instead)."""
        return self.agent_out / f"{task_id}.json"

    def rejected(self, task_id: str) -> Path:
        return self.agent_out / f"{task_id}.rejected.md"

    def fix_output(self, bug_id: str, k: int) -> Path:
        return self.agent_out / f"fix-{bug_id}" / f"cand-{k}.json"

    def fix_no_fix(self, bug_id: str) -> Path:
        """The fixer's explicit no_fix_reason for a bug."""
        return self.agent_out / f"fix-{bug_id}" / "no-fix.json"

    def review_output(self, bug_id: str) -> Path:
        return self.agent_out / "review" / f"{bug_id}.md"

    # -- drafts (agent-edited worktrees) -----------------------------------------
    @property
    def drafts(self) -> Path:
        return self.dir / "drafts"

    def draft_repro(self, bug_id: str) -> Path:
        return self.drafts / bug_id / "repro"

    def draft_cand(self, bug_id: str, k: int) -> Path:
        return self.drafts / bug_id / f"cand-{k}"

    # -- bugs -------------------------------------------------------------------------
    @property
    def bugs(self) -> Path:
        return self.dir / "bugs"

    def bug_dir(self, bug_id: str) -> Path:
        return self.bugs / bug_id

    def bug_json(self, bug_id: str) -> Path:
        return self.bug_dir(bug_id) / "bug.json"

    def bug_report(self, bug_id: str) -> Path:
        return self.bug_dir(bug_id) / "report.md"

    def repro_spec(self, bug_id: str) -> Path:
        return self.bug_dir(bug_id) / "repro.json"

    def repro_patch(self, bug_id: str) -> Path:
        return self.bug_dir(bug_id) / "repro.patch"

    def repro_check(self, bug_id: str) -> Path:
        """V3 result for the bug's shared repro."""
        return self.bug_dir(bug_id) / "v3.json"

    def candidate_json(self, bug_id: str, k: int) -> Path:
        return self.bug_dir(bug_id) / f"cand-{k}.json"

    def fix_patch(self, bug_id: str, k: int) -> Path:
        return self.bug_dir(bug_id) / f"cand-{k}.patch"

    # -- verify -----------------------------------------------------------------------
    @property
    def verify(self) -> Path:
        return self.dir / "verify"

    def verify_dir(self, bug_id: str, k: int) -> Path:
        return self.verify / bug_id / f"cand-{k}"

    def verify_result(self, bug_id: str, k: int) -> Path:
        return self.verify_dir(bug_id, k) / "result.json"

    def verify_logs(self, bug_id: str, k: int) -> Path:
        return self.verify_dir(bug_id, k) / "logs"

    def verify_diff(self, bug_id: str, k: int) -> Path:
        return self.verify_dir(bug_id, k) / "diff.patch"

    def verify_diffstat(self, bug_id: str, k: int) -> Path:
        return self.verify_dir(bug_id, k) / "diffstat.txt"

    # -- recommend / report --------------------------------------------------------------
    @property
    def recommend(self) -> Path:
        return self.dir / "recommend"

    @property
    def trial(self) -> Path:
        return self.recommend / "trial.json"

    @property
    def report(self) -> Path:
        return self.dir / "REPORT.md"

    @property
    def selection(self) -> Path:
        return self.dir / "selection.yaml"

    # -- integration -------------------------------------------------------------------
    @property
    def integration(self) -> Path:
        return self.dir / "integration"

    @property
    def integration_artifacts(self) -> Path:
        return self.integration / "ci-artifacts"

    @property
    def integration_stages(self) -> Path:
        return self.integration / "stages.json"

    @property
    def integration_triage(self) -> Path:
        return self.integration / "triage"

    @property
    def integration_outcome(self) -> Path:
        return self.integration / "outcome.json"

    @property
    def integration_report(self) -> Path:
        return self.integration / "REPORT.md"

    # -- worktrees (harness-owned) -----------------------------------------------------
    @property
    def worktrees(self) -> Path:
        return self.dir / "worktrees"

    @property
    def wt_base(self) -> Path:
        return self.worktrees / "base"

    def wt_candidate(self, bug_id: str, k: int) -> Path:
        return self.worktrees / f"{bug_id}-cand-{k}"

    def wt_repro_check(self, bug_id: str) -> Path:
        return self.worktrees / f"{bug_id}-repro"

    @property
    def wt_trial(self) -> Path:
        return self.worktrees / "trial"

    @property
    def wt_integration(self) -> Path:
        return self.worktrees / "integration"


# ---------------------------------------------------------------------------
# Branch names (spec §5.1, §5.5, §5.7)
# ---------------------------------------------------------------------------


def base_branch(run_id: str) -> str:
    return f"heal/{run_id}/base"


def repro_branch(run_id: str, bug_id: str) -> str:
    return f"heal/{run_id}/{bug_id}/repro"


def candidate_branch(run_id: str, bug_id: str, k: int) -> str:
    return f"heal/{run_id}/{bug_id}/cand-{k}"


def trial_branch(run_id: str) -> str:
    return f"heal/{run_id}/trial"


def integration_branch(run_id: str) -> str:
    return f"heal/{run_id}/integration"


def candidate_ref(bug_id: str, k: int) -> str:
    """Human-facing id used in reports and Recommendation: 'B-1/cand-2'."""
    return f"{bug_id}/cand-{k}"


def analyze_task_id(analyst: AnalystDomain) -> str:
    return f"analyze-{analyst.value}"


TRIAGE_LEAD_TASK_ID = "triage-lead"
REVIEW_TASK_ID = "review"


def repro_task_id(bug_id: str) -> str:
    return f"repro-{bug_id}"


def fix_task_id(bug_id: str) -> str:
    return f"fix-{bug_id}"


def domain_label(domain: Domain) -> str:
    return domain.value


STEP_FOR_TASK_PREFIX: dict[str, StepName] = {
    "analyze-": StepName.ANALYZE,
    "triage-lead": StepName.TRIAGE_LEAD,
    "repro-": StepName.REPRO,
    "fix-": StepName.FIX,
    "review": StepName.REVIEW,
}
