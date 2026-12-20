"""Protocols between modules. FROZEN per wave: only the lead edits this file.

Pipeline code depends on these Protocols, not on concrete classes, so tests can pass
fakes and later hosts (Copilot, API) can plug in their own AgentRunner.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol, runtime_checkable

from .models import (
    AgentDispatch,
    AgentTask,
    CiOptions,
    DiffStat,
    EvidenceItem,
    MergeResult,
    ParsedArtifacts,
    StageResult,
)


@runtime_checkable
class Git(Protocol):
    """All git operations the harness performs (implemented by infra.gitops)."""

    repo_root: Path

    def rev_parse(self, ref: str) -> str: ...

    def branch_exists(self, branch: str) -> bool: ...

    def create_worktree(self, path: Path, branch: str | None, ref: str) -> Path:
        """New worktree at `path` checked out at `ref`. With `branch`, create that
        branch at `ref` first; with None, the worktree is detached (drafts)."""
        ...

    def remove_worktree(self, path: Path, force: bool = True) -> None: ...

    def prune_worktrees(self) -> None: ...

    def diff(self, worktree: Path, base: str = "HEAD", paths: Sequence[str] | None = None) -> str:
        """Unified diff of the worktree (incl. untracked, not ignored files) vs `base`."""
        ...

    def apply_and_commit(self, worktree: Path, patch: Path, message: str) -> str:
        """Apply a patch (git apply --index) and commit; returns the commit sha."""
        ...

    def commit_all(self, worktree: Path, message: str) -> str: ...

    def diffstat(self, worktree: Path, base: str, head: str = "HEAD") -> DiffStat: ...

    def changed_files(self, worktree: Path, base: str, head: str = "HEAD") -> list[str]: ...

    def merge(self, worktree: Path, ref: str, message: str) -> MergeResult:
        """git merge --no-ff; on conflict leaves the merge in progress."""
        ...

    def merge_continue(self, worktree: Path, message: str) -> MergeResult: ...

    def merge_abort(self, worktree: Path) -> None: ...


@runtime_checkable
class CiRunner(Protocol):
    """Runs CI stages inside a worktree (implemented by infra.ci_runner)."""

    def run(self, worktree: Path, artifacts_dir: Path, options: CiOptions) -> list[StageResult]:
        """Run `options.stages` in order, continuing after failures, writing all
        evidence to `artifacts_dir` and `stages.json` next to it."""
        ...


@runtime_checkable
class Detector(Protocol):
    """Turns parsed artifacts into evidence items (implemented in evidence.detectors)."""

    name: str

    def detect(self, artifacts: ParsedArtifacts) -> list[EvidenceItem]:
        """Items without ids (id=''); ids are assigned centrally in stable order."""
        ...


@runtime_checkable
class AgentRunner(Protocol):
    """Hands a task to an agent host (Claude Code now; Copilot/API later)."""

    host: str

    def dispatch(self, task: AgentTask, task_path: Path) -> AgentDispatch:
        """Make the task runnable on this host. Manual hosts only describe what to run;
        an API host would run it and write the output file before returning."""
        ...
