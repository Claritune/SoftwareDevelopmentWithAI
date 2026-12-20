from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from heal.core.config import HealConfig
from heal.infra.sandbox import init_sandbox, sandbox_exists

SVC = "url-monitor-service"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def exercise(tmp_path: Path) -> Path:
    """A stand-in for the exercise repo: a git repo whose workspace holds the service."""
    ws = tmp_path / "exercise"
    files = {
        "harness/pyproject.toml": '[project]\nname = "fake"\n',
        f"{SVC}/CMakeLists.txt": "# fake\n",
        f"{SVC}/src/app.cpp": "int add(int a, int b) { return a + b; }\n",
        f"{SVC}/scripts/ci.sh": "#!/bin/sh\necho ci\n",
        f"{SVC}/.gitignore": "build/\n",
        "other/readme.txt": "not part of the service\n",
    }
    for rel, text in files.items():
        p = ws / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    (ws / SVC / "scripts" / "ci.sh").chmod(0o755)
    _git(ws, "init", "-q", "-b", "main")
    _git(ws, "config", "user.email", "t@example.invalid")
    _git(ws, "config", "user.name", "t")
    _git(ws, "config", "commit.gpgsign", "false")
    _git(ws, "add", "-A")
    _git(ws, "commit", "-q", "-m", "init")
    # untracked + ignored files must not be imported
    (ws / SVC / "untracked.txt").write_text("u\n")
    (ws / SVC / "build").mkdir()
    (ws / SVC / "build" / "url-monitor").write_text("bin\n")
    return ws


def test_init_sandbox_imports_tracked_files(exercise: Path) -> None:
    cfg = HealConfig(workspace=exercise)
    src_head = _git(exercise, "rev-parse", "HEAD")
    assert not sandbox_exists(cfg)

    repo = init_sandbox(cfg)
    assert repo == cfg.paths.sandbox_repo and sandbox_exists(cfg)
    assert _git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "main"
    assert _git(repo, "rev-list", "--count", "HEAD") == "1"
    msg = _git(repo, "log", "-1", "--format=%s")
    assert src_head in msg and "uncommitted" not in msg
    assert _git(repo, "config", "user.name") == "heal harness"
    assert _git(repo, "config", "user.email") == "heal@localhost"
    tracked = _git(repo, "ls-files").splitlines()
    assert tracked == sorted(
        f"{SVC}/{p}" for p in (".gitignore", "CMakeLists.txt", "scripts/ci.sh", "src/app.cpp")
    )
    assert os.access(repo / SVC / "scripts" / "ci.sh", os.X_OK)
    assert _git(repo, "status", "--porcelain") == ""
    # the exercise repo is unchanged (still one commit, same HEAD, only our untracked files)
    assert _git(exercise, "rev-parse", "HEAD") == src_head
    assert _git(exercise, "branch", "--list") == "* main"


def test_init_is_idempotent_and_reset_recreates(exercise: Path) -> None:
    cfg = HealConfig(workspace=exercise)
    repo = init_sandbox(cfg)
    first = _git(repo, "rev-parse", "HEAD")
    _git(repo, "branch", "heal/x/base")
    assert init_sandbox(cfg) == repo
    assert _git(repo, "rev-parse", "HEAD") == first
    assert "heal/x/base" in _git(repo, "branch", "--list")

    init_sandbox(cfg, reset=True)
    assert "heal/x/base" not in _git(repo, "branch", "--list")
    assert _git(repo, "rev-list", "--count", "HEAD") == "1"


def test_working_tree_changes_are_copied_and_noted(exercise: Path) -> None:
    (exercise / SVC / "src" / "app.cpp").write_text("// edited\n")
    cfg = HealConfig(workspace=exercise, sandbox_main="trunk")
    repo = init_sandbox(cfg)
    assert (repo / SVC / "src" / "app.cpp").read_text() == "// edited\n"
    assert "uncommitted" in _git(repo, "log", "-1", "--format=%s")
    assert _git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "trunk"
