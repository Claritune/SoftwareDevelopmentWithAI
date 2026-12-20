"""Runs the build/lint/test/load stages of ci.sh inside a worktree.

OWNER: dev-infra. Public signatures below are frozen for wave 1; implement the
bodies (and add private helpers freely). Signature changes go through the lead.

The command table lives in `CiCommands`; `LocalCiRunner.commands` can be replaced
(tests substitute fake tools, other hosts could substitute containers). Every stage
is a list of `Step`s whose combined output goes to `<artifacts>/<stage>.txt`.
"""

from __future__ import annotations

import platform
import re
import shutil
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from heal.contracts.models import STAGE_ORDER, CiOptions, Stage, StageResult, StageStatus
from heal.contracts.paths import service_in
from heal.core import procs
from heal.core.config import HealConfig
from heal.core.io import write_models

SERVICE_BINARY = "url-monitor"
TEST_BINARY = "url_monitor_tests"
LOAD_SCRIPT = "scripts/generate_load.py"
FETCHCONTENT_DEPS: tuple[tuple[str, str], ...] = (
    ("JSON", "json-src"),
    ("HTTPLIB", "httplib-src"),
    ("GOOGLETEST", "googletest-src"),
)
LOAD_GRACE_S = 300  # load stage timeout = duration + grace
# The production seed file hard-codes the fleet at this port (generate_load.py default).
SEED_FILE = "data/monitors.seed.json"
SEED_FLEET_PORT = 8900
SEED_FLEET_HOSTS: tuple[str, ...] = ("127.0.0.1", "localhost")
REWRITTEN_SEED = "seed.rewritten.json"


@dataclass(frozen=True)
class Step:
    """One command of a stage. `echo` lines are written to the log instead of running
    anything (mirrors the `echo` lines in ci.sh); `remove` deletes stale files first."""

    cmd: tuple[str, ...] = ()
    echo: str | None = None
    remove: tuple[Path, ...] = ()
    stop_on_fail: bool = True  # False: keep running the stage's next steps (ci.sh `|| rc=$?`)
    timeout: float | None = None
    fail_code: int | None = None  # a pre-computed failure (e.g. tool missing): exit with it


@dataclass(frozen=True)
class StageContext:
    service: Path  # service dir in the worktree (cwd of every command)
    build_dir: Path  # absolute
    artifacts: Path  # absolute
    options: CiOptions


@dataclass
class CiCommands:
    """The command table of ci.sh. Override fields or methods to substitute tools."""

    cfg: HealConfig
    cmake: str = "cmake"
    ctest: str = "ctest"
    uv: str = "uv"
    extra_env: dict[str, str] = field(default_factory=dict)

    # -- tool discovery (ci.sh find_clang_tidy) -------------------------------------
    def find_clang_tidy(self) -> str | None:
        if self.cfg.clang_tidy:
            return self.cfg.clang_tidy
        found = shutil.which("clang-tidy")
        if found:
            return found
        if shutil.which("brew"):
            res = procs.run(["brew", "--prefix", "llvm"], Path.cwd())
            if res.ok:
                cand = Path(res.output.strip()) / "bin" / "clang-tidy"
                if cand.is_file():
                    return str(cand)
        return None

    def sdk_path(self) -> str | None:
        """macOS SDK for a Homebrew clang-tidy (`xcrun --show-sdk-path`); None elsewhere."""
        if platform.system() != "Darwin":
            return None
        res = procs.run(["xcrun", "--show-sdk-path"], Path.cwd())
        return res.output.strip() if res.ok and res.output.strip() else None

    def tidy_version(self, tidy: str, cwd: Path) -> str:
        res = procs.run([tidy, "--version"], cwd)
        lines = [ln.strip() for ln in res.output.splitlines() if "version" in ln.lower()]
        return lines[0] if lines else ""

    # -- stages ------------------------------------------------------------------------
    def fetchcontent_args(self) -> list[str]:
        deps = self.cfg.paths.shared_deps
        return [
            f"-DFETCHCONTENT_SOURCE_DIR_{name}={deps / sub}"
            for name, sub in FETCHCONTENT_DEPS
            if (deps / sub).is_dir()
        ]

    def build(self, ctx: StageContext) -> list[Step]:
        b = str(ctx.build_dir)
        return [
            Step(remove=(ctx.build_dir / SERVICE_BINARY,)),
            Step(cmd=(self.cmake, "-S", ".", "-B", b, "-DCMAKE_BUILD_TYPE=Debug", *self.fetchcontent_args())),
            Step(cmd=(self.cmake, "--build", b, "--target", SERVICE_BINARY, "--parallel", str(self.cfg.build_jobs))),
        ]

    def lint(self, ctx: StageContext) -> list[Step]:
        tidy = self.find_clang_tidy()
        if tidy is None:
            return [Step(echo="clang-tidy not found: install LLVM or set CLANG_TIDY", fail_code=127)]
        if not (ctx.build_dir / "compile_commands.json").is_file():
            return [Step(echo=f"{ctx.build_dir}/compile_commands.json missing: the build stage did not configure",
                         fail_code=2)]
        files = lint_files(ctx.service, ctx.options.lint_files)
        steps = [Step(echo=self.tidy_version(tidy, ctx.service))]
        if not files:
            return steps + [Step(echo="no files to lint")]
        extra: list[str] = []
        sdk = self.sdk_path()
        if sdk:
            extra = ["--extra-arg=-isysroot", f"--extra-arg={sdk}"]
        return steps + [Step(cmd=(tidy, "-p", str(ctx.build_dir), "--quiet", *extra, *files))]

    def test(self, ctx: StageContext) -> list[Step]:
        b = str(ctx.build_dir)
        return [
            Step(remove=(ctx.build_dir / TEST_BINARY,)),
            Step(echo="--- build tests"),
            Step(cmd=(self.cmake, "--build", b, "--target", TEST_BINARY, "--parallel", str(self.cfg.build_jobs)),
                 stop_on_fail=False),
            Step(echo="--- run tests"),
            # Run ctest even if the build failed: it then reports url_monitor_tests_NOT_BUILT.
            Step(cmd=(self.ctest, "--test-dir", b, "--timeout", str(self.cfg.test_timeout_s),
                      "--output-on-failure", "--output-junit", str(ctx.artifacts / "junit.xml")),
                 stop_on_fail=False),
        ]

    def load(self, ctx: StageContext) -> list[Step]:
        o = ctx.options
        cmd = [
            self.uv, "run", "--frozen", "python", LOAD_SCRIPT,
            "--out-dir", str(ctx.artifacts),
            "--service-binary", str(ctx.build_dir / SERVICE_BINARY),
            "--duration", str(o.load_seconds),
            "--rps", _num(o.load_rps),
            "--seed", str(o.load_seed),
        ]
        if o.ports is not None:
            cmd += ["--service-port", str(o.ports.service), "--fleet-port", str(o.ports.fleet)]
            seed = rewrite_seed_file(ctx.service / SEED_FILE, ctx.artifacts / REWRITTEN_SEED, o.ports.fleet)
            if seed is not None:
                cmd += ["--seed-file", str(seed)]
        return [Step(cmd=tuple(cmd), timeout=o.load_seconds + LOAD_GRACE_S)]

    def steps(self, stage: Stage, ctx: StageContext) -> list[Step]:
        return {
            Stage.BUILD: self.build,
            Stage.LINT: self.lint,
            Stage.TEST: self.test,
            Stage.LOAD: self.load,
        }[stage](ctx)


def lint_files(service: Path, selected: Sequence[str] | None) -> list[str]:
    """Service-relative files to lint: `selected` (sorted, deduplicated) or all src/**/*.cpp."""
    if selected is not None:
        return sorted(set(selected))
    return sorted(p.relative_to(service).as_posix() for p in (service / "src").rglob("*.cpp") if p.is_file())


def rewrite_seed_text(text: str, fleet_port: int) -> str:
    """Point the seed's local fleet URLs (127.0.0.1/localhost:8900) at `fleet_port`;
    every other host (the external partner hosts) is left alone."""
    hosts = "|".join(re.escape(h) for h in SEED_FLEET_HOSTS)
    return re.sub(rf"(?<=[/@])({hosts}):{SEED_FLEET_PORT}(?!\d)", rf"\g<1>:{fleet_port}", text)


def rewrite_seed_file(seed: Path, out: Path, fleet_port: int) -> Path | None:
    """Write `seed` with the fleet moved to `fleet_port` to `out` and return it; None when
    no rewrite is needed (default port) or the worktree has no seed file."""
    if fleet_port == SEED_FLEET_PORT or not seed.is_file():
        return None
    out.write_text(rewrite_seed_text(seed.read_text(encoding="utf-8"), fleet_port), encoding="utf-8")
    return out


def _num(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


def _run_stage(steps: Sequence[Step], cwd: Path, log: Path, env: dict[str, str]) -> tuple[int, float]:
    """Run steps, appending all output to `log`; returns (exit code, seconds)."""
    rc, total = 0, 0.0
    with log.open("w", encoding="utf-8") as fh:
        for step in steps:
            for stale in step.remove:
                stale.unlink(missing_ok=True)
            if step.echo is not None:
                fh.write(step.echo + "\n")
            if step.fail_code is not None:
                return step.fail_code, total
            if not step.cmd:
                continue
            fh.write(f"$ {' '.join(step.cmd)}\n")
            fh.flush()
            try:
                res = procs.run(step.cmd, cwd, env=env or None, timeout=step.timeout)
            except OSError as exc:  # executable missing
                fh.write(f"[heal] cannot run {step.cmd[0]}: {exc}\n")
                code: int = 127
            else:
                total += res.duration_s
                fh.write(res.output)
                if res.output and not res.output.endswith("\n"):
                    fh.write("\n")
                if res.timed_out:
                    fh.write(f"[heal] timed out after {step.timeout}s\n")
                code = res.exit_code
            fh.flush()
            if code != 0:
                rc = code
                if step.stop_on_fail:
                    return rc, total
    return rc, round(total, 3)


class LocalCiRunner:
    """Implements heal.contracts.interfaces.CiRunner.

    Mirrors scripts/ci.sh: every stage runs even after a failure; stale binaries are
    removed before building; BUILD_DIR per worktree; FetchContent sources shared from
    cfg.paths.shared_deps; load via generate_load.py with options.ports.
    Writes <stage>.txt, junit.xml, load artifacts into `artifacts_dir` and
    `stages.json` next to it (artifacts_dir.parent / "stages.json").

    The result has one entry per stage in STAGE_ORDER; stages not in
    `options.stages` are SKIPPED (exit_code None, no log file).
    """

    def __init__(self, cfg: HealConfig) -> None:
        self.cfg = cfg
        self.commands = CiCommands(cfg)

    def run(self, worktree: Path, artifacts_dir: Path, options: CiOptions) -> list[StageResult]:
        service = service_in(worktree).resolve()
        artifacts = artifacts_dir.resolve()
        if artifacts.exists():
            shutil.rmtree(artifacts)  # as ci.sh: rm -rf ci-artifacts
        artifacts.mkdir(parents=True)
        ctx = StageContext(service=service, build_dir=service / options.build_dir, artifacts=artifacts,
                           options=options)
        wanted = set(options.stages)
        results: list[StageResult] = []
        for stage in STAGE_ORDER:
            if stage not in wanted:
                results.append(StageResult(stage=stage, status=StageStatus.SKIPPED))
                continue
            log_name = f"{stage.value}.txt"
            code, seconds = _run_stage(self.commands.steps(stage, ctx), service, artifacts / log_name,
                                       self.commands.extra_env)
            results.append(StageResult(
                stage=stage, status=StageStatus.PASS if code == 0 else StageStatus.FAIL,
                exit_code=code, duration_s=round(seconds, 3), log_file=log_name,
            ))
        write_models(artifacts.parent / "stages.json", results)
        return results
