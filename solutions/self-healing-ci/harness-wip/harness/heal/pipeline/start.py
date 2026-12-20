"""`heal start`: base branch + worktree, baseline CI, artifacts copied into the run.

OWNER: dev-infra. Public signatures below are frozen for wave 1; implement the
bodies (and add private helpers freely). Signature changes go through the lead.

The CI writes straight into RunPaths.baseline_artifacts, so its `stages.json`
(artifacts_dir.parent / "stages.json") already is RunPaths.baseline_stages; the
"copy" step only fills in stages.json if a CiRunner did not write it.
"""

from __future__ import annotations

from heal.contracts.interfaces import CiRunner, Git
from heal.contracts.models import CiOptions, StageResult, StepName
from heal.contracts.paths import RunPaths, base_branch
from heal.core import clock
from heal.core.config import HealConfig
from heal.core.errors import HealError
from heal.core.io import write_models
from heal.core.state import StateStore
from heal.infra.ci_runner import LocalCiRunner
from heal.infra.gitops import GitOps
from heal.infra.ports import PortPool
from heal.infra.sandbox import init_sandbox, sandbox_exists


def _summary(results: list[StageResult]) -> str:
    return " ".join(f"{r.stage.value}={r.status.value}" for r in results)


def _from_run(cfg: HealConfig, ref: str) -> str | None:
    """The run id when `ref` is a branch of an existing run (heal/<run-id>/...)."""
    parts = ref.split("/")
    if len(parts) < 3 or parts[0] != "heal" or parts[1] in ("", ".", "..") or not all(parts[2:]):
        return None
    return parts[1] if cfg.paths.run(parts[1]).state.is_file() else None


def _baseline_options(cfg: HealConfig, load_seconds: int | None) -> CiOptions:
    return CiOptions(
        load_seconds=load_seconds if load_seconds is not None else cfg.load_seconds_full,
        load_rps=cfg.load_rps,
        load_seed=cfg.load_seed,
    )


def start(
    cfg: HealConfig,
    from_ref: str | None = None,
    load_seconds: int | None = None,
    *,
    git: Git | None = None,
    ci: CiRunner | None = None,
) -> RunPaths:
    """Create runs/<id>/ (StateStore.create), branch heal/<id>/base at `from_ref`
    (default cfg.sandbox_main, in the SANDBOX repo; init_sandbox() first if it is missing) with a worktree at RunPaths.wt_base, run the full CI there
    (load_seconds default cfg.load_seconds_full), copy artifacts to
    RunPaths.baseline_artifacts and stages to RunPaths.baseline_stages, mark START done."""
    if git is None:
        if not sandbox_exists(cfg):
            init_sandbox(cfg)
        git = GitOps(cfg.paths.sandbox_repo, protected_branches=(cfg.sandbox_main,))
    if ci is None:
        ci = LocalCiRunner(cfg)

    run_id = clock.new_run_id()
    run = cfg.paths.run(run_id)
    if run.dir.exists():
        raise HealError(f"run {run_id} already exists: wait a second and retry")
    ref = from_ref or cfg.sandbox_main
    branch = base_branch(run_id)
    if git.branch_exists(branch):
        raise HealError(f"branch {branch} already exists in {git.repo_root}")

    store = StateStore.create(run, base_ref=ref, from_run=_from_run(cfg, ref))
    store.begin(StepName.START, note=f"baseline of {ref}")
    try:
        commit = git.rev_parse(ref)
        store.state.base_commit = commit
        # G1: sandbox main must still point here at every accept.
        store.state.sandbox_main_commit = git.rev_parse(cfg.sandbox_main)
        store.save()
        # G1: fingerprint the real service tree; every accept compares against it.
        from heal.agents.g1 import record_service_fingerprint

        record_service_fingerprint(cfg, run)
        git.create_worktree(run.wt_base, branch, commit)
        options = _baseline_options(cfg, load_seconds)
        pool = PortPool(cfg.service_port_base, cfg.fleet_port_base, cfg.port_pool_size)
        with pool.lease() as ports:
            options = options.model_copy(update={"ports": ports})
            results = ci.run(run.wt_base, run.baseline_artifacts, options)
        run.baseline_artifacts.mkdir(parents=True, exist_ok=True)
        if not run.baseline_stages.is_file():
            write_models(run.baseline_stages, results)
        store.done(StepName.START, note=_summary(results))
    except Exception as exc:
        store.failed(StepName.START, f"{type(exc).__name__}: {exc}")
        if isinstance(exc, HealError):
            raise
        raise HealError(f"heal start failed: {exc}") from exc
    return run
