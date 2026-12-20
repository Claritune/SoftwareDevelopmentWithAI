"""Harness configuration: built-in defaults, overridden by `<workspace>/heal.toml`."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from heal.contracts.paths import SERVICE_SUBDIR, WorkspacePaths

from .errors import ConfigError

CONFIG_FILE = "heal.toml"


class AllowedPaths(BaseModel):
    """Globs relative to the service dir (spec §5.4)."""

    model_config = ConfigDict(extra="forbid")

    repro: list[str] = Field(default_factory=lambda: ["tests/**", "CMakeLists.txt"])
    fix: list[str] = Field(default_factory=lambda: ["src/**", "tests/**", "CMakeLists.txt"])
    read_only: list[str] = Field(
        default_factory=lambda: ["docs/**", "scripts/**", "data/**", ".clang-tidy", "pyproject.toml", "uv.lock"]
    )


class HealConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace: Path
    flake_runs: int = 5
    parallelism: int = 4
    max_candidates: int = 3
    max_agent_retries: int = 2
    repro_pass_repeats: int = 5  # V4: --gtest_repeat
    service_port_base: int = 18000
    fleet_port_base: int = 18900
    port_pool_size: int = 16
    load_seconds_full: int = 180
    load_seconds_candidate: int = 60
    load_rps: float = 15.0
    load_seed: int = 42
    build_jobs: int = Field(default_factory=lambda: os.cpu_count() or 4)
    test_timeout_s: int = 60  # per ctest test
    start_fleet_for_tests: bool = False
    clang_tidy: str | None = None  # None = PATH, then Homebrew llvm (as ci.sh)
    allowed_paths: AllowedPaths = Field(default_factory=AllowedPaths)
    sandbox_main: str = "main"  # base ref of the first iteration

    @property
    def paths(self) -> WorkspacePaths:
        return WorkspacePaths(self.workspace)


def find_workspace(start: Path | None = None) -> Path:
    """HEAL_WORKSPACE, else the directory holding harness/ and url-monitor-service/."""
    env = os.environ.get("HEAL_WORKSPACE")
    if env:
        return Path(env).resolve()
    candidates = [start.resolve()] if start else []
    candidates.append(Path(__file__).resolve().parents[3])
    for base in candidates:
        for d in (base, *base.parents):
            if (d / "harness" / "pyproject.toml").is_file() and (d / SERVICE_SUBDIR).is_dir():
                return d
    raise ConfigError("cannot find the workspace (set HEAL_WORKSPACE)")


def load_config(workspace: Path | None = None, **overrides: object) -> HealConfig:
    ws = workspace.resolve() if workspace else find_workspace(Path.cwd())
    data: dict[str, object] = {}
    cfg_file = ws / CONFIG_FILE
    if cfg_file.is_file():
        try:
            data = tomllib.loads(cfg_file.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(f"{cfg_file}: {exc}") from exc
    data.update({k: v for k, v in overrides.items() if v is not None})
    data["workspace"] = ws
    try:
        return HealConfig.model_validate(data)
    except ValueError as exc:
        raise ConfigError(f"invalid configuration: {exc}") from exc
