from __future__ import annotations

from typer.testing import CliRunner

from heal.cli import app
from heal.contracts.paths import WorkspacePaths
from heal.core.state import StateStore

runner = CliRunner()


def test_status_without_runs(temp_repo, monkeypatch):
    monkeypatch.setenv("HEAL_WORKSPACE", str(temp_repo.workspace))
    r = runner.invoke(app, ["status"])
    assert r.exit_code == 0 and "no run, start with `heal start`" in r.output


def test_status_and_next_with_run(temp_repo, monkeypatch):
    monkeypatch.setenv("HEAL_WORKSPACE", str(temp_repo.workspace))
    StateStore.create(WorkspacePaths(temp_repo.workspace).run("20261216-120000"), "HEAD")
    r = runner.invoke(app, ["status"])
    assert r.exit_code == 0 and "run 20261216-120000" in r.output and "start" in r.output
    assert runner.invoke(app, ["next"]).output.strip() == "heal start"


def test_stubbed_command_reports_not_implemented(temp_repo, monkeypatch):
    monkeypatch.setenv("HEAL_WORKSPACE", str(temp_repo.workspace))
    StateStore.create(WorkspacePaths(temp_repo.workspace).run("20261216-120000"), "HEAD")
    r = runner.invoke(app, ["recommend"])  # dev-report, wave 2
    assert r.exit_code == 3 and "not implemented yet" in r.output


def test_heal_error_becomes_exit_1(temp_repo, monkeypatch):
    monkeypatch.setenv("HEAL_WORKSPACE", str(temp_repo.workspace))
    StateStore.create(WorkspacePaths(temp_repo.workspace).run("20261216-120000"), "HEAD")
    r = runner.invoke(app, ["log", "around", "5"])  # no service.log in this run
    assert r.exit_code == 1 and r.output.startswith("heal:")


def test_start_creates_sandbox_before_binding_git(temp_repo, monkeypatch):
    """Regression (gate 1): the CLI injects GitOps(sandbox_repo), so it must create
    the sandbox itself before calling start()."""
    import shutil

    import heal.infra.sandbox as sandbox
    import heal.pipeline.start as start_mod

    monkeypatch.setenv("HEAL_WORKSPACE", str(temp_repo.workspace))
    shutil.rmtree(temp_repo.root)
    calls: list[str] = []

    def fake_init(cfg, reset=False):
        calls.append("init")
        temp_repo.root.mkdir(parents=True)
        (temp_repo.root / ".git").mkdir()
        return temp_repo.root

    def fake_start(cfg, from_ref, load_seconds, *, git, ci):
        calls.append("start")
        assert git.repo_root == temp_repo.root
        return WorkspacePaths(temp_repo.workspace).run("R")

    monkeypatch.setattr(sandbox, "init_sandbox", fake_init)
    monkeypatch.setattr(start_mod, "start", fake_start)
    monkeypatch.setattr("heal.cli.StateStore", lambda rp: type("S", (), {"next_action": lambda self: "x"})())
    r = runner.invoke(app, ["start"])
    assert r.exit_code == 0, r.output
    assert calls == ["init", "start"]


def test_v3_failure_rejects_repro_step(temp_repo, monkeypatch):
    """Regression (gate 1 #2): a repro that passes on base must reject REPRO."""
    from heal.cli import _run_v3
    from heal.contracts.models import CheckId, CheckResult, CheckStatus, StepName, StepStatus
    import heal.pipeline.repro as repro_mod

    rp = WorkspacePaths(temp_repo.workspace).run("R")
    store = StateStore.create(rp, "main")
    store.done(StepName.REPRO)
    results = {"B-1": CheckStatus.PASS, "B-2": CheckStatus.FAIL}

    def fake_v3(run, cfg, git, ci, bug_id):
        if bug_id == "B-3":
            from heal.core.errors import HealError
            raise HealError("boom")
        return CheckResult(check=CheckId.V3, status=results[bug_id], detail=bug_id)

    monkeypatch.setattr(repro_mod, "check_v3", fake_v3)
    monkeypatch.setattr("heal.cli._ci", lambda cfg: None)
    _run_v3(rp, temp_repo.config(), None, ["repro-B-1", "repro-B-2", "repro-B-3"])
    assert StateStore(rp).status(StepName.REPRO) is StepStatus.REJECTED
    assert not rp.rejected("repro-B-1").exists()
    assert "must fail on the base" in rp.rejected("repro-B-2").read_text()
    assert "could not run" in rp.rejected("repro-B-3").read_text()
