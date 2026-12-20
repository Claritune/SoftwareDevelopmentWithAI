#!/usr/bin/env python3
"""heal G1 guard: Claude Code PreToolUse hook (owner: dev-agents).

Reads the hook JSON on stdin and exits 2 (stderr = reason, shown to the model) to
block a tool call; exits 0 to allow it.

Protected paths, for the workspace this file lives in (``<ws>/.claude/hooks/guard.py``):

* ``<ws>/url-monitor-service/**`` and ``<ws>/sandbox/repo/**`` (the real service and
  the sandbox repo: they change only through harness branches);
* ``<ws>/runs/**`` except ``runs/<id>/agent/out/**`` and ``runs/<id>/drafts/**``
  (task files, bugs/, verify/, state.json... are written by the harness only).

Blocked:

* Edit / Write / MultiEdit / NotebookEdit of a protected path.
* Bash, per command segment (``;`` ``&&`` ``||`` ``|`` ``&`` newline, subshells, and
  every ``$(...)`` / backtick / ``<(...)`` body, which is checked as a command too):

  - ``cmake``, ``ctest``, ``ci.sh``, ``generate_load.py`` **in command position**: the
    first word after ``VAR=x`` assignments and ``sudo``/``env``/``time``/``exec``/
    ``nohup``/``command``/``nice``/``timeout``; ``bash|sh|zsh <path>/ci.sh``;
    ``python* <path>/generate_load.py``; ``uv run [opts] <cmd>``; ``bash -c '<cmd>'``
    and ``eval`` are checked recursively. Mentions as arguments
    (``grep -rn cmake``, ``cat scripts/ci.sh``, ``pytest -k ctest``) are allowed.
  - git commands that change refs, the index or the work tree: commit, merge,
    checkout, switch, reset, rebase, stash, push, pull, revert, cherry-pick, am,
    apply, clean, restore, rm, mv, update-ref, symbolic-ref, filter-branch,
    ``worktree`` (anything but ``list``), ``branch`` with -f/-d/-D/-m/-M/-c/-C/
    --force/--delete/--move/--copy, and alias definitions (``git -c alias.*``,
    ``git config alias.*``). Read-only git (status, log, diff, show, rev-parse,
    ls-files, worktree list, plain branch listing) is allowed.
  - writes into protected paths: redirections (``>``, ``>>``, ``&>``...), ``tee``,
    ``cp``/``install``/``ln`` destinations, ``mv``/``rm``/``rmdir``/``touch``/
    ``truncate``/``mkdir`` operands, ``sed -i``/``perl -i`` files, ``dd of=``.
    ``rm``/``mv`` of a directory that *contains* a protected root is blocked too.

  A segment starting with ``uv run --project harness heal`` is exempt, unless it
  contains a command substitution, backticks or a redirection.

DISABLED BY DEFAULT. The hook is wired in ``.claude/settings.json`` but only acts when
``HEAL_GUARD=1`` is set in the environment or the flag file
``.claude/hooks/guard.enabled`` exists. The lead enables it at Gate 2 with
``touch .claude/hooks/guard.enabled`` (disable: delete the file).

Standard library only; Python 3.9+.
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from typing import List, Optional, Tuple

HOOK_DIR = os.path.dirname(os.path.realpath(__file__))
WORKSPACE = os.path.dirname(os.path.dirname(HOOK_DIR))
FLAG_FILE = os.path.join(HOOK_DIR, "guard.enabled")
PROTECTED_ROOTS = ("url-monitor-service", os.path.join("sandbox", "repo"), "runs")
RUNS_WRITABLE = ("*/agent/out", "*/agent/out/*", "*/drafts", "*/drafts/*")  # relative to <ws>/runs
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
HEAL_PREFIX = ["uv", "run", "--project", "harness", "heal"]
HEAL_PREFIX_TEXT = " ".join(HEAL_PREFIX)
MAX_DEPTH = 8

WRAPPERS = {"sudo", "env", "time", "exec", "nohup", "command", "nice", "builtin", "xargs"}
WRAPPER_OPTS_WITH_ARG = {"-u", "-g", "-C", "-n", "-p", "-U", "-E", "-I", "-L", "-P", "-s", "-S"}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "fish"}
BLOCKED_COMMANDS = {"cmake": "cmake", "ctest": "ctest", "ci.sh": "ci.sh", "generate_load.py": "generate_load.py"}
GIT_BLOCKED = {
    "commit", "merge", "checkout", "switch", "reset", "rebase", "stash", "push", "pull", "revert",
    "cherry-pick", "am", "apply", "clean", "restore", "rm", "mv", "update-ref", "symbolic-ref",
    "filter-branch", "replace", "notes", "gc", "prune", "fast-import", "read-tree", "update-index",
    "checkout-index", "commit-tree",
}
GIT_OPTS_WITH_ARG = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"}
BRANCH_DESTRUCTIVE_LONG = {"--force", "--delete", "--move", "--copy", "--set-upstream-to", "--unset-upstream",
                           "--edit-description"}
BRANCH_DESTRUCTIVE_SHORT = set("fdDmMcCu")
UV_OPTS_WITH_ARG = {"--project", "--directory", "--with", "--with-requirements", "--python", "-p", "--package",
                    "--extra", "--group", "--env-file", "--index", "--index-url", "--extra-index-url", "--from"}
_PYTHON_RE = re.compile(r"^python(\d+(\.\d+)?)?$")
_ASSIGNMENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def enabled() -> bool:
    return os.environ.get("HEAL_GUARD") == "1" or os.path.isfile(FLAG_FILE)


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------


def _resolve(path: str, cwd: str) -> str:
    path = os.path.expanduser(path)
    if not os.path.isabs(path):
        path = os.path.join(cwd, path)
    return os.path.realpath(path)


def _inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root + os.sep)


def protected_reason(path: str, cwd: str) -> Optional[str]:
    """Why writing `path` is blocked, or None. `path` may be relative to `cwd`."""
    target = _resolve(path, cwd)
    ws = os.path.realpath(WORKSPACE)
    for sub in PROTECTED_ROOTS:
        root = os.path.join(ws, sub)
        if not _inside(target, root):
            continue
        if sub == "runs":
            rel = os.path.relpath(target, root).replace(os.sep, "/")
            if any(fnmatchcase(rel, pat) for pat in RUNS_WRITABLE):
                return None
            return (f"{target} is harness-owned: under runs/ agents write only runs/<id>/agent/out/** "
                    "and their draft worktrees runs/<id>/drafts/**")
        return (f"{target} is inside {sub}/, which changes only through harness branches "
                "(edit your draft worktree under runs/<id>/drafts/ instead)")
    return None


def contains_protected_root(path: str, cwd: str) -> Optional[str]:
    """For rm/mv: `path` is an ancestor of a protected root (e.g. `rm -rf sandbox`)."""
    target = _resolve(path, cwd)
    ws = os.path.realpath(WORKSPACE)
    for sub in PROTECTED_ROOTS:
        root = os.path.join(ws, sub)
        if root != target and _inside(root, target):
            return f"{target} contains {sub}/"
    return None


def check_edit(tool_input: dict, cwd: str) -> Optional[str]:
    target = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not isinstance(target, str) or not target:
        return None
    why = protected_reason(target, cwd)
    return f"heal guard: editing is blocked: {why}" if why else None


# ---------------------------------------------------------------------------
# Shell lexing (enough of POSIX sh to find command words, redirections and
# substitutions; quoting is honoured, expansions are not performed)
# ---------------------------------------------------------------------------


@dataclass
class Segment:
    words: List[str] = field(default_factory=list)
    redirects: List[str] = field(default_factory=list)  # write/read targets of > >> < &> ...
    has_subst: bool = False
    raw: str = ""


def _capture_parens(cmd: str, i: int) -> Tuple[str, int]:
    """`cmd[i]` is just after an opening '('; return the body and the index after ')'."""
    depth, j, quote = 1, i, ""
    while j < len(cmd):
        c = cmd[j]
        if quote:
            if c == "\\" and quote == '"':
                j += 2
                continue
            if c == quote:
                quote = ""
        elif c in "'\"":
            quote = c
        elif c == "\\":
            j += 2
            continue
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return cmd[i:j], j + 1
        j += 1
    return cmd[i:], len(cmd)


def _capture_backtick(cmd: str, i: int) -> Tuple[str, int]:
    """`cmd[i]` is just after an opening backtick."""
    j = i
    while j < len(cmd):
        if cmd[j] == "\\":
            j += 2
            continue
        if cmd[j] == "`":
            return cmd[i:j], j + 1
        j += 1
    return cmd[i:], len(cmd)


def lex(cmd: str) -> Tuple[List[Segment], List[str]]:
    """Split a command line into simple-command segments and substitution bodies."""
    segments: List[Segment] = []
    subs: List[str] = []
    cur = Segment()
    word: Optional[str] = None
    pending_redirect = False
    skip_next_word = False  # here-string / here-doc delimiter
    heredocs: List[Tuple[str, bool]] = []
    seg_start = 0
    i, n = 0, len(cmd)

    def flush() -> None:
        nonlocal word, pending_redirect, skip_next_word
        if word is None:
            return
        if skip_next_word:
            skip_next_word = False
        elif pending_redirect:
            cur.redirects.append(word)
            pending_redirect = False
        else:
            cur.words.append(word)
        word = None

    def end_segment(at: int) -> None:
        nonlocal cur, seg_start
        flush()
        cur.raw = cmd[seg_start:at].strip()
        if cur.words or cur.redirects or cur.has_subst:
            segments.append(cur)
        cur = Segment()
        seg_start = at

    while i < n:
        c = cmd[i]
        if c in " \t":
            flush()
            i += 1
        elif c == "\n":
            end_segment(i)
            i += 1
            for delim, strip_tabs in heredocs:  # skip here-document bodies
                while i < n:
                    eol = cmd.find("\n", i)
                    line = cmd[i:eol if eol != -1 else n]
                    i = eol + 1 if eol != -1 else n
                    if (line.lstrip("\t") if strip_tabs else line) == delim:
                        break
            heredocs = []
            seg_start = i
        elif c in ";&|()":
            if c == "&" and cmd.startswith("&>", i):  # &> / &>> redirect stdout+stderr
                flush()
                pending_redirect = True
                i += 3 if cmd.startswith("&>>", i) else 2
                continue
            end_segment(i)
            i += 2 if cmd[i:i + 2] in ("&&", "||", ";;", "|&") else 1
            seg_start = i
        elif c in "<>":
            if word is not None and word.isdigit():
                word = None  # file-descriptor number (2>file)
            else:
                flush()
            if cmd.startswith("<(", i) or cmd.startswith(">(", i):  # process substitution
                body, i = _capture_parens(cmd, i + 2)
                subs.append(body)
                cur.has_subst = True
                continue
            if cmd.startswith("<<<", i):
                skip_next_word = True
                i += 3
                continue
            if cmd.startswith("<<", i):
                strip_tabs = cmd.startswith("<<-", i)
                i += 3 if strip_tabs else 2
                while i < n and cmd[i] in " \t":
                    i += 1
                m = re.match(r"""(['"]?)([^\s;&|<>'"]+)\1""", cmd[i:])
                if m:
                    heredocs.append((m.group(2), strip_tabs))
                    i += m.end()
                continue
            op = cmd[i:i + 2]
            if op in (">&", "<&"):
                m = re.match(r"[<>]&(\d+|-)", cmd[i:])
                if m:  # fd duplication, not a file
                    i += m.end()
                    continue
                i += 2
            elif op in (">>", ">|", "<>"):
                i += 2
            else:
                i += 1
            pending_redirect = True
        elif c == "'":
            j = cmd.find("'", i + 1)
            j = n if j == -1 else j
            word = (word or "") + cmd[i + 1:j]
            i = j + 1
        elif c == '"':
            j = i + 1
            buf = ""
            while j < n and cmd[j] != '"':
                if cmd[j] == "\\" and j + 1 < n:
                    buf += cmd[j + 1]
                    j += 2
                elif cmd.startswith("$(", j):
                    body, j = _capture_parens(cmd, j + 2)
                    subs.append(body)
                    cur.has_subst = True
                    buf += "$(" + body + ")"
                elif cmd[j] == "`":
                    body, j = _capture_backtick(cmd, j + 1)
                    subs.append(body)
                    cur.has_subst = True
                    buf += "`" + body + "`"
                else:
                    buf += cmd[j]
                    j += 1
            word = (word or "") + buf
            i = j + 1
        elif c == "\\":
            if i + 1 < n and cmd[i + 1] != "\n":
                word = (word or "") + cmd[i + 1]
            i += 2
        elif cmd.startswith("$(", i):
            body, i = _capture_parens(cmd, i + 2)
            subs.append(body)
            cur.has_subst = True
            word = (word or "") + "$(" + body + ")"
        elif c == "`":
            body, i = _capture_backtick(cmd, i + 1)
            subs.append(body)
            cur.has_subst = True
            word = (word or "") + "`" + body + "`"
        elif c == "#" and word is None:
            j = cmd.find("\n", i)
            i = n if j == -1 else j
        else:
            word = (word or "") + c
            i += 1
    end_segment(n)
    return segments, subs


# ---------------------------------------------------------------------------
# Bash rules
# ---------------------------------------------------------------------------


def _strip_wrappers(words: List[str]) -> List[str]:
    """Drop leading VAR=x assignments and wrapper commands (with their options)."""
    i = 0
    while i < len(words):
        w = words[i]
        if _ASSIGNMENT_RE.match(w):
            i += 1
            continue
        base = os.path.basename(w)
        if base in WRAPPERS:
            i += 1
            while i < len(words) and (words[i].startswith("-") or _ASSIGNMENT_RE.match(words[i])):
                i += 2 if words[i] in WRAPPER_OPTS_WITH_ARG else 1
            continue
        if base == "timeout":
            i += 1
            while i < len(words) and words[i].startswith("-"):
                i += 2 if words[i] in ("-s", "--signal", "-k", "--kill-after") else 1
            i += 1  # duration
            continue
        break
    return words[i:]


def _operands(args: List[str]) -> List[str]:
    out: List[str] = []
    after_dashdash = False
    for a in args:
        if not after_dashdash and a == "--":
            after_dashdash = True
        elif after_dashdash or not a.startswith("-") or a == "-":
            out.append(a)
    return out


def _git_violation(args: List[str]) -> Optional[str]:
    j = 0
    while j < len(args) and args[j].startswith("-"):
        opt = args[j]
        if opt == "-c" and j + 1 < len(args) and args[j + 1].lower().startswith("alias."):
            return "git -c alias.*"
        j += 2 if opt in GIT_OPTS_WITH_ARG else 1
    if j >= len(args):
        return None
    sub, rest = args[j], args[j + 1:]
    if sub in GIT_BLOCKED:
        return f"git {sub}"
    if sub == "worktree":
        action = next((a for a in rest if not a.startswith("-")), "")
        return None if action == "list" else f"git worktree {action}".rstrip()
    if sub == "branch":
        for a in rest:
            if a == "--":
                break
            if a.startswith("--"):
                if a.split("=", 1)[0] in BRANCH_DESTRUCTIVE_LONG:
                    return f"git branch {a}"
            elif a.startswith("-") and set(a[1:]) & BRANCH_DESTRUCTIVE_SHORT:
                return f"git branch {a}"
        return None
    if sub == "config" and any(a.lower().startswith("alias.") for a in rest) and len(_operands(rest)) >= 2:
        return "git config alias.*"
    return None


def _write_targets(base: str, args: List[str]) -> Tuple[List[str], List[str]]:
    """(paths written, paths removed/moved away) by a file-manipulating command."""
    ops = _operands(args)
    if base == "tee":
        return ops, []
    if base in ("cp", "install", "ln", "rsync"):
        for k, a in enumerate(args):
            if a in ("-t", "--target-directory") and k + 1 < len(args):
                return [args[k + 1]], []
            if a.startswith("--target-directory="):
                return [a.split("=", 1)[1]], []
        return ops[-1:], []
    if base == "mv":
        return ops[-1:], ops[:-1]
    if base in ("rm", "rmdir", "unlink", "shred"):
        return [], ops
    if base in ("touch", "truncate", "mkdir", "chmod", "chown"):
        return ops, []
    if base in ("sed", "gsed", "perl"):
        if any(a == "--in-place" or a.startswith("--in-place=") or re.match(r"^-[a-zA-Z]*i", a) for a in args):
            return ops, []
        return [], []
    if base == "dd":
        return [a[3:] for a in args if a.startswith("of=")], []
    return [], []


def _command_violation(words: List[str], cwd: str, depth: int) -> Optional[str]:
    words = _strip_wrappers(words)
    if not words:
        return None
    base = os.path.basename(words[0])
    args = words[1:]
    if base in BLOCKED_COMMANDS:
        return f"`{BLOCKED_COMMANDS[base]}`"
    if base in SHELLS:
        for k, a in enumerate(args):
            if a == "-c" or (a.startswith("-") and not a.startswith("--") and "c" in a[1:]):
                return check_bash(args[k + 1], cwd, depth + 1) if k + 1 < len(args) else None
            if not a.startswith("-"):
                return f"`{os.path.basename(a)}`" if os.path.basename(a) in BLOCKED_COMMANDS else None
        return None
    if base == "eval":
        return check_bash(" ".join(args), cwd, depth + 1)
    if _PYTHON_RE.match(base):
        script = next((a for a in args if not a.startswith("-")), None)
        if "-c" in args or "-m" in args:
            script = None
        if script and os.path.basename(script) in ("generate_load.py", "ci.sh"):
            return f"`{os.path.basename(script)}`"
        return None
    if base == "uv" and args and args[0] == "run":
        k = 1
        while k < len(args) and args[k].startswith("-"):
            k += 1 if "=" in args[k] or args[k] not in UV_OPTS_WITH_ARG else 2
        return _command_violation(args[k:], cwd, depth + 1) if k < len(args) else None
    if base == "git":
        hit = _git_violation(args)
        return f"`{hit}`" if hit else None
    written, removed = _write_targets(base, args)
    for path in written:
        why = protected_reason(path, cwd)
        if why:
            return f"`{base}` writing {why}"
    for path in removed:
        why = protected_reason(path, cwd) or contains_protected_root(path, cwd)
        if why:
            return f"`{base}` removing/moving {why}"
    return None


def _is_heal(seg: Segment) -> bool:
    return seg.words[:len(HEAL_PREFIX)] == HEAL_PREFIX and not seg.has_subst and not seg.redirects


def check_bash(command: str, cwd: Optional[str] = None, depth: int = 0) -> Optional[str]:
    """The block reason for a Bash command line, or None to allow."""
    cwd = cwd or WORKSPACE
    if depth > MAX_DEPTH:
        return "heal guard: command nesting too deep to check"
    segments, subs = lex(command)
    for body in subs:
        hit = check_bash(body, cwd, depth + 1)
        if hit:
            return hit
    for seg in segments:
        words = _strip_wrappers(seg.words)
        if words and words[0] == "cd":
            target = next((a for a in words[1:] if not a.startswith("-")), os.path.expanduser("~"))
            cwd = _resolve(target, cwd)
        if _is_heal(seg):
            continue
        for target in seg.redirects:
            if target and target != "/dev/null":
                why = protected_reason(target, cwd)
                if why:
                    return f"heal guard: redirection is blocked: {why}. Blocked segment: {seg.raw[:200]}"
        hit = _command_violation(seg.words, cwd, depth)
        if hit and hit.startswith("heal guard:"):
            return hit
        if hit:
            return (f"heal guard: {hit} is blocked: the harness runs builds, tests, CI and git, and owns "
                    f"protected paths (use `{HEAL_PREFIX_TEXT} <step>`). Blocked segment: {seg.raw[:200]}")
    return None


def decide(event: dict) -> Optional[str]:
    """The block reason for a hook event, or None to allow."""
    tool = event.get("tool_name", "")
    tool_input = event.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        return None
    cwd = str(event.get("cwd") or os.getcwd())
    if tool in EDIT_TOOLS:
        return check_edit(tool_input, cwd)
    if tool == "Bash":
        cmd = tool_input.get("command")
        return check_bash(cmd, cwd) if isinstance(cmd, str) else None
    return None


def main() -> int:
    if not enabled():
        return 0
    try:
        event = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0  # nothing we can check
    if not isinstance(event, dict):
        return 0
    reason = decide(event)
    if reason:
        sys.stderr.write(reason + "\n")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
