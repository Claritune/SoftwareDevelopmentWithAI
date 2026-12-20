from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from heal.contracts.models import (
    STAGE_ORDER,
    CiOptions,
    RunState,
    Stage,
    StageResult,
    StageStatus,
    StepName,
    StepStatus,
)
from heal.contracts.paths import base_branch, service_in
from heal.core.errors import HealError
from heal.core.io import read_model, read_models, write_models
from heal.infra.ci_runner import LocalCiRunner
from heal.infra.gitops import GitOps
from heal.pipeline.start import start
from tests.fixtures.temp_repo import TempRepo
from tests.unit.infra.fake_tools import install, path_with

RUN_ID = "20261216-120000"  # frozen_clock
SVC_BASE, FLEET_BASE = 20300, 20800  # dev-infra test range


class FakeCi:
    def __init__(self, fail: Exception | None = None) -> None:
        self.calls: list[tuple[Path, Path, CiOptions]] = []
        self.fail = fail

    def run(self, worktree: Path, artifacts_dir: Path, options: CiOptions) -> list[StageResult]:
        self.calls.append((worktree, artifacts_dir, options))
        if self.fail:
            raise self.fail
        assert service_in(worktree).is_dir()
        artifacts_dir.mkdir(parents=True, exist_ok=True)
        results = []
        for s in STAGE_ORDER:
            (artifacts_dir / f"{s.value}.txt").write_text(f"{s.value} output\n")
            status = StageStatus.FAIL if s is Stage.TEST else StageStatus.PASS
            results.append(StageResult(stage=s, status=status, exit_code=0 if status is StageStatus.PASS else 8,
                                       log_file=f"{s.value}.txt"))
        write_models(artifacts_dir.parent / "stages.json", results)
        return results


def _cfg(temp_repo: TempRepo, **kw: object):
    return temp_repo.config(service_port_base=SVC_BASE, fleet_port_base=FLEET_BASE, port_pool_size=4, **kw)


def _state(run_dir: Path) -> RunState:
    return read_model(run_dir / "state.json", RunState)


def test_start_creates_run_branch_worktree_and_baseline(temp_repo: TempRepo, frozen_clock: None) -> None:
    cfg = _cfg(temp_repo)
    git, ci = GitOps(temp_repo.root), FakeCi()
    run = start(cfg, git=git, ci=ci)

    assert run.run_id == RUN_ID and run.dir == cfg.paths.runs / RUN_ID
    st = _state(run.dir)
    assert st.base_ref == "main" and st.base_commit == temp_repo.head()
    assert st.base_branch == base_branch(RUN_ID)
    assert st.steps[StepName.START].status is StepStatus.DONE
    assert st.steps[StepName.START].note == "build=pass lint=pass test=fail load=pass"
    assert git.branch_exists(base_branch(RUN_ID))
    assert git.rev_parse(base_branch(RUN_ID)) == temp_repo.head()
    assert (service_in(run.wt_base) / "src" / "app.cpp").is_file()

    (wt, art, opts), = ci.calls
    assert wt == run.wt_base and art == run.baseline_artifacts
    assert opts.load_seconds == cfg.load_seconds_full == 180
    assert opts.stages == list(STAGE_ORDER)
    assert opts.ports is not None
    assert SVC_BASE <= opts.ports.service < SVC_BASE + 4 and FLEET_BASE <= opts.ports.fleet < FLEET_BASE + 4
    assert (run.baseline_artifacts / "build.txt").read_text() == "build output\n"
    stages = read_models(run.baseline_stages, StageResult)
    assert [s.stage for s in stages] == list(STAGE_ORDER)


def test_start_from_ref_and_load_seconds(temp_repo: TempRepo, frozen_clock: None) -> None:
    first = temp_repo.head()
    temp_repo.write("url-monitor-service/src/new.cpp", "int n() { return 1; }\n")
    temp_repo.commit("second")
    temp_repo.git("branch", "heal/old/integration", first)
    ci = FakeCi()
    run = start(_cfg(temp_repo), from_ref="heal/old/integration", load_seconds=60,
                git=GitOps(temp_repo.root), ci=ci)
    st = _state(run.dir)
    assert st.base_ref == "heal/old/integration" and st.base_commit == first
    assert not (service_in(run.wt_base) / "src" / "new.cpp").exists()
    assert ci.calls[0][2].load_seconds == 60


def test_ci_error_marks_start_failed(temp_repo: TempRepo, frozen_clock: None) -> None:
    ci = FakeCi(fail=RuntimeError("cmake exploded"))
    with pytest.raises(HealError, match="cmake exploded"):
        start(_cfg(temp_repo), git=GitOps(temp_repo.root), ci=ci)
    st = _state(_cfg(temp_repo).paths.runs / RUN_ID)
    assert st.steps[StepName.START].status is StepStatus.FAILED
    assert "cmake exploded" in st.steps[StepName.START].note


def test_unknown_ref_fails_cleanly(temp_repo: TempRepo, frozen_clock: None) -> None:
    with pytest.raises(HealError):
        start(_cfg(temp_repo), from_ref="nope", git=GitOps(temp_repo.root), ci=FakeCi())
    st = _state(_cfg(temp_repo).paths.runs / RUN_ID)
    assert st.steps[StepName.START].status is StepStatus.FAILED
    assert st.base_commit is None


def test_same_run_id_twice_is_refused(temp_repo: TempRepo, frozen_clock: None) -> None:
    start(_cfg(temp_repo), git=GitOps(temp_repo.root), ci=FakeCi())
    with pytest.raises(HealError, match="already exists"):
        start(_cfg(temp_repo), git=GitOps(temp_repo.root), ci=FakeCi())


def test_default_git_uses_existing_sandbox(temp_repo: TempRepo, frozen_clock: None) -> None:
    run = start(_cfg(temp_repo), ci=FakeCi())
    assert temp_repo.git("rev-parse", base_branch(RUN_ID)) == temp_repo.head()
    assert _state(run.dir).steps[StepName.START].status is StepStatus.DONE


def test_default_git_initialises_missing_sandbox(tmp_path: Path, frozen_clock: None) -> None:
    # a throwaway "exercise repo" (never the real one)
    ws = tmp_path / "ex"
    (ws / "harness").mkdir(parents=True)
    (ws / "harness" / "pyproject.toml").write_text("[project]\nname='x'\n")
    (ws / "url-monitor-service" / "src").mkdir(parents=True)
    (ws / "url-monitor-service" / "src" / "app.cpp").write_text("int a;\n")

    def g(*args: str) -> None:
        subprocess.run(["git", *args], cwd=ws, check=True, capture_output=True)

    g("init", "-q", "-b", "main")
    g("-c", "user.name=t", "-c", "user.email=t@x.invalid", "-c", "commit.gpgsign=false",
      "add", "-A")
    g("-c", "user.name=t", "-c", "user.email=t@x.invalid", "-c", "commit.gpgsign=false",
      "commit", "-q", "-m", "init")
    from heal.core.config import HealConfig

    cfg = HealConfig(workspace=ws, service_port_base=SVC_BASE, fleet_port_base=FLEET_BASE, port_pool_size=4)
    run = start(cfg, ci=FakeCi())
    assert (cfg.paths.sandbox_repo / ".git").exists()
    assert (service_in(run.wt_base) / "src" / "app.cpp").read_text() == "int a;\n"


def test_start_with_local_ci_runner_and_fake_tools(
    tmp_path: Path, temp_repo: TempRepo, frozen_clock: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools = install(tmp_path / "bin")
    monkeypatch.setenv("PATH", path_with(tmp_path / "bin"))
    monkeypatch.setenv("FAKE_TOOL_LOG", str(tmp_path / "tools.jsonl"))
    cfg = _cfg(temp_repo, clang_tidy=str(tools["clang-tidy"]))
    ci = LocalCiRunner(cfg)
    ci.commands.sdk_path = lambda: None  # type: ignore[method-assign]
    run = start(cfg, load_seconds=3, git=GitOps(temp_repo.root), ci=ci)

    stages = read_models(run.baseline_stages, StageResult)
    assert [(s.stage, s.status) for s in stages] == [(s, StageStatus.PASS) for s in STAGE_ORDER]
    for name in ("build.txt", "lint.txt", "test.txt", "load.txt", "junit.xml", "service.log"):
        assert (run.baseline_artifacts / name).is_file(), name
    load_args = (run.baseline_artifacts / "load_args.json").read_text()
    assert '"--duration", "3"' in load_args and '"--service-port", "203' in load_args
    # the build dir lives in the run's own worktree
    assert (service_in(run.wt_base) / "build" / "url-monitor").is_file()


def test_start_records_sandbox_main_commit(temp_repo: TempRepo, frozen_clock: None) -> None:
    main_head = temp_repo.head()
    temp_repo.git("checkout", "-q", "-b", "feature")
    temp_repo.write("url-monitor-service/src/f.cpp", "int f;\n")
    temp_repo.commit("feature")
    run = start(_cfg(temp_repo), from_ref="feature", git=GitOps(temp_repo.root), ci=FakeCi())
    st = _state(run.dir)
    assert st.base_commit == temp_repo.head() != main_head
    assert st.sandbox_main_commit == main_head  # cfg.sandbox_main, not the base ref


def test_from_run_set_for_branch_of_existing_run(temp_repo: TempRepo, monkeypatch: pytest.MonkeyPatch) -> None:
    from heal.core import clock

    ids = iter(["20261216-100000", "20261216-110000", "20261216-120000"])
    monkeypatch.setattr(clock, "new_run_id", lambda: next(ids))
    cfg = _cfg(temp_repo)
    git = GitOps(temp_repo.root)
    first = start(cfg, git=git, ci=FakeCi())
    assert _state(first.dir).from_run is None
    temp_repo.git("branch", f"heal/{first.run_id}/integration", "main")

    second = start(cfg, from_ref=f"heal/{first.run_id}/integration", git=git, ci=FakeCi())
    assert _state(second.dir).from_run == first.run_id

    # a heal/... branch whose run does not exist here is not a predecessor
    temp_repo.git("branch", "heal/19990101-000000/integration", "main")
    third = start(cfg, from_ref="heal/19990101-000000/integration", git=git, ci=FakeCi())
    assert _state(third.dir).from_run is None


def test_start_writes_service_fingerprint(temp_repo: TempRepo, frozen_clock: None) -> None:
    import json

    run = start(_cfg(temp_repo), git=GitOps(temp_repo.root), ci=FakeCi())
    manifest = json.loads(run.service_fingerprint.read_text())
    assert sorted(manifest) == ["CMakeLists.txt", "docs/spec.md", "src/app.cpp", "tests/test_app.cpp"]
    import hashlib

    assert manifest["src/app.cpp"] == hashlib.sha256((temp_repo.service / "src" / "app.cpp").read_bytes()).hexdigest()
