"""Re-run failing gtests K times in isolation to detect flakiness.

OWNER: dev-tools. Public signatures below are frozen for wave 1; implement the
bodies (and add private helpers freely). Signature changes go through the lead.

Each test runs as `<binary> --gtest_filter=<name> --gtest_repeat=<runs>`. Only
per-iteration result lines are counted: a `[  FAILED  ] <name> (N ms)` /
`[       OK ] <name> (N ms)` line that closes a preceding `[ RUN      ] <name>`.
The end-of-iteration summary (`[  FAILED  ] <name>` under "listed below") is not
preceded by a RUN line for that test, so it is never counted twice.

Iterations that never produced a result (crash, abort, timeout, filter matched
nothing) count as failures; the reason is appended to the per-test log.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from heal.contracts.models import FlakeReport, FlakeResult
from heal.core import procs
from heal.core.errors import HealError

_TIMEOUT_PER_RUN_S = 60.0
_MIN_TIMEOUT_S = 30.0

_RUN_RE = re.compile(r"^\[ RUN      \] (?P<name>\S+)")
_RESULT_RE = re.compile(r"^\[ +(?P<status>OK|FAILED|SKIPPED) +\] (?P<name>[^\s,]+)")


@dataclass(frozen=True)
class _Tally:
    passes: int
    fails: int
    observed: int  # iterations that produced a result line
    note: str | None


def check_flaky(test_binary: Path, tests: list[str], runs: int, cwd: Path, log_dir: Path | None = None) -> FlakeReport:
    """Run each test (Suite.name) `runs` times via --gtest_filter/--gtest_repeat."""
    if runs < 1:
        raise HealError(f"flake check needs runs >= 1, got {runs}")
    names = sorted({t.strip() for t in tests if t.strip()})
    if not names:
        return FlakeReport(runs_per_test=runs)
    if not test_binary.is_file():
        return skipped(f"test binary not found: {test_binary}", runs)
    results = [_check_one(test_binary, name, runs, cwd, log_dir) for name in names]
    return FlakeReport(runs_per_test=runs, results=results)


def skipped(reason: str, runs: int) -> FlakeReport:
    """Report for when the test stage was not observable."""
    return FlakeReport(runs_per_test=runs, skipped_reason=reason)


def _check_one(binary: Path, name: str, runs: int, cwd: Path, log_dir: Path | None) -> FlakeResult:
    cmd = [str(binary), f"--gtest_filter={name}", f"--gtest_repeat={runs}", "--gtest_color=no"]
    timeout = max(_MIN_TIMEOUT_S, _TIMEOUT_PER_RUN_S * runs)
    log_path = log_dir / f"flake_{_safe_name(name)}.log" if log_dir is not None else None
    res = procs.run(cmd, cwd, timeout=timeout, log_path=log_path)
    output = res.output if log_path is None else log_path.read_text(encoding="utf-8", errors="replace")
    tally = tally_output(output, name, runs, exit_code=res.exit_code, timed_out=res.timed_out)
    if log_path is not None and tally.note:
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(f"\n[heal] {tally.note}\n")
    return FlakeResult(test=name, runs=runs, passes=tally.passes, fails=tally.fails, note=tally.note)


def tally_output(output: str, name: str, runs: int, *, exit_code: int = 0, timed_out: bool = False) -> _Tally:
    """Count per-iteration results for `name` in gtest output (pure)."""
    passes = fails = 0
    pending = False  # saw RUN for `name`, waiting for its result line
    for line in output.splitlines():
        m = _RUN_RE.match(line)
        if m:
            if m.group("name") == name:
                if pending:  # previous iteration never reported: treat as failed
                    fails += 1
                pending = True
            continue
        m = _RESULT_RE.match(line)
        if m and pending and m.group("name") == name:
            pending = False
            if m.group("status") == "FAILED":
                fails += 1
            else:  # OK, or SKIPPED (not a failure)
                passes += 1
    if pending:
        fails += 1
    # Never report more iterations than were requested.
    passes = min(passes, runs)
    fails = min(fails, runs - passes)
    observed = passes + fails
    note: str | None = None
    missing = runs - observed
    if missing > 0:
        if timed_out:
            why = "timed out"
        elif observed == 0 and exit_code == 0:
            why = "filter matched no test"
        else:
            why = f"exited with code {exit_code}"
        note = f"{name}: {why} after {observed}/{runs} iterations; {missing} missing iterations counted as failures"
        fails += missing
    return _Tally(passes=passes, fails=fails, observed=observed, note=note)


def _safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)
