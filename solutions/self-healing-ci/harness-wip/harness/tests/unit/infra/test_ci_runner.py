from __future__ import annotations

import json
from pathlib import Path

import pytest

from heal.contracts.interfaces import CiRunner
from heal.contracts.models import CiOptions, PortPair, Stage, StageResult, StageStatus
from heal.core.io import read_models
from heal.infra.ci_runner import CiCommands, LocalCiRunner, lint_files, rewrite_seed_text
from tests.fixtures.temp_repo import TempRepo
from tests.unit.infra.fake_tools import install, path_with

SVC = "url-monitor-service"


@pytest.fixture
def env(tmp_path: Path, temp_repo: TempRepo, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    tools = install(tmp_path / "bin")
    log = tmp_path / "tools.jsonl"
    monkeypatch.setenv("PATH", path_with(tmp_path / "bin"))
    monkeypatch.setenv("FAKE_TOOL_LOG", str(log))
    temp_repo.write(f"{SVC}/src/util.cpp", "int util() { return 0; }\n")
    temp_repo.write(f"{SVC}/src/sub/deep.cpp", "int deep() { return 0; }\n")
    temp_repo.write(f"{SVC}/src/header.hpp", "#pragma once\n")
    return {"tidy": tools["clang-tidy"], "log": log, "wt": temp_repo.root, "svc": temp_repo.repo_service}


def _runner(temp_repo: TempRepo, env: dict[str, Path], sdk: str | None = None) -> LocalCiRunner:
    runner = LocalCiRunner(temp_repo.config(clang_tidy=str(env["tidy"]), build_jobs=3, test_timeout_s=7))
    runner.commands.sdk_path = lambda: sdk  # type: ignore[method-assign]
    return runner


def _calls(env: dict[str, Path], tool: str) -> list[list[str]]:
    lines = env["log"].read_text().splitlines() if env["log"].exists() else []
    return [rec["args"] for rec in map(json.loads, lines) if rec["tool"] == tool]


def _by_stage(results: list[StageResult]) -> dict[Stage, StageResult]:
    return {r.stage: r for r in results}


def test_is_ci_runner(temp_repo: TempRepo) -> None:
    assert isinstance(LocalCiRunner(temp_repo.config()), CiRunner)


def test_all_stages_pass(tmp_path: Path, temp_repo: TempRepo, env: dict[str, Path]) -> None:
    art = tmp_path / "run" / "baseline" / "ci-artifacts"
    opts = CiOptions(load_seconds=5, load_rps=2.0, load_seed=7, ports=PortPair(service=20001, fleet=20901))
    results = _runner(temp_repo, env).run(env["wt"], art, opts)

    assert [r.stage for r in results] == [Stage.BUILD, Stage.LINT, Stage.TEST, Stage.LOAD]
    assert all(r.status is StageStatus.PASS and r.exit_code == 0 for r in results)
    assert [r.log_file for r in results] == ["build.txt", "lint.txt", "test.txt", "load.txt"]
    for name in ("build.txt", "lint.txt", "test.txt", "load.txt", "junit.xml", "service.log"):
        assert (art / name).is_file(), name
    assert read_models(art.parent / "stages.json", StageResult) == results

    build_dir = (env["svc"] / "build").resolve()
    cmake = _calls(env, "cmake")
    assert cmake[0][:5] == ["-S", ".", "-B", str(build_dir), "-DCMAKE_BUILD_TYPE=Debug"]
    assert cmake[1] == ["--build", str(build_dir), "--target", "url-monitor", "--parallel", "3"]
    assert cmake[2] == ["--build", str(build_dir), "--target", "url_monitor_tests", "--parallel", "3"]
    assert _calls(env, "ctest") == [[
        "--test-dir", str(build_dir), "--timeout", "7", "--output-on-failure",
        "--output-junit", str(art.resolve() / "junit.xml"),
    ]]
    load = json.loads((art / "load_args.json").read_text())
    assert load == [
        "run", "--frozen", "python", "scripts/generate_load.py",
        "--out-dir", str(art.resolve()), "--service-binary", str(build_dir / "url-monitor"),
        "--duration", "5", "--rps", "2", "--seed", "7",
        "--service-port", "20001", "--fleet-port", "20901",
    ]
    # every command ran in the worktree's service dir
    cwds = {json.loads(line)["cwd"] for line in env["log"].read_text().splitlines()}
    assert cwds == {str(env["svc"].resolve())}
    assert "LLVM version 99.0.0" in (art / "lint.txt").read_text()


def test_keeps_going_after_build_failure(tmp_path: Path, temp_repo: TempRepo, env: dict[str, Path]) -> None:
    temp_repo.write(f"{SVC}/src/app.cpp", "BROKEN\n")
    # a stale binary from an earlier run must not survive
    (env["svc"] / "build").mkdir()
    (env["svc"] / "build" / "url-monitor").write_text("stale")
    art = tmp_path / "out" / "ci-artifacts"
    results = _by_stage(_runner(temp_repo, env).run(env["wt"], art, CiOptions(load_seconds=1)))

    assert results[Stage.BUILD].status is StageStatus.FAIL and results[Stage.BUILD].exit_code == 2
    assert "error: broken code" in (art / "build.txt").read_text()
    assert not (env["svc"] / "build" / "url-monitor").exists()
    # later stages still ran
    assert results[Stage.LINT].status is StageStatus.PASS
    assert results[Stage.TEST].status is StageStatus.PASS
    assert results[Stage.LOAD].status is StageStatus.FAIL  # no service binary
    assert len(_calls(env, "uv")) == 1
    assert "--service-port" not in json.loads((art / "load_args.json").read_text())


def test_test_build_failure_still_runs_ctest(tmp_path: Path, temp_repo: TempRepo, env: dict[str, Path]) -> None:
    temp_repo.write(f"{SVC}/tests/test_app.cpp", "BROKEN\n")
    (env["svc"] / "build").mkdir()
    (env["svc"] / "build" / "url_monitor_tests").write_text("stale")
    art = tmp_path / "a" / "ci-artifacts"
    opts = CiOptions(stages=[Stage.BUILD, Stage.TEST])
    results = _by_stage(_runner(temp_repo, env).run(env["wt"], art, opts))

    assert results[Stage.TEST].status is StageStatus.FAIL
    assert results[Stage.TEST].exit_code == 8  # ctest's code (last failing command), as ci.sh
    text = (art / "test.txt").read_text()
    assert text.index("--- build tests") < text.index("error: broken code") < text.index("--- run tests")
    assert "url_monitor_tests_NOT_BUILT" in text
    assert "NOT_BUILT" in (art / "junit.xml").read_text()
    assert results[Stage.LINT].status is StageStatus.SKIPPED and results[Stage.LINT].exit_code is None
    assert results[Stage.LOAD].status is StageStatus.SKIPPED and results[Stage.LOAD].log_file is None
    assert not (art / "lint.txt").exists()
    assert _calls(env, "clang-tidy") == [] and _calls(env, "uv") == []


def test_failing_test_and_lint(tmp_path: Path, temp_repo: TempRepo, env: dict[str, Path]) -> None:
    temp_repo.write(f"{SVC}/tests/test_app.cpp", "FAILTEST\n")
    temp_repo.write(f"{SVC}/src/util.cpp", "LINTBAD\n")
    art = tmp_path / "b" / "ci-artifacts"
    results = _by_stage(_runner(temp_repo, env, sdk="/fake/sdk").run(env["wt"], art, CiOptions(load_seconds=1)))
    assert results[Stage.BUILD].status is StageStatus.PASS
    assert results[Stage.LINT].status is StageStatus.FAIL
    assert results[Stage.TEST].status is StageStatus.FAIL
    assert results[Stage.LOAD].status is StageStatus.PASS
    tidy_args = [a for a in _calls(env, "clang-tidy") if a != ["--version"]]
    assert tidy_args == [[
        "-p", str((env["svc"] / "build").resolve()), "--quiet",
        "--extra-arg=-isysroot", "--extra-arg=/fake/sdk",
        "src/app.cpp", "src/sub/deep.cpp", "src/util.cpp",
    ]]
    assert "src/util.cpp:1:1: error: bad [misc-bad]" in (art / "lint.txt").read_text()


def test_lint_on_file_list_passes_only_those(tmp_path: Path, temp_repo: TempRepo, env: dict[str, Path]) -> None:
    temp_repo.write(f"{SVC}/src/app.cpp", "LINTBAD\n" + "int add(int a, int b) { return a + b; }\n")
    art = tmp_path / "c" / "ci-artifacts"
    opts = CiOptions(stages=[Stage.BUILD, Stage.LINT], lint_files=["src/util.cpp", "src/sub/deep.cpp"])
    results = _by_stage(_runner(temp_repo, env).run(env["wt"], art, opts))
    assert results[Stage.LINT].status is StageStatus.PASS  # app.cpp (bad) was not linted
    tidy_args = [a for a in _calls(env, "clang-tidy") if a != ["--version"]]
    assert tidy_args == [["-p", str((env["svc"] / "build").resolve()), "--quiet", "src/sub/deep.cpp", "src/util.cpp"]]


def test_lint_without_configure_fails_like_ci_sh(tmp_path: Path, temp_repo: TempRepo, env: dict[str, Path]) -> None:
    art = tmp_path / "d" / "ci-artifacts"
    results = _by_stage(_runner(temp_repo, env).run(env["wt"], art, CiOptions(stages=[Stage.LINT])))
    assert results[Stage.LINT].exit_code == 2
    assert "compile_commands.json missing" in (art / "lint.txt").read_text()


def test_lint_without_clang_tidy(tmp_path: Path, temp_repo: TempRepo, env: dict[str, Path]) -> None:
    runner = _runner(temp_repo, env)
    runner.commands.find_clang_tidy = lambda: None  # type: ignore[method-assign]
    art = tmp_path / "e" / "ci-artifacts"
    results = _by_stage(runner.run(env["wt"], art, CiOptions(stages=[Stage.BUILD, Stage.LINT])))
    assert results[Stage.LINT].exit_code == 127
    assert "clang-tidy not found" in (art / "lint.txt").read_text()


def test_fetchcontent_dirs_only_when_present(tmp_path: Path, temp_repo: TempRepo, env: dict[str, Path]) -> None:
    cfg = temp_repo.config()
    (cfg.paths.shared_deps / "json-src").mkdir(parents=True)
    (cfg.paths.shared_deps / "googletest-src").mkdir(parents=True)
    assert CiCommands(cfg).fetchcontent_args() == [
        f"-DFETCHCONTENT_SOURCE_DIR_JSON={cfg.paths.shared_deps / 'json-src'}",
        f"-DFETCHCONTENT_SOURCE_DIR_GOOGLETEST={cfg.paths.shared_deps / 'googletest-src'}",
    ]
    art = tmp_path / "f" / "ci-artifacts"
    _runner(temp_repo, env).run(env["wt"], art, CiOptions(stages=[Stage.BUILD], build_dir="build-x"))
    configure = _calls(env, "cmake")[0]
    assert configure[3] == str((env["svc"] / "build-x").resolve())
    assert configure[5:] == CiCommands(cfg).fetchcontent_args()


def test_stale_artifacts_are_cleared(tmp_path: Path, temp_repo: TempRepo, env: dict[str, Path]) -> None:
    art = tmp_path / "g" / "ci-artifacts"
    art.mkdir(parents=True)
    (art / "old.txt").write_text("old")
    _runner(temp_repo, env).run(env["wt"], art, CiOptions(stages=[Stage.BUILD]))
    assert not (art / "old.txt").exists()
    assert sorted(p.name for p in art.iterdir()) == ["build.txt"]


def test_lint_files_default_and_selection(temp_repo: TempRepo, env: dict[str, Path]) -> None:
    assert lint_files(env["svc"], None) == ["src/app.cpp", "src/sub/deep.cpp", "src/util.cpp"]
    assert lint_files(env["svc"], ["src/b.cpp", "src/a.cpp", "src/b.cpp"]) == ["src/a.cpp", "src/b.cpp"]


SEED = json.dumps([
    {"url": "http://127.0.0.1:8900/payments-api/health"},
    {"url": "http://127.0.0.1:8900/search/healthz", "tags": ["prod"]},
    {"url": "http://localhost:8900/ledger/health"},
    {"url": "https://status.partner-one.example/health"},
    {"url": "https://api.partner-two.example:8900/ping"},
], indent=2)


def _load_arg(args: list[str], flag: str) -> str | None:
    return args[args.index(flag) + 1] if flag in args else None


def test_load_rewrites_seed_for_leased_fleet_port(tmp_path: Path, temp_repo: TempRepo, env: dict[str, Path]) -> None:
    seed = temp_repo.write(f"{SVC}/data/monitors.seed.json", SEED)
    art = tmp_path / "h" / "ci-artifacts"
    opts = CiOptions(stages=[Stage.BUILD, Stage.LOAD], load_seconds=1,
                     ports=PortPair(service=20002, fleet=20902))
    results = _by_stage(_runner(temp_repo, env).run(env["wt"], art, opts))
    assert results[Stage.LOAD].status is StageStatus.PASS

    args = json.loads((art / "load_args.json").read_text())
    assert _load_arg(args, "--fleet-port") == "20902"
    passed = Path(_load_arg(args, "--seed-file") or "")
    assert passed == art.resolve() / "seed.rewritten.json"
    text = passed.read_text()
    assert "127.0.0.1:8900" not in text and "localhost:8900" not in text
    urls = [m["url"] for m in json.loads(text)]
    assert urls == [
        "http://127.0.0.1:20902/payments-api/health",
        "http://127.0.0.1:20902/search/healthz",
        "http://localhost:20902/ledger/health",
        "https://status.partner-one.example/health",  # external hosts untouched
        "https://api.partner-two.example:8900/ping",
    ]
    assert json.loads(text)[1]["tags"] == ["prod"]
    assert seed.read_text() == SEED  # the worktree's seed file is not modified


def test_load_without_ports_uses_default_seed(tmp_path: Path, temp_repo: TempRepo, env: dict[str, Path]) -> None:
    temp_repo.write(f"{SVC}/data/monitors.seed.json", SEED)
    art = tmp_path / "i" / "ci-artifacts"
    _runner(temp_repo, env).run(env["wt"], art, CiOptions(stages=[Stage.BUILD, Stage.LOAD], load_seconds=1))
    args = json.loads((art / "load_args.json").read_text())
    assert "--seed-file" not in args and "--fleet-port" not in args
    assert not (art / "seed.rewritten.json").exists()

    # the default fleet port needs no rewrite either
    _runner(temp_repo, env).run(env["wt"], art, CiOptions(stages=[Stage.BUILD, Stage.LOAD], load_seconds=1,
                                                          ports=PortPair(service=20003, fleet=8900)))
    args = json.loads((art / "load_args.json").read_text())
    assert "--seed-file" not in args and _load_arg(args, "--fleet-port") == "8900"
    assert not (art / "seed.rewritten.json").exists()


def test_rewrite_seed_text_is_exact() -> None:
    text = "http://127.0.0.1:89001/x http://127.0.0.1:8900 http://notlocalhost:8900/"
    assert rewrite_seed_text(text, 20900) == "http://127.0.0.1:89001/x http://127.0.0.1:20900 http://notlocalhost:8900/"
