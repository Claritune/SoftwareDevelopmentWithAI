"""`heal` command line. OWNER: lead. The only module that prints."""

from __future__ import annotations

import sys
from collections.abc import Callable
from functools import wraps
from pathlib import Path
from typing import Annotated, Any, TypeVar

import typer

from heal.contracts.models import STEP_ORDER, StepName
from heal.core.config import HealConfig, load_config
from heal.core.errors import HealError
from heal.core.state import StateStore, list_runs, resolve_run

app = typer.Typer(no_args_is_help=True, add_completion=False, help="Self-healing CI harness.")
log_app = typer.Typer(no_args_is_help=True, help="Read-only queries over a run's service.log.")
db_app = typer.Typer(no_args_is_help=True, help="Read-only queries over a run's url_monitor.db.")
agents_app = typer.Typer(no_args_is_help=True, help="Agent host files.")
sandbox_app = typer.Typer(no_args_is_help=True, help="The standalone repo that emulates the real one.")
app.add_typer(log_app, name="log")
app.add_typer(db_app, name="db")
app.add_typer(agents_app, name="agents")
app.add_typer(sandbox_app, name="sandbox")

F = TypeVar("F", bound=Callable[..., Any])

RunOpt = Annotated[str | None, typer.Option("--run", help="Run id (default: latest).")]

ACCEPT_STEPS: dict[str, StepName] = {
    "analyze": StepName.ANALYZE,
    "triage": StepName.TRIAGE_LEAD,
    "repro": StepName.REPRO,
    "fix": StepName.FIX,
    "review": StepName.REVIEW,
}


def handled(fn: F) -> F:
    """Turn HealError into a clean message and exit code."""

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except HealError as exc:
            typer.secho(f"heal: {exc}", fg=typer.colors.RED, err=True)
            for p in getattr(exc, "problems", []) or []:
                typer.echo(f"  - {p}", err=True)
            raise typer.Exit(exc.exit_code) from None

    return wrapper  # type: ignore[return-value]


def _cfg() -> HealConfig:
    return load_config()


def _git(cfg: HealConfig) -> Any:
    """Git bound to the sandbox repo (never the exercise repo)."""
    from heal.infra.gitops import GitOps

    return GitOps(cfg.paths.sandbox_repo, protected_branches=(cfg.sandbox_main,))


def _ci(cfg: HealConfig) -> Any:
    from heal.infra.ci_runner import LocalCiRunner

    return LocalCiRunner(cfg)


# ---------------------------------------------------------------------------
# status / next
# ---------------------------------------------------------------------------


@app.command()
@handled
def status(run: RunOpt = None) -> None:
    """Show the run's steps and the next action."""
    cfg = _cfg()
    if not list_runs(cfg.paths) and run is None:
        typer.echo("no run, start with `heal start`")
        return
    rp = resolve_run(cfg.paths, run)
    store = StateStore(rp)
    st = store.state
    typer.echo(f"run {st.run_id}  base {st.base_ref} ({st.base_branch})" + (f"  from {st.from_run}" if st.from_run else ""))
    for step in STEP_ORDER:
        s = st.steps[step]
        note = f"  {s.note}" if s.note else ""
        typer.echo(f"  {step.value:<12} {s.status.value:<14}{note}")
    typer.echo(f"next: {store.next_action()}")


@app.command("next")
@handled
def next_(run: RunOpt = None) -> None:
    """Print exactly what to run next."""
    cfg = _cfg()
    if not list_runs(cfg.paths) and run is None:
        typer.echo("heal start")
        return
    rp = resolve_run(cfg.paths, run)
    from heal.agents.runners.claude_code import pending_dispatches

    dispatches = pending_dispatches(rp)
    if dispatches:
        for d in dispatches:
            typer.echo(d.message)
        return
    typer.echo(StateStore(rp).next_action())


# ---------------------------------------------------------------------------
# pipeline steps
# ---------------------------------------------------------------------------


@app.command()
@handled
def start(
    from_ref: Annotated[str | None, typer.Option("--from", help="Git ref to start from (default HEAD).")] = None,
    load_seconds: Annotated[int | None, typer.Option(help="Load stage duration (default 180).")] = None,
) -> None:
    """Create a run: base branch + worktree, baseline CI."""
    from heal.infra.sandbox import init_sandbox, sandbox_exists
    from heal.pipeline.start import start as do_start

    cfg = _cfg()
    if not sandbox_exists(cfg):
        typer.echo(f"creating sandbox repo: {init_sandbox(cfg)}")
    rp = do_start(cfg, from_ref, load_seconds, git=_git(cfg), ci=_ci(cfg))
    typer.echo(f"run {rp.run_id} started; next: {StateStore(rp).next_action()}")


@app.command()
@handled
def triage(run: RunOpt = None) -> None:
    """Parse, detect, cluster, flake-check; write analyst tasks."""
    from heal.pipeline.triage import triage as do_triage

    cfg = _cfg()
    rp = resolve_run(cfg.paths, run)
    snap = do_triage(cfg, rp)
    typer.echo(f"{len(snap.clusters)} clusters from {snap.evidence_count} evidence items")
    if snap.unobserved_stages:
        typer.echo("unobserved stages: " + ", ".join(s.value for s in snap.unobserved_stages))
    typer.echo(f"next: {StateStore(rp).next_action()}")


@app.command()
@handled
def accept(step: Annotated[str, typer.Argument(help="analyze | triage | repro | fix | review")], run: RunOpt = None) -> None:
    """Validate agent output for a step and write the derived files."""
    from heal.agents.gateway import accept as do_accept

    if step not in ACCEPT_STEPS:
        raise typer.BadParameter(f"step must be one of: {', '.join(ACCEPT_STEPS)}")
    cfg = _cfg()
    rp = resolve_run(cfg.paths, run)
    git = _git(cfg)
    results = do_accept(ACCEPT_STEPS[step], rp, cfg, git)
    if step == "repro" and all(r.ok for r in results):
        _run_v3(rp, cfg, git, [r.task_id for r in results])
    for r in results:
        typer.echo(f"{r.task_id}: {'accepted' if r.ok else 'REJECTED'}")
        for p in r.problems:
            typer.echo(f"  - {p}")
        for note in r.notes:
            typer.echo(f"  note: {note}")
    typer.echo(f"next: {StateStore(rp).next_action()}")
    if not all(r.ok for r in results):
        raise typer.Exit(2)


def _run_v3(rp: Any, cfg: HealConfig, git: Any, task_ids: list[str]) -> None:
    """V3 gate (spec §5.4): every accepted repro must FAIL on base before any fix work.

    A repro that passes on base, or a V3 check that errors, rejects the REPRO step with
    a rejected file for that task, so the reproducer is re-prompted and no fix task is
    built for it."""
    from heal.contracts.models import CheckStatus
    from heal.pipeline.repro import check_v3

    ci = _ci(cfg)
    failures: list[str] = []
    for task_id in task_ids:
        bug_id = task_id.removeprefix("repro-")
        try:
            res = check_v3(rp, cfg, git, ci, bug_id)
            status, detail = res.status, res.detail
        except HealError as exc:
            status, detail = None, f"V3 could not run: {exc}"
        typer.echo(f"{bug_id}: V3 {status.value if status else 'error'} {detail}")
        if status is not CheckStatus.PASS:
            failures.append(bug_id)
            rp.rejected(task_id).parent.mkdir(parents=True, exist_ok=True)
            rp.rejected(task_id).write_text(
                f"# {task_id} rejected by V3\n\n- The reproduction must fail on the base commit "
                f"before the fix. Result: {detail}\n", encoding="utf-8")
    if failures:
        StateStore(rp).rejected(StepName.REPRO, "V3 failed for " + ", ".join(failures))


@app.command()
@handled
def repro(run: RunOpt = None) -> None:
    """Create reproduction drafts and reproducer tasks."""
    from heal.agents.gateway import build_tasks
    from heal.pipeline.repro import prepare

    cfg = _cfg()
    rp = resolve_run(cfg.paths, run)
    prepare(rp, cfg, _git(cfg))
    for t in build_tasks(StepName.REPRO, rp, cfg):
        typer.echo(f"task {t.task_id} -> {t.agent.value}")


@app.command()
@handled
def propose(run: RunOpt = None) -> None:
    """Create candidate drafts and fixer tasks."""
    from heal.agents.gateway import build_tasks
    from heal.pipeline.propose import prepare

    cfg = _cfg()
    rp = resolve_run(cfg.paths, run)
    prepare(rp, cfg, _git(cfg))
    for t in build_tasks(StepName.FIX, rp, cfg):
        typer.echo(f"task {t.task_id} -> {t.agent.value}")


@app.command()
@handled
def verify(run: RunOpt = None) -> None:
    """Run checks V1–V8 for every candidate."""
    from heal.pipeline.verify import verify_all

    cfg = _cfg()
    rp = resolve_run(cfg.paths, run)
    for r in verify_all(rp, cfg, _git(cfg), _ci(cfg)):
        typer.echo(f"{r.bug_id}/cand-{r.k}: {'VERIFIED' if r.verified else 'not verified'}")
    from heal.agents.gateway import build_tasks

    for t in build_tasks(StepName.REVIEW, rp, cfg):  # advisory reviewer runs on the verified results
        typer.echo(f"task {t.task_id} -> {t.agent.value}")


@app.command()
@handled
def recommend(run: RunOpt = None) -> None:
    """Pick per bug, trial-merge, write REPORT.md and selection.yaml."""
    from heal.pipeline.recommend import recommend as do_recommend

    cfg = _cfg()
    rp = resolve_run(cfg.paths, run)
    rec = do_recommend(rp, cfg, _git(cfg), _ci(cfg))
    for bug, pick in rec.picks.items():
        typer.echo(f"{bug}: {pick}")
    typer.echo(f"report: {rp.report}\nedit {rp.selection}, then `heal integrate`")


@app.command()
@handled
def integrate(
    cont: Annotated[bool, typer.Option("--continue", help="Resume after resolving a merge conflict.")] = False,
    run: RunOpt = None,
) -> None:
    """Merge the selection into an integration branch and re-run CI."""
    from heal.pipeline.integrate import integrate as do_integrate

    cfg = _cfg()
    rp = resolve_run(cfg.paths, run)
    out = do_integrate(rp, cfg, _git(cfg), _ci(cfg), resume=cont)
    if out.paused_on:
        typer.echo(f"paused: merge conflict on {out.paused_on}")
        raise typer.Exit(4)
    typer.echo(f"{'GREEN' if out.green else 'RED'}: {rp.integration_report}")
    if out.next_command:
        typer.echo(f"next: {out.next_command}")


# ---------------------------------------------------------------------------
# agent query tools (read-only)
# ---------------------------------------------------------------------------


def _artifact(cfg: HealConfig, run: str | None, name: str, integration: bool) -> Path:
    rp = resolve_run(cfg.paths, run)
    base = rp.integration_artifacts if integration else rp.baseline_artifacts
    return base / name


@log_app.command("grep")
@handled
def log_grep(
    event: Annotated[str | None, typer.Option()] = None,
    monitor: Annotated[str | None, typer.Option()] = None,
    level: Annotated[str | None, typer.Option()] = None,
    contains: Annotated[str | None, typer.Option()] = None,
    limit: Annotated[int, typer.Option()] = 50,
    integration: Annotated[bool, typer.Option(help="Query the integration run's log.")] = False,
    run: RunOpt = None,
) -> None:
    """Matching log events, line-numbered."""
    from heal.evidence.logq import grep

    cfg = _cfg()
    typer.echo(grep(_artifact(cfg, run, "service.log", integration), event=event, monitor=monitor,
                    level=level, contains=contains, limit=limit))


@log_app.command("around")
@handled
def log_around(
    line: Annotated[int, typer.Argument()],
    context: Annotated[int, typer.Option()] = 5,
    integration: Annotated[bool, typer.Option()] = False,
    run: RunOpt = None,
) -> None:
    """Log lines around a line number."""
    from heal.evidence.logq import around

    cfg = _cfg()
    typer.echo(around(_artifact(cfg, run, "service.log", integration), line, context))


@db_app.command("query")
@handled
def db_query(
    sql: Annotated[str, typer.Argument(help="One SELECT/WITH statement.")],
    limit: Annotated[int, typer.Option()] = 200,
    integration: Annotated[bool, typer.Option()] = False,
    run: RunOpt = None,
) -> None:
    """Read-only SQL over the run's url_monitor.db."""
    from heal.evidence.logq import db_query as q

    cfg = _cfg()
    typer.echo(q(_artifact(cfg, run, "url_monitor.db", integration), sql, limit))


@sandbox_app.command("init")
@handled
def sandbox_init(reset: Annotated[bool, typer.Option(help="Delete and re-import the sandbox.")] = False) -> None:
    """Import the service's tracked files into sandbox/repo (branch main)."""
    from heal.infra.sandbox import init_sandbox

    path = init_sandbox(_cfg(), reset=reset)
    typer.echo(f"sandbox ready: {path}")


@agents_app.command("sync")
@handled
def agents_sync(target: Annotated[str, typer.Option()] = "claude") -> None:
    """Generate host files (.claude/agents|commands, CLAUDE.md section)."""
    from heal.agents.sync import sync

    for p in sync(_cfg(), target):
        typer.echo(str(p))


def main() -> None:  # pragma: no cover
    app(prog_name="heal")


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
