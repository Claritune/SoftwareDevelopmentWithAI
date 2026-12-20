"""The sandbox repo: a standalone git repo that emulates the real one.

OWNER: dev-infra. Public signatures below are frozen for wave 1.

This is the only module that runs git against the exercise repo, and only the
read-only commands `ls-files`, `rev-parse` and `diff --quiet` (with
GIT_OPTIONAL_LOCKS=0).
"""

from __future__ import annotations

import shutil
from pathlib import Path

from heal.contracts.paths import SERVICE_SUBDIR
from heal.core import procs
from heal.core.config import HealConfig
from heal.core.errors import HealError

SANDBOX_USER_NAME = "heal harness"
SANDBOX_USER_EMAIL = "heal@localhost"
# Never let git refresh/lock the exercise repo's index while we read it.
_READ_ONLY_ENV = {"GIT_OPTIONAL_LOCKS": "0"}


def _tracked_files(service: Path) -> list[str]:
    """Service-relative paths tracked by the exercise repo (read-only)."""
    res = procs.run(["git", "ls-files", "-z", "--", "."], service, env=_READ_ONLY_ENV, check=True)
    return sorted({p for p in res.output.split("\0") if p})


def _source_commit(service: Path) -> tuple[str, bool]:
    """(HEAD sha of the exercise repo, service tree has uncommitted changes)."""
    sha = procs.run(["git", "rev-parse", "HEAD"], service, env=_READ_ONLY_ENV, check=True).output.strip()
    diff = procs.run(["git", "diff", "--quiet", "HEAD", "--", "."], service, env=_READ_ONLY_ENV)
    return sha, diff.exit_code != 0


def _copy_tree(src_root: Path, dst_root: Path, files: list[str]) -> int:
    copied = 0
    for rel in files:
        src = src_root / rel
        if not (src.is_file() or src.is_symlink()):
            continue  # deleted in the working tree
        dst = dst_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst, follow_symlinks=False)
        copied += 1
    return copied


def init_sandbox(cfg: HealConfig, reset: bool = False) -> Path:
    """Create cfg.paths.sandbox_repo if missing (or recreate with reset=True):
    git init (branch cfg.sandbox_main), copy every file tracked under the real
    url-monitor-service/ (read-only `git ls-files` + `git rev-parse HEAD` on the
    exercise repo) to <sandbox_repo>/url-monitor-service/, one commit whose message
    names the source commit. Idempotent without reset. Returns the repo path."""
    repo = cfg.paths.sandbox_repo
    if sandbox_exists(cfg) and not reset:
        return repo
    service = cfg.paths.service
    if not service.is_dir():
        raise HealError(f"service tree not found: {service}")
    files = _tracked_files(service)
    if not files:
        raise HealError(f"no tracked files under {service}")
    sha, dirty = _source_commit(service)

    if repo.exists():
        shutil.rmtree(repo)
    repo.mkdir(parents=True)
    try:
        _copy_tree(service, repo / SERVICE_SUBDIR, files)

        def git(*args: str) -> None:
            procs.run(["git", *args], repo, check=True)

        git("init", "-q", "-b", cfg.sandbox_main)
        git("config", "user.name", SANDBOX_USER_NAME)
        git("config", "user.email", SANDBOX_USER_EMAIL)
        git("config", "commit.gpgsign", "false")
        git("add", "-A")
        suffix = " (with uncommitted working-tree changes)" if dirty else ""
        git("commit", "-q", "-m", f"import {SERVICE_SUBDIR} from {sha}{suffix}")
    except Exception:
        shutil.rmtree(repo, ignore_errors=True)
        raise
    return repo


def sandbox_exists(cfg: HealConfig) -> bool:
    return (cfg.paths.sandbox_repo / ".git").exists()
