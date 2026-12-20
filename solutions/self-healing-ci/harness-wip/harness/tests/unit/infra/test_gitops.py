from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from heal.contracts.interfaces import Git
from heal.core.errors import HealError, ProcessError
from heal.infra.gitops import GitOps
from tests.fixtures.temp_repo import TempRepo

SVC = "url-monitor-service"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def ops(temp_repo: TempRepo) -> GitOps:
    return GitOps(temp_repo.root)


def test_implements_protocol(ops: GitOps) -> None:
    assert isinstance(ops, Git)


def test_discover_and_rev_parse(temp_repo: TempRepo, ops: GitOps) -> None:
    found = GitOps.discover(temp_repo.repo_service / "src")
    assert found.repo_root.resolve() == temp_repo.root.resolve()
    assert ops.rev_parse("main") == temp_repo.head()
    with pytest.raises(ProcessError):
        ops.rev_parse("no-such-ref")


def test_worktree_lifecycle(tmp_path: Path, temp_repo: TempRepo, ops: GitOps) -> None:
    wt = tmp_path / "runs" / "r1" / "worktrees" / "base"
    assert not ops.branch_exists("heal/r1/base")
    assert ops.create_worktree(wt, "heal/r1/base", "main") == wt
    assert ops.branch_exists("heal/r1/base")
    assert (wt / SVC / "src" / "app.cpp").is_file()
    assert _git(wt, "rev-parse", "--abbrev-ref", "HEAD") == "heal/r1/base"
    # the sandbox main checkout is untouched
    assert _git(temp_repo.root, "rev-parse", "--abbrev-ref", "HEAD") == "main"

    detached = tmp_path / "drafts" / "B-1" / "cand-1"
    ops.create_worktree(detached, None, "heal/r1/base")
    assert _git(detached, "rev-parse", "--abbrev-ref", "HEAD") == "HEAD"

    with pytest.raises(ProcessError):  # branch already exists
        ops.create_worktree(tmp_path / "other", "heal/r1/base", "main")

    (wt / SVC / "dirty.txt").write_text("x")
    ops.remove_worktree(wt)
    assert not wt.exists()
    assert ops.branch_exists("heal/r1/base")  # branch survives the worktree

    # a worktree whose directory was deleted by hand is pruned
    import shutil

    shutil.rmtree(detached)
    ops.remove_worktree(detached)
    ops.prune_worktrees()
    listing = _git(temp_repo.root, "worktree", "list", "--porcelain")
    assert str(detached) not in listing and str(wt) not in listing


def test_apply_and_commit_and_diffstat(tmp_path: Path, temp_repo: TempRepo, ops: GitOps) -> None:
    wt = ops.create_worktree(tmp_path / "wt", "heal/r/cand", "main")
    # build a patch in a scratch worktree
    scratch = ops.create_worktree(tmp_path / "scratch", None, "main")
    app = scratch / SVC / "src" / "app.cpp"
    app.write_text(app.read_text().replace("return 3;", "return 4;"))
    (scratch / SVC / "src" / "new.cpp").write_text("int x() { return 1; }\n")
    patch = tmp_path / "fix.patch"
    patch.write_text(ops.diff(scratch))

    sha = ops.apply_and_commit(wt, patch, "B-1 cand-1")
    assert sha == _git(wt, "rev-parse", "HEAD")
    assert _git(wt, "log", "-1", "--format=%s") == "B-1 cand-1"
    assert "return 4;" in (wt / SVC / "src" / "app.cpp").read_text()
    assert ops.changed_files(wt, "main") == [f"{SVC}/src/app.cpp", f"{SVC}/src/new.cpp"]
    stat = ops.diffstat(wt, "main")
    assert stat.files == [f"{SVC}/src/app.cpp", f"{SVC}/src/new.cpp"]
    assert (stat.insertions, stat.deletions) == (2, 1)
    assert _git(wt, "status", "--porcelain") == ""


def test_apply_bad_patch_raises(tmp_path: Path, ops: GitOps) -> None:
    wt = ops.create_worktree(tmp_path / "wt", None, "main")
    bad = tmp_path / "bad.patch"
    bad.write_text("--- a/nope\n+++ b/nope\n@@ -1 +1 @@\n-a\n+b\n")
    with pytest.raises(ProcessError):
        ops.apply_and_commit(wt, bad, "x")


def test_diff_includes_untracked_and_keeps_index(tmp_path: Path, ops: GitOps) -> None:
    wt = ops.create_worktree(tmp_path / "wt", None, "main")
    (wt / SVC / "tests" / "test_new.cpp").write_text("// new test\n")
    app = wt / SVC / "src" / "app.cpp"
    app.write_text(app.read_text() + "// edited\n")
    (wt / ".gitignore").write_text("ignored.txt\n")
    (wt / "ignored.txt").write_text("nope\n")

    d = ops.diff(wt)
    assert f"+++ b/{SVC}/tests/test_new.cpp" in d
    assert "+// new test" in d
    assert "+// edited" in d
    assert "ignored.txt\n+nope" not in d and "b/ignored.txt" not in d
    # index untouched: new file is still untracked, edit unstaged
    status = subprocess.run(["git", "status", "--porcelain"], cwd=wt, check=True, capture_output=True,
                            text=True).stdout.splitlines()
    assert f"?? {SVC}/tests/test_new.cpp" in status
    assert f" M {SVC}/src/app.cpp" in status  # still unstaged

    only_tests = ops.diff(wt, paths=[f"{SVC}/tests"])
    assert "test_new.cpp" in only_tests and "app.cpp" not in only_tests


def test_commit_all(tmp_path: Path, ops: GitOps) -> None:
    wt = ops.create_worktree(tmp_path / "wt", "heal/r/repro", "main")
    (wt / SVC / "tests" / "test_repro.cpp").write_text("// repro\n")
    sha = ops.commit_all(wt, "repro B-1")
    assert sha == ops.rev_parse("heal/r/repro")
    assert ops.changed_files(wt, "main") == [f"{SVC}/tests/test_repro.cpp"]


def _branch_with_edit(ops: GitOps, tmp_path: Path, name: str, rel: str, old: str, new: str) -> None:
    wt = ops.create_worktree(tmp_path / name.replace("/", "-"), name, "main")
    f = wt / SVC / rel
    f.write_text(f.read_text().replace(old, new))
    ops.commit_all(wt, f"edit {name}")
    ops.remove_worktree(wt)


def test_clean_merge(tmp_path: Path, ops: GitOps) -> None:
    _branch_with_edit(ops, tmp_path, "heal/r/B-1/cand-1", "src/app.cpp", "return 3;", "return 4;")
    _branch_with_edit(ops, tmp_path, "heal/r/B-2/cand-1", "CMakeLists.txt", "# fake", "# fake 2")
    integ = ops.create_worktree(tmp_path / "integ", "heal/r/integration", "main")
    r1 = ops.merge(integ, "heal/r/B-1/cand-1", "merge B-1/cand-1")
    r2 = ops.merge(integ, "heal/r/B-2/cand-1", "merge B-2/cand-1")
    assert r1.ok and r2.ok and r2.commit == _git(integ, "rev-parse", "HEAD")
    parents = _git(integ, "rev-list", "--parents", "-n", "1", "HEAD").split()
    assert len(parents) == 3  # --no-ff: a merge commit even when fast-forward was possible
    assert _git(integ, "log", "-1", "--format=%s") == "merge B-2/cand-1"


def test_conflicting_merge_reports_files_then_continue(tmp_path: Path, ops: GitOps) -> None:
    _branch_with_edit(ops, tmp_path, "heal/r/B-1/cand-1", "src/app.cpp", "return 3;", "return 4;")
    _branch_with_edit(ops, tmp_path, "heal/r/B-1/cand-2", "src/app.cpp", "return 3;", "return 5;")
    integ = ops.create_worktree(tmp_path / "integ", "heal/r/integration", "main")
    assert ops.merge(integ, "heal/r/B-1/cand-1", "m1").ok

    res = ops.merge(integ, "heal/r/B-1/cand-2", "m2")
    assert not res.ok
    assert res.conflicts == [f"{SVC}/src/app.cpp"]
    assert (integ / ".git").exists()
    assert _git(integ, "rev-parse", "-q", "--verify", "MERGE_HEAD")  # merge in progress

    # unresolved markers: continue refuses
    again = ops.merge_continue(integ, "m2")
    assert not again.ok and again.conflicts == [f"{SVC}/src/app.cpp"]

    # human resolves (without staging) -> continue commits the merge
    app = integ / SVC / "src" / "app.cpp"
    app.write_text("int add(int a, int b) { return a + b; }\n\nint threshold() { return 5; }\n")
    done = ops.merge_continue(integ, "m2 resolved")
    assert done.ok and done.commit == _git(integ, "rev-parse", "HEAD")
    assert _git(integ, "log", "-1", "--format=%s") == "m2 resolved"
    assert len(_git(integ, "rev-list", "--parents", "-n", "1", "HEAD").split()) == 3
    assert _git(integ, "status", "--porcelain") == ""


def test_merge_abort(tmp_path: Path, ops: GitOps) -> None:
    _branch_with_edit(ops, tmp_path, "heal/r/a", "src/app.cpp", "return 3;", "return 4;")
    _branch_with_edit(ops, tmp_path, "heal/r/b", "src/app.cpp", "return 3;", "return 5;")
    integ = ops.create_worktree(tmp_path / "integ", "heal/r/integration", "heal/r/a")
    before = _git(integ, "rev-parse", "HEAD")
    assert not ops.merge(integ, "heal/r/b", "m").ok
    ops.merge_abort(integ)
    assert _git(integ, "rev-parse", "HEAD") == before
    assert _git(integ, "status", "--porcelain") == ""


def test_merge_unknown_ref_raises(tmp_path: Path, ops: GitOps) -> None:
    integ = ops.create_worktree(tmp_path / "integ", None, "main")
    with pytest.raises(ProcessError):
        ops.merge(integ, "no-such-branch", "m")


def test_renames_report_old_and_new_paths(tmp_path: Path, ops: GitOps) -> None:
    wt = ops.create_worktree(tmp_path / "wt", "heal/r/move", "main")
    _git(wt, "mv", f"{SVC}/src/app.cpp", f"{SVC}/src/moved.cpp")
    ops.commit_all(wt, "move app.cpp")
    both = [f"{SVC}/src/app.cpp", f"{SVC}/src/moved.cpp"]
    assert ops.changed_files(wt, "main") == both
    assert ops.diffstat(wt, "main").files == both


def _outer_repo(tmp_path: Path) -> Path:
    """A stand-in for the exercise repo that contains runs/ (never the real one)."""
    outer = tmp_path / "outer"
    outer.mkdir()
    for args in (("init", "-q", "-b", "main"), ("config", "user.email", "t@x.invalid"),
                 ("config", "user.name", "t"), ("config", "commit.gpgsign", "false")):
        _git(outer, *args)
    (outer / "README").write_text("outer\n")
    _git(outer, "add", "-A")
    _git(outer, "commit", "-q", "-m", "outer")
    return outer


def test_worktree_without_git_file_never_touches_outer_repo(tmp_path: Path, ops: GitOps) -> None:
    outer = _outer_repo(tmp_path)
    before = (_git(outer, "rev-parse", "HEAD"), _git(outer, "status", "--porcelain"))
    wt = ops.create_worktree(outer / "runs" / "r" / "worktrees" / "cand", "heal/r/cand", "main")
    (wt / ".git").unlink()  # the worktree lost its link to the sandbox repo
    (wt / SVC / "src" / "app.cpp").write_text("changed\n")
    patch = tmp_path / "p.patch"
    patch.write_text("")

    with pytest.raises(HealError, match="does not belong"):
        ops.commit_all(wt, "x")
    with pytest.raises(HealError):
        ops.apply_and_commit(wt, patch, "x")
    with pytest.raises(HealError):
        ops.merge(wt, "main", "x")
    with pytest.raises(HealError):
        ops.merge_continue(wt, "x")
    with pytest.raises(HealError):
        ops.merge_abort(wt)
    with pytest.raises(HealError):
        ops.diff(wt)
    # read-only queries cannot escape either: the ceiling stops discovery at the worktree
    assert not GitOps(outer).branch_exists("heal/r/cand")

    after_status = _git(outer, "status", "--porcelain")
    assert _git(outer, "rev-parse", "HEAD") == before[0]
    assert _git(outer, "ls-files") == "README"  # nothing was staged into the outer index
    assert after_status == "?? runs/"


def test_worktree_ops_refuse_a_non_repo_root(tmp_path: Path) -> None:
    outer = _outer_repo(tmp_path)
    fake_root = outer / "sandbox" / "repo"  # sandbox dir exists but is not a git repo
    fake_root.mkdir(parents=True)
    with pytest.raises(HealError):
        GitOps(fake_root).create_worktree(tmp_path / "wt", "heal/r/base", "main")
    with pytest.raises(HealError):
        GitOps(fake_root).remove_worktree(tmp_path / "wt")
    assert _git(outer, "branch", "--list", "heal/*") == ""


def test_commit_and_merge_on_protected_branch_refused(temp_repo: TempRepo, ops: GitOps) -> None:
    head = temp_repo.head()
    temp_repo.write(f"{SVC}/src/extra.cpp", "int e;\n")
    with pytest.raises(HealError, match="protected branch 'main'"):
        ops.commit_all(temp_repo.root, "on main")
    with pytest.raises(HealError, match="protected"):
        ops.merge(temp_repo.root, "main", "m")
    assert temp_repo.head() == head
    assert f"?? {SVC}/src/extra.cpp" in temp_repo.git("status", "--porcelain")
    # a differently named sandbox main is protected when configured
    temp_repo.git("branch", "trunk")
    custom = GitOps(temp_repo.root, protected_branches=("trunk",))
    assert custom.commit_all(temp_repo.root, "allowed on main here") != head
