"""Git operations: branches, worktrees, patches, diffs, merges.

OWNER: dev-infra. Public signatures below are frozen for wave 1; implement the
bodies (and add private helpers freely). Signature changes go through the lead.

Every command goes through `heal.core.procs`. `GitOps` is always constructed with
the SANDBOX repo (never the exercise repo, G1); worktree-scoped operations run with
the worktree as cwd.

Repo confinement (G1): runs/ lives inside the exercise repo, so a worktree directory
that lost its `.git` file would make git walk up into the exercise repo. Before every
mutating operation `_confine()` checks that the directory's `--git-common-dir` is
`<repo_root>/.git` (HealError otherwise), and commands run in a worktree get
GIT_CEILING_DIRECTORIES=<worktree parent> so discovery never leaves the worktree.
Commits and merges are refused on a checkout of a protected branch (sandbox main).

`diff()` includes untracked, non-ignored files without touching the worktree's real
index: it copies the index to a temporary file, runs `git add -A` against that copy
(`GIT_INDEX_FILE`), and diffs the copy against `base` (`git diff --cached`). The
worktree's own index and files are left exactly as they were.
"""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path

from heal.contracts.models import DiffStat, MergeResult
from heal.core import procs
from heal.core.errors import HealError, ProcessError

# Commits must not depend on the operator's signing setup.
_COMMIT_FLAGS: tuple[str, ...] = ("-c", "commit.gpgsign=false")
_CONFLICT_MARKERS: tuple[str, ...] = ("<<<<<<< ", ">>>>>>> ")


class GitOps:
    """Implements heal.contracts.interfaces.Git with the git CLI via heal.core.procs."""

    def __init__(self, repo_root: Path, protected_branches: Sequence[str] = ("main",)) -> None:
        self.repo_root = repo_root
        self.protected_branches: tuple[str, ...] = tuple(protected_branches)

    # -- helpers -------------------------------------------------------------------
    def _git(
        self,
        *args: str,
        cwd: Path | None = None,
        check: bool = True,
        env: Mapping[str, str] | None = None,
    ) -> procs.ProcResult:
        where = cwd or self.repo_root
        full_env: dict[str, str] = {}
        if (where / ".git").exists():
            # A checkout root: discovery must never walk above it. (Not set for
            # subdirectories, where the parent may still be inside the checkout.)
            full_env["GIT_CEILING_DIRECTORIES"] = str(where.absolute().parent)
        if env:
            full_env.update(env)
        return procs.run(["git", *args], where, check=check, env=full_env or None)

    def _confine(self, where: Path) -> None:
        """HealError unless git run in `where` resolves to this repo (`<repo_root>/.git`)."""
        expected = (self.repo_root / ".git").resolve()
        if not where.is_dir():
            raise HealError(f"refusing git operation: {where} is not a directory")
        res = self._git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=where, check=False)
        found = Path(res.output.strip()).resolve() if res.ok and res.output.strip() else None
        if found != expected:
            raise HealError(
                f"refusing git operation in {where}: it does not belong to the sandbox repo "
                f"{self.repo_root} (git dir: {found or res.output.strip() or 'none'})"
            )

    def _guard_branch(self, worktree: Path) -> None:
        """HealError if `worktree` has a protected branch (sandbox main) checked out."""
        res = self._git("symbolic-ref", "--quiet", "--short", "HEAD", cwd=worktree, check=False)
        branch = res.output.strip() if res.ok else ""
        if branch and branch in self.protected_branches:
            raise HealError(f"refusing to commit or merge on protected branch {branch!r} in {worktree}")

    def _confine_mutation(self, worktree: Path) -> None:
        self._confine(worktree)
        self._guard_branch(worktree)

    def _out(self, *args: str, cwd: Path | None = None, env: Mapping[str, str] | None = None) -> str:
        return self._git(*args, cwd=cwd, env=env).output.strip()

    def _head(self, cwd: Path) -> str:
        return self._out("rev-parse", "HEAD", cwd=cwd)

    def _unmerged(self, worktree: Path) -> list[str]:
        out = self._out("diff", "--name-only", "--diff-filter=U", cwd=worktree)
        return sorted({line for line in out.splitlines() if line})

    # -- discovery / refs ------------------------------------------------------------
    @classmethod
    def discover(cls, start: Path) -> "GitOps":
        """Repository containing `start` (git rev-parse --show-toplevel)."""
        res = procs.run(["git", "rev-parse", "--show-toplevel"], start, check=True)
        return cls(Path(res.output.strip()))

    def rev_parse(self, ref: str) -> str:
        res = self._git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False)
        if not res.ok:
            raise ProcessError(f"unknown git ref {ref!r} in {self.repo_root}")
        return res.output.strip()

    def branch_exists(self, branch: str) -> bool:
        res = self._git("show-ref", "--verify", "--quiet", f"refs/heads/{branch}", check=False)
        return res.ok

    # -- worktrees --------------------------------------------------------------------
    def create_worktree(self, path: Path, branch: str | None, ref: str) -> Path:
        self._confine(self.repo_root)
        path.parent.mkdir(parents=True, exist_ok=True)
        if branch is None:
            self._git("worktree", "add", "--detach", str(path), ref)
        else:
            self._git("worktree", "add", "-b", branch, str(path), ref)
        return path

    def remove_worktree(self, path: Path, force: bool = True) -> None:
        self._confine(self.repo_root)
        args = ["worktree", "remove"] + (["--force"] if force else []) + [str(path)]
        res = self._git(*args, check=False)
        if not res.ok:
            if path.exists():
                raise ProcessError(f"cannot remove worktree {path}: {res.output.strip()}")
            # Directory already gone: just drop git's bookkeeping.
            self.prune_worktrees()

    def prune_worktrees(self) -> None:
        self._git("worktree", "prune")

    # -- diffs ------------------------------------------------------------------------
    def diff(self, worktree: Path, base: str = "HEAD", paths: Sequence[str] | None = None) -> str:
        """Unified diff of the worktree (incl. untracked, not ignored files) vs `base`."""
        self._confine(worktree)
        index = Path(self._out("rev-parse", "--path-format=absolute", "--git-path", "index", cwd=worktree))
        with tempfile.TemporaryDirectory(prefix="heal-diff-") as tmp:
            tmp_index = Path(tmp) / "index"
            if index.is_file():
                shutil.copyfile(index, tmp_index)
            env = {"GIT_INDEX_FILE": str(tmp_index)}
            self._git("add", "-A", cwd=worktree, env=env)
            args = ["diff", "--cached", "--no-color", "--no-ext-diff", base]
            if paths:
                args += ["--", *paths]
            res = self._git(*args, cwd=worktree, env=env)
        return res.output

    def diffstat(self, worktree: Path, base: str, head: str = "HEAD") -> DiffStat:
        out = self._out("diff", "--numstat", "--no-renames", base, head, cwd=worktree)
        files: set[str] = set()
        ins = dels = 0
        for line in out.splitlines():
            parts = line.split("\t", 2)
            if len(parts) != 3:
                continue
            added, removed, name = parts
            files.add(name)
            ins += int(added) if added.isdigit() else 0
            dels += int(removed) if removed.isdigit() else 0
        return DiffStat(files=sorted(files), insertions=ins, deletions=dels)

    def changed_files(self, worktree: Path, base: str, head: str = "HEAD") -> list[str]:
        out = self._out("diff", "--name-only", "--no-renames", base, head, cwd=worktree)
        return sorted({line for line in out.splitlines() if line})

    # -- commits ------------------------------------------------------------------------
    def apply_and_commit(self, worktree: Path, patch: Path, message: str) -> str:
        """Apply a patch (git apply --index) and commit; returns the commit sha."""
        self._confine_mutation(worktree)
        self._git("apply", "--index", "--whitespace=nowarn", str(patch.resolve()), cwd=worktree)
        self._git(*_COMMIT_FLAGS, "commit", "-q", "-m", message, cwd=worktree)
        return self._head(worktree)

    def commit_all(self, worktree: Path, message: str) -> str:
        self._confine_mutation(worktree)
        self._git("add", "-A", cwd=worktree)
        self._git(*_COMMIT_FLAGS, "commit", "-q", "-m", message, cwd=worktree)
        return self._head(worktree)

    # -- merges -------------------------------------------------------------------------
    def merge(self, worktree: Path, ref: str, message: str) -> MergeResult:
        """git merge --no-ff; on conflict leaves the merge in progress."""
        self._confine_mutation(worktree)
        res = self._git(*_COMMIT_FLAGS, "merge", "--no-ff", "--no-edit", "-m", message, ref,
                        cwd=worktree, check=False)
        if res.ok:
            return MergeResult(ok=True, commit=self._head(worktree))
        conflicts = self._unmerged(worktree)
        if not conflicts:
            raise ProcessError(f"git merge {ref} failed: {res.output.strip()}")
        return MergeResult(ok=False, conflicts=conflicts)

    def merge_continue(self, worktree: Path, message: str) -> MergeResult:
        """Commit an in-progress merge after a human resolved it.

        Unmerged files without conflict markers are staged for the human; files that
        still contain markers are reported back (ok=False, merge stays in progress).
        """
        self._confine_mutation(worktree)
        remaining: list[str] = []
        for rel in self._unmerged(worktree):
            if _has_markers(worktree / rel):
                remaining.append(rel)
            else:
                self._git("add", "--", rel, cwd=worktree)
        if remaining:
            return MergeResult(ok=False, conflicts=sorted(remaining))
        self._git(*_COMMIT_FLAGS, "commit", "-q", "--no-edit", "-m", message, cwd=worktree)
        return MergeResult(ok=True, commit=self._head(worktree))

    def merge_abort(self, worktree: Path) -> None:
        self._confine(worktree)
        self._git("merge", "--abort", cwd=worktree)


def _has_markers(path: Path) -> bool:
    if not path.is_file():
        return False  # resolved by deletion
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return any(line.startswith(_CONFLICT_MARKERS) for line in text.splitlines())
