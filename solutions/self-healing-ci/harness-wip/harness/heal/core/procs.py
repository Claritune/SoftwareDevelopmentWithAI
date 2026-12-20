"""The only way the harness starts subprocesses."""

from __future__ import annotations

import os
import signal
import subprocess
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from .errors import ProcessError


@dataclass(frozen=True)
class ProcResult:
    cmd: tuple[str, ...]
    cwd: str
    exit_code: int  # -1 when timed out
    duration_s: float
    output: str  # stdout+stderr interleaved ("" when written to log_path)
    timed_out: bool = False
    log_path: str | None = None

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out

    @property
    def command(self) -> str:
        return " ".join(self.cmd)


def _run_group(
    cmd: Sequence[str], cwd: Path, env: Mapping[str, str], stdout: object, timeout: float | None,
    input_text: str | None,
) -> tuple[int, str, bool]:
    """Run in a new session so a timeout kills the whole tree (uv -> python -> service,
    fleet), not just the direct child. Returns (exit code, captured output, timed_out)."""
    proc = subprocess.Popen(
        list(cmd), cwd=cwd, env=dict(env), stdout=stdout, stderr=subprocess.STDOUT,
        stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
        text=True, errors="replace", start_new_session=True,
    )
    try:
        out, _ = proc.communicate(input=input_text, timeout=timeout)
        return proc.returncode, out or "", False
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        out, _ = proc.communicate()
        return -1, out or "", True


def run(
    cmd: Sequence[str],
    cwd: Path,
    *,
    env: Mapping[str, str] | None = None,
    timeout: float | None = None,
    log_path: Path | None = None,
    check: bool = False,
    input_text: str | None = None,
) -> ProcResult:
    """Run `cmd` in `cwd`, merging stderr into stdout.

    With `log_path` the output streams to that file (header line with the command)
    and `ProcResult.output` is empty; otherwise output is captured in memory.
    `env` is added on top of the current environment.
    """
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    start = time.monotonic()
    timed_out = False
    output = ""
    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("w", encoding="utf-8", errors="replace") as fh:
            fh.write(f"$ {' '.join(cmd)}\n")
            fh.flush()
            code, _, timed_out = _run_group(cmd, cwd, full_env, fh, timeout, input_text)
            if timed_out:
                fh.write(f"\n[heal] timed out after {timeout}s; process group killed\n")
    else:
        code, output, timed_out = _run_group(cmd, cwd, full_env, subprocess.PIPE, timeout, input_text)
    result = ProcResult(
        cmd=tuple(cmd), cwd=str(cwd), exit_code=code, duration_s=round(time.monotonic() - start, 3),
        output=output, timed_out=timed_out, log_path=str(log_path) if log_path else None,
    )
    if check and not result.ok:
        tail = output[-2000:] if output else f"see {log_path}"
        raise ProcessError(f"command failed ({code}): {result.command}\n{tail}")
    return result
