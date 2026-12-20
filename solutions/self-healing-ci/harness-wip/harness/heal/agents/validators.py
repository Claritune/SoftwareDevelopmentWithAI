"""Validation rules for agent outputs (schema, coverage, ids, spec refs, paths...).

OWNER: dev-agents. Every rule is a small pure function that returns a list of
human-readable problem strings (empty = valid). ``gateway.accept`` is the public
entry point; it combines these rules per step and writes ``*.rejected.md``.

Conventions:

* **Spec refs** use the canonical form ``§<n>`` or ``§<n>.<m>`` (any depth), optionally
  followed by whitespace and free text (usually the section title), e.g.
  ``"§3 Status state machine"``. A ref resolves when the number matches a numbered
  heading (``## 3. Status state machine``, ``### 3.2 Title``) of the *service* spec
  (``cfg.paths.service_spec``). The title text is not compared.
* **Diff paths** are paths relative to the checkout root as printed by ``git diff``
  (``url-monitor-service/src/x.cpp``); allowed/read-only globs are relative to the
  service dir (``src/**``). ``**`` matches across directories, ``*`` within one.
* **Agent claims** (``verified``/``fixed`` keys anywhere in the JSON) are stripped
  before schema validation and reported in ``AcceptResult.notes``, never as
  problems (G3).
* **Notes vs problems**: rule functions return problems only. The one exception is
  the replaceable G1 check, whose informational items carry :data:`NOTE_PREFIX`
  (see :func:`is_note`); the gateway moves them into ``AcceptResult.notes``.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from heal.contracts.models import (
    Bug,
    BugClass,
    Cluster,
    Disposition,
    DispositionKind,
    DiffStat,
    FlakeReport,
    Hypothesis,
)
from heal.contracts.paths import SERVICE_SUBDIR

M = TypeVar("M", bound=BaseModel)

CLAIM_KEYS: frozenset[str] = frozenset({"verified", "fixed"})
NOTE_PREFIX = "note: "

_HEADING_RE = re.compile(r"^#{1,6}\s+(\d+(?:\.\d+)*)\.?(?:\s+(.*?))?\s*$")
_SPEC_REF_RE = re.compile(r"^§\s?(\d+(?:\.\d+)*)\.?(?:\s+.*)?$", re.DOTALL)
_GTEST_NAME_RE = re.compile(r"^[A-Za-z_][\w/]*\.[A-Za-z_][\w/]*$")
_DIFF_GIT_RE = re.compile(r"^diff --git a/(.+?) b/(.+)$")

# Required disposition field per kind (spec §5.3).
REQUIRED_FIELD: dict[DispositionKind, str | None] = {
    DispositionKind.BUG: "bug_id",
    DispositionKind.FLAKY: None,
    DispositionKind.ENVIRONMENT: "remediation",
    DispositionKind.EXPECTED: "spec_ref",
    DispositionKind.UNDETERMINED: "reason",
}
SPEC_REQUIRED_CLASSES: frozenset[BugClass] = frozenset({BugClass.REGRESSION, BugClass.TEST_DEFECT})


# ---------------------------------------------------------------------------
# Claims and schema
# ---------------------------------------------------------------------------


def strip_claims(data: object, path: str = "") -> tuple[object, list[str]]:
    """Remove every ``verified``/``fixed`` key (recursively). Returns the cleaned data
    and one note per removed key (JSON-path style, no prefix), in document order."""
    notes: list[str] = []
    if isinstance(data, dict):
        out: dict[str, object] = {}
        for key, value in data.items():
            here = f"{path}.{key}" if path else str(key)
            if str(key).lower() in CLAIM_KEYS:
                notes.append(f"ignored agent claim '{here}' (only verify/ decides)")
                continue
            out[key], sub = strip_claims(value, here)
            notes.extend(sub)
        return out, notes
    if isinstance(data, list):
        items: list[object] = []
        for i, value in enumerate(data):
            cleaned, sub = strip_claims(value, f"{path}[{i}]")
            items.append(cleaned)
            notes.extend(sub)
        return items, notes
    return data, notes


def validate_schema(data: object, cls: type[M], label: str = "output") -> tuple[M | None, list[str]]:
    """Parse ``data`` into ``cls``; on failure one problem per pydantic error."""
    try:
        return cls.model_validate(data), []
    except ValidationError as exc:
        problems = []
        for err in exc.errors():
            loc = ".".join(str(p) for p in err["loc"]) or "<root>"
            problems.append(f"schema: {label}: {loc}: {err['msg']}")
        return None, problems


# ---------------------------------------------------------------------------
# Coverage
# ---------------------------------------------------------------------------


def check_coverage(
    found: Sequence[str],
    expected: Sequence[str],
    known: Iterable[str],
    label: str = "cluster",
) -> list[str]:
    """Every expected id exactly once; no unknown ids; no known-but-out-of-scope ids.

    ``known`` is every id that exists in the run (e.g. all clusters); ids in ``known``
    but not in ``expected`` are out of this task's domain."""
    problems: list[str] = []
    counts = Counter(found)
    expected_set = set(expected)
    known_set = set(known)
    for cid in sorted(expected_set):
        if counts[cid] == 0:
            problems.append(f"coverage: missing {label} {cid}")
    for cid in sorted(c for c, n in counts.items() if n > 1):
        problems.append(f"coverage: duplicate {label} {cid} (appears {counts[cid]} times)")
    for cid in sorted(c for c in counts if c not in expected_set):
        if cid in known_set:
            problems.append(f"coverage: out-of-domain {label} {cid} (not part of this task)")
        else:
            problems.append(f"coverage: unknown {label} {cid}")
    return problems


# ---------------------------------------------------------------------------
# Spec references
# ---------------------------------------------------------------------------


def spec_sections(spec_text: str) -> dict[str, str]:
    """Numbered headings of a spec: ``{"3": "Status state machine", "3.2": ...}``."""
    sections: dict[str, str] = {}
    in_fence = False
    for line in spec_text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = _HEADING_RE.match(line)
        if m:
            sections.setdefault(m.group(1), (m.group(2) or "").strip())
    return sections


def parse_spec_ref(ref: str) -> str | None:
    """The section number of a canonical ref, or None if malformed."""
    m = _SPEC_REF_RE.match(ref.strip())
    return m.group(1) if m else None


def check_spec_ref(ref: str | None, sections: dict[str, str], where: str) -> list[str]:
    if ref is None:
        return []
    number = parse_spec_ref(ref)
    if number is None:
        return [f"spec_ref: {where}: {ref!r} is not in canonical form '§<n>[.<m>] [title]'"]
    if number not in sections:
        known = ", ".join(f"§{n}" for n in sorted(sections, key=_section_key))
        return [f"spec_ref: {where}: {ref!r} does not resolve to a spec section (known: {known})"]
    return []


def _section_key(number: str) -> tuple[int, ...]:
    return tuple(int(p) for p in number.split("."))


# ---------------------------------------------------------------------------
# Dispositions, bugs, flakiness
# ---------------------------------------------------------------------------


def _blank(value: str | None) -> bool:
    return value is None or not value.strip()


def check_disposition_fields(
    cluster_id: str, kind: DispositionKind, fields: dict[str, str | None], where: str,
    bug_field: str = "bug_id",
) -> list[str]:
    """The field required for ``kind`` is present and non-empty (spec §5.3).
    Analysts name the bug with ``bug_key`` instead of ``bug_id`` (``bug_field``)."""
    name = bug_field if kind is DispositionKind.BUG else REQUIRED_FIELD[kind]
    if name is not None and _blank(fields.get(name)):
        return [f"disposition: {where} {cluster_id}: kind '{kind.value}' requires '{name}'"]
    return []


def check_bugs(dispositions: Sequence[Disposition], bugs: Sequence[Bug]) -> list[str]:
    """Bug ids unique; spec_ref for regression/test_defect; disposition <-> bug.clusters
    consistency; masked_by refers to another existing bug; each bug has clusters."""
    problems: list[str] = []
    counts = Counter(b.id for b in bugs)
    for bid in sorted(b for b, n in counts.items() if n > 1):
        problems.append(f"bugs: duplicate bug id {bid}")
    bug_ids = set(counts)
    by_bug: dict[str, set[str]] = {b: set() for b in bug_ids}
    for d in dispositions:
        if d.kind is DispositionKind.BUG and d.bug_id is not None:
            if d.bug_id not in bug_ids:
                problems.append(f"bugs: cluster {d.cluster_id} maps to {d.bug_id}, which is not in bugs[]")
            else:
                by_bug[d.bug_id].add(d.cluster_id)
        elif d.kind is not DispositionKind.BUG and d.bug_id is not None:
            problems.append(f"bugs: cluster {d.cluster_id} has bug_id {d.bug_id} but kind '{d.kind.value}'")
    for bug in sorted(bugs, key=lambda b: bug_sort_key(b.id)):
        if bug.bug_class in SPEC_REQUIRED_CLASSES and _blank(bug.spec_ref):
            problems.append(f"bugs: {bug.id} has class '{bug.bug_class.value}' and requires spec_ref")
        if not bug.clusters:
            problems.append(f"bugs: {bug.id} has no clusters")
        listed = set(bug.clusters)
        mapped = by_bug.get(bug.id, set())
        for cid in sorted(listed - mapped):
            problems.append(f"bugs: {bug.id} lists cluster {cid}, but its disposition does not map it to {bug.id}")
        for cid in sorted(mapped - listed):
            problems.append(f"bugs: cluster {cid} maps to {bug.id}, but {bug.id}.clusters does not list it")
        if bug.masked_by is not None and (bug.masked_by == bug.id or bug.masked_by not in bug_ids):
            problems.append(f"bugs: {bug.id}.masked_by {bug.masked_by!r} must be another bug id")
    return problems


def bug_sort_key(bug_id: str) -> tuple[int, str]:
    tail = bug_id.removeprefix("B-")
    return (int(tail), bug_id) if tail.isdigit() else (1 << 30, bug_id)


def cluster_tests(cluster: Cluster) -> list[str]:
    """Test names (Suite.Name) a cluster refers to, from ``junit:<name>`` locations."""
    names = {loc.removeprefix("junit:") for loc in cluster.locations if loc.startswith("junit:")}
    return sorted(names)


def check_flaky(
    verdicts: Sequence[tuple[str, DispositionKind]],
    clusters: dict[str, Cluster],
    flake: FlakeReport | None,
    where: str,
) -> list[str]:
    """``flaky`` verdicts must agree with flake.json, in both directions.

    * ``flaky`` is accepted only if flake.json exists, was not skipped, and reports at
      least one of the cluster's tests as flaky.
    * A cluster whose every test flake.json reports as flaky must be ``flaky``
      (agents must not overrule the re-run count)."""
    problems: list[str] = []
    flaky_tests = {r.test for r in flake.results if r.flaky} if flake else set()
    skipped = flake is None or flake.skipped_reason is not None
    for cid, kind in verdicts:
        cluster = clusters.get(cid)
        if cluster is None:
            continue  # reported by coverage
        tests = cluster_tests(cluster)
        if kind is DispositionKind.FLAKY:
            if skipped:
                why = "flake.json is missing" if flake is None else f"flake check was skipped ({flake.skipped_reason})"
                problems.append(f"flaky: {where} {cid}: 'flaky' rejected because {why}")
            elif not any(t in flaky_tests for t in tests):
                problems.append(f"flaky: {where} {cid}: 'flaky' contradicts flake.json (no test of this cluster is flaky)")
        elif not skipped and tests and all(t in flaky_tests for t in tests):
            problems.append(
                f"flaky: {where} {cid}: flake.json reports {', '.join(tests)} as flaky, but kind is '{kind.value}'"
            )
    return problems


def check_hypotheses(hypotheses: Sequence[Hypothesis], where: str) -> list[str]:
    return [f"hypotheses: {where}: hypothesis {i + 1} has an empty statement"
            for i, h in enumerate(hypotheses) if _blank(h.statement)]


def check_gtest_names(tests: Sequence[str], where: str) -> list[str]:
    return [f"repro: {where}: {t!r} is not a GoogleTest full name 'Suite.Name'"
            for t in tests if not _GTEST_NAME_RE.match(t)]


# ---------------------------------------------------------------------------
# Diffs and paths
# ---------------------------------------------------------------------------


_C_ESCAPES: dict[str, int] = {
    "a": 0x07, "b": 0x08, "f": 0x0C, "n": 0x0A, "r": 0x0D, "t": 0x09, "v": 0x0B, "\\": 0x5C, '"': 0x22,
}
_HUNK_RE = re.compile(r"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")


def _unquote_c(text: str, start: int) -> tuple[str, int]:
    """Parse git's C-style quoted path starting at ``text[start] == '"'``.

    Returns the decoded path and the index after the closing quote. Octal escapes
    (``\\303\\251``) are bytes of a UTF-8 path."""
    out = bytearray()
    i = start + 1
    while i < len(text):
        c = text[i]
        if c == '"':
            return out.decode("utf-8", errors="replace"), i + 1
        if c == "\\" and i + 1 < len(text):
            nxt = text[i + 1]
            if nxt in "01234567":
                j = i + 1
                while j < len(text) and j < i + 4 and text[j] in "01234567":
                    j += 1
                out.append(int(text[i + 1:j], 8) & 0xFF)
                i = j
                continue
            if nxt in _C_ESCAPES:
                out.append(_C_ESCAPES[nxt])
            else:
                out += nxt.encode("utf-8")
            i += 2
            continue
        out += c.encode("utf-8")
        i += 1
    return out.decode("utf-8", errors="replace"), len(text)


def _header_path(raw: str) -> str | None:
    """Path of a ``---``/``+++``/``rename from`` value: unquoted, prefix-stripped,
    trailing tab removed; None for /dev/null."""
    raw = raw.rstrip("\n")
    path = _unquote_c(raw, 0)[0] if raw.startswith('"') else raw.split("\t", 1)[0]
    if path == "/dev/null":
        return None
    return path


def _strip_side(path: str, side: str) -> str:
    return path[2:] if path.startswith(side + "/") else path


def _diff_git_paths(rest: str) -> list[str]:
    """The two paths of ``diff --git <a> <b>`` (``rest`` is after ``diff --git ``)."""
    if rest.startswith('"'):
        a, i = _unquote_c(rest, 0)
        tail = rest[i:].lstrip(" ")
        b = _unquote_c(tail, 0)[0] if tail.startswith('"') else tail
        return [_strip_side(a, "a"), _strip_side(b, "b")]
    q = rest.find(' "b/')
    if q != -1:
        return [_strip_side(rest[:q], "a"), _strip_side(_unquote_c(rest, q + 1)[0], "b")]
    # unquoted, possibly with spaces: prefer the split where both sides name the same file
    if rest.startswith("a/") and (len(rest) - 5) % 2 == 0:
        half = (len(rest) - 5) // 2
        a, sep, b = rest[2:2 + half], rest[2 + half:5 + half], rest[5 + half:]
        if sep == " b/" and a == b:
            return [a, b]
    m = _DIFF_GIT_RE.match("diff --git " + rest)
    return [m.group(1), m.group(2)] if m else []


def _diff_lines(diff: str) -> Iterator[tuple[str, str]]:
    """Classify each line of a unified git diff as ("git", rest), ("old"/"new", path
    header), ("rename", path), ("hunk", header) or ("+"/"-"/" ", body).

    Body lines are recognized only inside a hunk, using the hunk header's line counts,
    so a removed line ``--x`` (shown as ``---x``) is never mistaken for a header."""
    old_left = new_left = 0
    for line in diff.splitlines():
        if old_left > 0 or new_left > 0:
            tag = line[:1]
            if tag == "-" and old_left > 0:
                old_left -= 1
                yield "-", line[1:]
                continue
            if tag == "+" and new_left > 0:
                new_left -= 1
                yield "+", line[1:]
                continue
            if tag in (" ", "") and old_left > 0 and new_left > 0:
                old_left -= 1
                new_left -= 1
                yield " ", line[1:]
                continue
            if tag == "\\":
                continue  # "\ No newline at end of file"
            old_left = new_left = 0  # malformed: leave the hunk
        if line.startswith("\\"):
            continue
        m = _HUNK_RE.match(line)
        if m:
            old_left = int(m.group(1)) if m.group(1) is not None else 1
            new_left = int(m.group(2)) if m.group(2) is not None else 1
            yield "hunk", line
        elif line.startswith("diff --git "):
            yield "git", line[len("diff --git "):]
        elif line.startswith("--- "):
            yield "old", line[4:]
        elif line.startswith("+++ "):
            yield "new", line[4:]
        elif line.startswith(("rename from ", "rename to ", "copy from ", "copy to ")):
            yield "rename", line.split(" ", 2)[2]


def diff_files(diff: str) -> list[str]:
    """Checkout-relative paths a unified git diff touches: both sides of ``diff --git``
    (plain or C-quoted), ``---``/``+++`` headers (except /dev/null) and rename/copy
    lines, so a quoted, non-ASCII or space-containing path is never missed."""
    files: set[str] = set()
    for kind, value in _diff_lines(diff):
        if kind == "git":
            files.update(p for p in _diff_git_paths(value) if p)
        elif kind in ("old", "new"):
            path = _header_path(value)
            if path:
                files.add(_strip_side(path, "a" if kind == "old" else "b"))
        elif kind == "rename":
            path = _header_path(value)
            if path:
                files.add(path)
    return sorted(files)


def diff_stat(diff: str) -> DiffStat:
    """Files plus added/removed lines, counted only inside hunks."""
    ins = dels = 0
    for kind, _ in _diff_lines(diff):
        if kind == "+":
            ins += 1
        elif kind == "-":
            dels += 1
    return DiffStat(files=diff_files(diff), insertions=ins, deletions=dels)


def normalized_diff(diff: str) -> str:
    """Whitespace-insensitive identity of a diff: changed lines only, all whitespace
    removed, per file. Two diffs with equal normal forms are the same change."""
    out: list[str] = []
    for kind, value in _diff_lines(diff):
        if kind == "git":
            out.append("file " + " ".join(_diff_git_paths(value)))
        elif kind in ("+", "-"):
            body = "".join(value.split())
            if body:
                out.append(kind + body)
    return "\n".join(out)


def glob_match(path: str, pattern: str) -> bool:
    """``**`` matches any number of path segments, ``*`` and ``?`` stay within one."""
    rx = ""
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            rx += r"(?:.*/)?"
            i += 3
        elif pattern.startswith("**", i):
            rx += r".*"
            i += 2
        elif pattern[i] == "*":
            rx += r"[^/]*"
            i += 1
        elif pattern[i] == "?":
            rx += r"[^/]"
            i += 1
        else:
            rx += re.escape(pattern[i])
            i += 1
    return re.fullmatch(rx, path) is not None


def check_paths(
    files: Sequence[str], allowed: Sequence[str], read_only: Sequence[str], where: str
) -> list[str]:
    """Each checkout-relative file must be inside the service dir, match an allowed
    glob and match no read-only glob."""
    problems: list[str] = []
    prefix = SERVICE_SUBDIR + "/"
    for f in files:
        if not f.startswith(prefix):
            problems.append(f"paths: {where}: {f} is outside {SERVICE_SUBDIR}/")
            continue
        rel = f[len(prefix):]
        if any(glob_match(rel, g) for g in read_only):
            problems.append(f"paths: {where}: {f} is read-only")
        elif not any(glob_match(rel, g) for g in allowed):
            problems.append(f"paths: {where}: {f} is not in the allowed paths ({', '.join(allowed)})")
    return problems


def check_repro_untouched(fix_files: Sequence[str], repro_files: Sequence[str], where: str) -> list[str]:
    touched = sorted(set(fix_files) & set(repro_files))
    return [f"repro: {where}: changes {f}, which belongs to the accepted repro" for f in touched]


def check_distinct_strategies(strategies: dict[int, str], where: str) -> list[str]:
    """Candidates' strategies must differ (case/whitespace-insensitive)."""
    seen: dict[str, int] = {}
    problems: list[str] = []
    for k in sorted(strategies):
        key = " ".join(strategies[k].lower().split())
        if key in seen:
            problems.append(f"strategy: {where}: cand-{k} repeats the strategy of cand-{seen[key]}")
        else:
            seen[key] = k
    return problems


def collapse_identical(diffs: dict[int, str]) -> tuple[list[int], dict[int, int]]:
    """Keep the lowest k of each group of whitespace-identical diffs.

    Returns (kept ks, {dropped k: kept k})."""
    by_norm: dict[str, int] = {}
    dropped: dict[int, int] = {}
    kept: list[int] = []
    for k in sorted(diffs):
        norm = normalized_diff(diffs[k])
        if norm in by_norm:
            dropped[k] = by_norm[norm]
        else:
            by_norm[norm] = k
            kept.append(k)
    return kept, dropped


def is_note(problem: str) -> bool:
    return problem.startswith(NOTE_PREFIX)
