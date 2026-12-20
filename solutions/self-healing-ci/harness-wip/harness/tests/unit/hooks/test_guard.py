"""The PreToolUse guard: hook JSON on stdin, exit 2 + stderr to block."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REAL_GUARD = Path(__file__).resolve().parents[4] / ".claude" / "hooks" / "guard.py"
REAL_SETTINGS = REAL_GUARD.parents[1] / "settings.json"


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    """A throwaway workspace with a copy of the guard in .claude/hooks/."""
    root = tmp_path / "ws"
    hooks = root / ".claude" / "hooks"
    hooks.mkdir(parents=True)
    shutil.copy(REAL_GUARD, hooks / "guard.py")
    for d in ("url-monitor-service/src", "sandbox/repo/url-monitor-service", "runs/r1/drafts/B-1/repro"):
        (root / d).mkdir(parents=True)
    return root


def run_guard(ws: Path, event: dict, enabled: bool = True) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k != "HEAL_GUARD"}
    if enabled:
        env["HEAL_GUARD"] = "1"
    return subprocess.run([sys.executable, str(ws / ".claude" / "hooks" / "guard.py")], input=json.dumps(event),
                          capture_output=True, text=True, env=env, cwd=ws)


def edit(path: str, ws: Path, tool: str = "Edit") -> dict:
    key = "notebook_path" if tool == "NotebookEdit" else "file_path"
    return {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {key: path}, "cwd": str(ws)}


def bash(cmd: str, ws: Path) -> dict:
    return {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": str(ws)}


@pytest.mark.parametrize("tool", ["Edit", "Write", "MultiEdit", "NotebookEdit"])
@pytest.mark.parametrize("rel", ["url-monitor-service/src/app.cpp", "sandbox/repo/url-monitor-service/src/app.cpp"])
def test_edits_of_protected_trees_are_blocked(ws, tool, rel):
    res = run_guard(ws, edit(str(ws / rel), ws, tool))
    assert res.returncode == 2
    assert "heal guard: editing" in res.stderr and "is blocked" in res.stderr


@pytest.mark.parametrize("tool", ["Edit", "Write", "MultiEdit", "NotebookEdit"])
@pytest.mark.parametrize("rel", [
    "runs/r1/agent/tasks/analyze-build.json",
    "runs/r1/state.json",
    "runs/r1/bugs/B-1/bug.json",
    "runs/r1/bugs/B-1/v3.json",
    "runs/r1/triage/clusters.json",
    "runs/r1/verify/B-1/cand-1/result.json",
    "runs/r1/agent/outx/fake.json",
])
def test_harness_owned_run_files_are_blocked(ws, tool, rel):
    res = run_guard(ws, edit(str(ws / rel), ws, tool))
    assert res.returncode == 2, rel
    assert "is harness-owned" in res.stderr


def test_relative_path_is_resolved_against_cwd(ws):
    res = run_guard(ws, edit("url-monitor-service/src/app.cpp", ws))
    assert res.returncode == 2


@pytest.mark.parametrize("rel", [
    "runs/r1/drafts/B-1/repro/url-monitor-service/tests/test_x.cpp",
    "runs/r1/agent/out/analyze-build.json",
    "runs/r1/agent/out/fix-B-1/cand-2.json",
    "runs/r1/agent/out/review/B-1.md",
    "harness/heal/agents/gateway.py",
    "url-monitor-service-notes.md",
])
def test_allowed_edits(ws, rel):
    res = run_guard(ws, edit(str(ws / rel), ws, "Write"))
    assert res.returncode == 0, res.stderr


@pytest.mark.parametrize("cmd", [
    "cmake -S url-monitor-service -B build",
    "/opt/homebrew/bin/cmake --build build",
    "cd url-monitor-service && ctest --output-on-failure",
    "bash url-monitor-service/scripts/ci.sh",
    "./scripts/ci.sh",
    "uv run python url-monitor-service/scripts/generate_load.py --seconds 10",
    "git commit -m x",
    "git -C sandbox/repo merge heal/x",
    "git checkout main",
    "git reset --hard HEAD~1",
    "git rebase main",
    "git stash",
    "git push origin main",
    "git switch -c x",
    "git branch -D heal/x",
    "git --no-pager -c core.pager=cat reset --hard",
    "uv run --project harness heal status && git reset --hard",
    "echo ok; cmake .",
    # gate-1 review: holes confirmed with the old guard
    "git branch -f main HEAD~1",
    "git restore --source=HEAD~1 url-monitor-service/src",
    "echo x > url-monitor-service/src/app.cpp",
    "uv run --project harness heal status $(git reset --hard)",
    "uv run --project harness heal status `git reset --hard`",
    'uv run --project harness heal status "$(git checkout main)"',
    "uv run --project harness heal status > url-monitor-service/src/app.cpp",
    # more destructive git
    "git update-ref refs/heads/main HEAD~1",
    "git clean -fdx",
    "git apply fix.patch",
    "git am 0001.patch",
    "git cherry-pick abc123",
    "git restore .",
    "git worktree add ../x main",
    "git worktree remove runs/r1/drafts/B-1/repro",
    "git worktree prune",
    "git rm url-monitor-service/src/app.cpp",
    "git mv a b",
    "git branch -D heal/x",
    "git branch -d heal/x",
    "git branch -m old new",
    "git branch --force main HEAD~1",
    "git branch --delete heal/x",
    "git -c alias.x=reset x --hard",
    "git config alias.x reset",
    # writes into protected paths
    "tee url-monitor-service/src/app.cpp < x",
    "echo x | tee -a sandbox/repo/url-monitor-service/src/app.cpp",
    "cp /tmp/x url-monitor-service/src/app.cpp",
    "cp -r /tmp/x -t url-monitor-service/src",
    "mv url-monitor-service/src/app.cpp /tmp/",
    "mv /tmp/app.cpp url-monitor-service/src/app.cpp",
    "rm url-monitor-service/src/app.cpp",
    "rm -rf sandbox",
    "rm -rf runs/r1/bugs",
    "sed -i '' 's/a/b/' url-monitor-service/src/app.cpp",
    "sed -i.bak -e 's/a/b/' sandbox/repo/url-monitor-service/src/app.cpp",
    "cat out.json > runs/r1/agent/tasks/fix-B-1.json",
    "echo '{}' >> runs/r1/bugs/B-1/v3.json",
    "cd url-monitor-service && echo x > src/app.cpp",
    "printf x 2> url-monitor-service/err.txt",
    "echo x &> url-monitor-service/out.txt",
    # command position through wrappers / interpreters
    "FOO=1 cmake --build build",
    "env CC=clang cmake -S . -B build",
    "sudo -u me ctest",
    "time ctest -j4",
    "exec ./scripts/ci.sh",
    "sh url-monitor-service/scripts/ci.sh --no-load",
    "zsh -x ./scripts/ci.sh",
    "python3 url-monitor-service/scripts/generate_load.py",
    "python url-monitor-service/scripts/generate_load.py --seed 1",
    "uv run --with requests python url-monitor-service/scripts/generate_load.py",
    "bash -c 'cmake -S . -B build'",
    "eval cmake .",
    "ls $(ctest -N)",
    "(cd url-monitor-service && ctest)",
])
def test_blocked_bash(ws, cmd):
    res = run_guard(ws, bash(cmd, ws))
    assert res.returncode == 2, cmd
    assert "heal guard:" in res.stderr


@pytest.mark.parametrize("cmd", [
    "uv run --project harness heal start",
    "uv run --project harness heal accept repro",
    "uv run --project harness heal log grep --event check_crashed",
    "uv run --project harness heal db query \"SELECT count(*) FROM monitors; \"",
    "git status",
    "git log --oneline -5",
    "git diff HEAD",
    "git branch -a",
    "cat url-monitor-service/CMakeLists.txt",
    "ls build/cmake_install.cmake",
    "uv run --project harness pytest harness/tests -q",
    # gate-1 review: false blocks of the old guard
    "grep -rn cmake harness/heal",
    "cat url-monitor-service/scripts/ci.sh",
    "pytest -k ctest",
    "uv run --project harness pytest harness -k 'cmake or ctest' -q",
    "rg generate_load.py url-monitor-service/scripts",
    "head -50 url-monitor-service/scripts/generate_load.py",
    "echo 'run cmake later' > /tmp/note.txt",
    # read-only git
    "git show HEAD:url-monitor-service/src/app.cpp",
    "git rev-parse main",
    "git ls-files url-monitor-service",
    "git worktree list",
    "git branch",
    "git branch -vv --list 'heal/*'",
    "git -C sandbox/repo log --oneline main",
    "git diff --stat HEAD~1",
    # the heal CLI, with harmless redirections of fds
    "uv run --project harness heal log grep --event check_crashed 2>&1 | head -20",
    "uv run --project harness heal next",
    # writes where agents may write
    "cat <<'EOF' > runs/r1/agent/out/analyze-build.json\n{\"x\": \"cmake\"}\nEOF",
    "cp /tmp/t.cpp runs/r1/drafts/B-1/repro/url-monitor-service/tests/t.cpp",
    "sed -i '' 's/a/b/' runs/r1/drafts/B-1/cand-1/url-monitor-service/src/app.cpp",
    "rm runs/r1/agent/out/fix-B-1/cand-3.json",
    "cat url-monitor-service/src/app.cpp > /tmp/copy.cpp",
    "cp url-monitor-service/src/app.cpp /tmp/",
])
def test_allowed_bash(ws, cmd):
    res = run_guard(ws, bash(cmd, ws))
    assert res.returncode == 0, (cmd, res.stderr)


def test_disabled_by_default(ws):
    res = run_guard(ws, edit(str(ws / "url-monitor-service/src/app.cpp"), ws), enabled=False)
    assert res.returncode == 0 and res.stderr == ""
    res = run_guard(ws, bash("cmake .", ws), enabled=False)
    assert res.returncode == 0


def test_flag_file_enables(ws):
    (ws / ".claude" / "hooks" / "guard.enabled").touch()
    res = run_guard(ws, bash("ctest", ws), enabled=False)
    assert res.returncode == 2


def test_other_tools_and_bad_input_pass(ws):
    assert run_guard(ws, {"tool_name": "Read", "tool_input": {"file_path": str(ws / "url-monitor-service/x")}}).returncode == 0
    res = subprocess.run([sys.executable, str(ws / ".claude/hooks/guard.py")], input="not json",
                         capture_output=True, text=True, env={**os.environ, "HEAL_GUARD": "1"})
    assert res.returncode == 0


def test_settings_wire_the_guard_and_it_is_disabled_in_the_repo():
    settings = json.loads(REAL_SETTINGS.read_text())
    (entry,) = settings["hooks"]["PreToolUse"]
    assert set(entry["matcher"].split("|")) == {"Edit", "Write", "MultiEdit", "NotebookEdit", "Bash"}
    assert entry["hooks"][0]["command"].endswith('/.claude/hooks/guard.py"')
    assert not (REAL_GUARD.parent / "guard.enabled").exists()
