"""Tiny throwaway workspace + sandbox repo, shaped like the real setup.

    <tmp>/ws/                               workspace (HealConfig.workspace)
      harness/pyproject.toml                marker for find_workspace
      url-monitor-service/                  "real" service tree (read-only source)
        CMakeLists.txt  docs/spec.md  src/app.cpp  tests/test_app.cpp
      sandbox/repo/                         git repo, branch main  (TempRepo.root)
        url-monitor-service/...             same files, committed

All heal branches and worktrees belong to the sandbox repo, exactly as in real
runs. `write()`/`commit()` act on the sandbox repo. Workers extend this in their own
tests (e.g. add a fake build/test script); never point it at the real repository.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from heal.core.config import HealConfig

SPEC = """# Fake service: functional specification

## 1. Monitors

A monitor has a URL.

## 3. Status state machine

A URL becomes DOWN after N consecutive failed checks.

## 7. Logging

`check_crashed` means a defect in the service.
"""

APP = """#include <string>

int add(int a, int b) { return a + b; }

int threshold() { return 3; }
"""

TEST = """#include "app.hpp"

// TEST(App, Adds) { EXPECT_EQ(add(1, 2), 3); }
"""


FILES = {
    "CMakeLists.txt": "# fake\n",
    "docs/spec.md": SPEC,
    "src/app.cpp": APP,
    "tests/test_app.cpp": TEST,
}


@dataclass
class TempRepo:
    workspace: Path

    @property
    def root(self) -> Path:
        """The sandbox git repo root."""
        return self.workspace / "sandbox" / "repo"

    @property
    def service(self) -> Path:
        """The workspace's (source) service tree."""
        return self.workspace / "url-monitor-service"

    @property
    def repo_service(self) -> Path:
        """The service inside the sandbox repo."""
        return self.root / "url-monitor-service"

    def git(self, *args: str, cwd: Path | None = None) -> str:
        out = subprocess.run(
            ["git", *args], cwd=cwd or self.root, check=True, capture_output=True, text=True
        )
        return out.stdout.strip()

    def write(self, rel: str, text: str) -> Path:
        """Write a file relative to the sandbox repo root (e.g. 'url-monitor-service/src/x.cpp')."""
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def commit(self, message: str) -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def head(self) -> str:
        return self.git("rev-parse", "HEAD")

    def config(self, **overrides: object) -> HealConfig:
        return HealConfig(workspace=self.workspace, **overrides)  # type: ignore[arg-type]


def make_temp_repo(tmp_path: Path) -> TempRepo:
    repo = TempRepo(tmp_path / "ws")
    (repo.workspace / "harness").mkdir(parents=True)
    (repo.workspace / "harness" / "pyproject.toml").write_text('[project]\nname = "fake"\n')
    for rel, text in FILES.items():
        src = repo.service / rel
        src.parent.mkdir(parents=True, exist_ok=True)
        src.write_text(text, encoding="utf-8")
    repo.root.mkdir(parents=True)
    repo.git("init", "-q", "-b", "main")
    repo.git("config", "user.email", "heal-tests@example.invalid")
    repo.git("config", "user.name", "heal tests")
    repo.git("config", "commit.gpgsign", "false")
    for rel, text in FILES.items():
        repo.write(f"url-monitor-service/{rel}", text)
    repo.commit("import url-monitor-service")
    return repo
