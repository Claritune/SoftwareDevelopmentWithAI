"""G1 check: the workspace's real service tree and the sandbox's main branch are
unchanged since `heal start`.

Mechanism (cheap, testable):

* **Service tree.** At `heal start` the harness records a manifest
  ``{relative path: sha256}`` of every file under ``url-monitor-service/`` except
  build output, tool caches (:data:`EXCLUDED_DIRS`) and files the service's own
  ``.gitignore`` ignores (plus :data:`ALWAYS_IGNORED`: the runtime DB and logs), so a
  stray ``url_monitor.db`` never rejects an accept. Every ``heal accept`` recomputes
  the manifest and lists added, removed and modified files.
* **Sandbox main.** ``RunState.sandbox_main_commit`` (recorded by start) must still
  equal ``git -C <sandbox repo> rev-parse <cfg.sandbox_main>``.

* :func:`record_service_fingerprint` — called once from ``pipeline.start``.
* :func:`check_service_unchanged` — called by ``gateway.accept`` (via
  ``gateway.G1_CHECK``, replaceable for tests or a different mechanism). Returns
  problems; informational items carry ``validators.NOTE_PREFIX``.
"""

from __future__ import annotations

import fnmatch
import hashlib
from pathlib import Path

from heal.contracts.paths import RunPaths
from heal.core import procs
from heal.core.config import HealConfig
from heal.core.errors import HealError
from heal.core.io import read_json, write_json
from heal.core.state import StateStore

from .validators import NOTE_PREFIX

EXCLUDED_DIRS: frozenset[str] = frozenset(
    {"build", "ci-artifacts", ".venv", "__pycache__", ".git", ".pytest_cache", ".cache", ".mypy_cache"}
)
ALWAYS_IGNORED: tuple[str, ...] = ("url_monitor.db", "*.db", "*.db-journal", "*.db-wal", "*.db-shm", "logs/")
FINGERPRINT_FILE = "service-fingerprint.json"


def fingerprint_path(run: RunPaths) -> Path:
    return run.service_fingerprint


def ignore_patterns(service: Path) -> list[str]:
    """:data:`ALWAYS_IGNORED` plus the non-comment, non-negated lines of the
    service's top-level ``.gitignore``."""
    patterns = list(ALWAYS_IGNORED)
    gi = service / ".gitignore"
    if gi.is_file():
        for line in gi.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line and not line.startswith(("#", "!")):
                patterns.append(line)
    return patterns


def is_ignored(rel: str, is_dir: bool, patterns: list[str]) -> bool:
    """Simplified gitignore semantics over a service-relative POSIX path:
    a trailing ``/`` matches directories only; a pattern without an inner ``/``
    matches the basename at any depth; otherwise it is anchored to the service dir."""
    name = rel.rsplit("/", 1)[-1]
    for pat in patterns:
        dir_only = pat.endswith("/")
        pat = pat.rstrip("/")
        if not pat or (dir_only and not is_dir):
            continue
        if "/" in pat:
            if fnmatch.fnmatchcase(rel, pat.lstrip("/")):
                return True
        elif fnmatch.fnmatchcase(name, pat):
            return True
    return False


def _ignored_file(rel: str, patterns: list[str]) -> bool:
    """The file, or one of its parent directories, is ignored."""
    parts = rel.split("/")
    dirs = ("/".join(parts[:i]) for i in range(1, len(parts)))
    return is_ignored(rel, False, patterns) or any(
        d.rsplit("/", 1)[-1] in EXCLUDED_DIRS or is_ignored(d, True, patterns) for d in dirs)


def service_manifest(service: Path) -> dict[str, str]:
    """``{posix relative path: sha256}`` of the service tree, sorted by path."""
    manifest: dict[str, str] = {}
    if not service.is_dir():
        return manifest
    patterns = ignore_patterns(service)
    stack = [service]
    while stack:
        d = stack.pop()
        for p in d.iterdir():
            rel = p.relative_to(service).as_posix()
            if p.is_dir() and not p.is_symlink():
                if p.name in EXCLUDED_DIRS or p.name.startswith("build") or is_ignored(rel, True, patterns):
                    continue
                stack.append(p)
            elif p.is_file() and not is_ignored(rel, False, patterns):
                manifest[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return dict(sorted(manifest.items()))


def record_service_fingerprint(cfg: HealConfig, run: RunPaths) -> Path:
    return write_json(fingerprint_path(run), service_manifest(cfg.paths.service))


def sandbox_main_head(cfg: HealConfig) -> str | None:
    """Commit ``cfg.sandbox_main`` points to in the sandbox repo (None if unresolvable)."""
    repo = cfg.paths.sandbox_repo
    if not repo.is_dir():
        return None
    try:
        res = procs.run(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"{cfg.sandbox_main}^{{commit}}"],
                        repo, timeout=30)
    except (HealError, OSError):
        return None
    return res.output.strip() if res.ok and res.output.strip() else None


def check_sandbox_main(cfg: HealConfig, run: RunPaths) -> list[str]:
    """Problem if the sandbox main branch moved since heal start."""
    if not run.state.is_file():
        return []
    recorded = StateStore(run).state.sandbox_main_commit
    if recorded is None:
        return [f"{NOTE_PREFIX}G1 sandbox main not checked: no sandbox_main_commit recorded at heal start"]
    current = sandbox_main_head(cfg)
    if current == recorded:
        return []
    return [f"G1: sandbox branch {cfg.sandbox_main} moved since heal start "
            f"(recorded {recorded[:12]}, now {current[:12] if current else 'unresolvable'}); "
            "the harness never changes it"]


def check_service_unchanged(cfg: HealConfig, run: RunPaths) -> list[str]:
    """Problems if the main checkout's service tree differs from the recorded manifest
    or the sandbox main branch moved. Without a recorded manifest that part cannot
    run: one note, no problem."""
    problems = check_sandbox_main(cfg, run)
    path = fingerprint_path(run)
    if not path.is_file():
        return problems + [f"{NOTE_PREFIX}G1 not checked: no service fingerprint recorded at heal start"]
    recorded = read_json(path)
    assert isinstance(recorded, dict)
    patterns = ignore_patterns(cfg.paths.service)
    recorded = {p: h for p, h in recorded.items() if not _ignored_file(p, patterns)}
    current = service_manifest(cfg.paths.service)
    changed = sorted(
        [f"added {p}" for p in current.keys() - recorded.keys()]
        + [f"removed {p}" for p in recorded.keys() - current.keys()]
        + [f"modified {p}" for p in current.keys() & recorded.keys() if current[p] != recorded[p]]
    )
    if changed:
        problems.append(f"G1: the workspace service tree changed since heal start ({'; '.join(changed)}); "
                        "the service may only change through harness branches")
    return problems
