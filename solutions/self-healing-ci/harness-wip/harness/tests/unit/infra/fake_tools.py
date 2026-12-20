"""Fake cmake / ctest / clang-tidy / uv for ci_runner tests (never the real tools).

Each fake appends one JSON line {"tool", "args", "cwd"} to $FAKE_TOOL_LOG.
Behaviour is driven by markers in the fake service sources:
  src/*.cpp containing BROKEN      -> service build fails with a compiler-style error
  tests/*.cpp containing BROKEN    -> test build fails
  tests/*.cpp containing FAILTEST  -> ctest reports a failing test
  any linted file containing LINTBAD -> clang-tidy reports an error
"""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

COMMON = r'''
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
with open(os.environ["FAKE_TOOL_LOG"], "a") as fh:
    fh.write(json.dumps({"tool": TOOL, "args": args, "cwd": os.getcwd()}) + "\n")
def has(globpat, marker):
    return any(marker in p.read_text() for p in sorted(Path(".").glob(globpat)))
'''

CMAKE = r'''
if args[0] == "-S":
    b = Path(args[args.index("-B") + 1])
    b.mkdir(parents=True, exist_ok=True)
    (b / "compile_commands.json").write_text("[]")
    print("-- Configuring done")
    sys.exit(0)
b = Path(args[1]); target = args[args.index("--target") + 1]
pat = "src/*.cpp" if target == "url-monitor" else "tests/*.cpp"
if has(pat, "BROKEN"):
    print(f"{pat}:1:1: error: broken code")
    sys.exit(2)
(b / target).write_text("binary")
print(f"[100%] Built target {target}")
'''

CTEST = r'''
b = Path(args[args.index("--test-dir") + 1]); junit = Path(args[args.index("--output-junit") + 1])
if not (b / "url_monitor_tests").exists():
    junit.write_text('<testsuite><testcase name="url_monitor_tests_NOT_BUILT" status="fail"/></testsuite>')
    print("url_monitor_tests_NOT_BUILT ***Not Run")
    sys.exit(8)
if has("tests/*.cpp", "FAILTEST"):
    junit.write_text('<testsuite><testcase name="App.Adds" status="fail"/></testsuite>')
    print("1 tests failed")
    sys.exit(8)
junit.write_text('<testsuite><testcase name="App.Adds" status="run"/></testsuite>')
print("100% tests passed")
'''

TIDY = r'''
if args == ["--version"]:
    print("LLVM (http://llvm.org/):\n  LLVM version 99.0.0")
    sys.exit(0)
files = [a for a in args if a.endswith(".cpp")]
bad = False
for f in files:
    print(f"lint: {f}")
    if "LINTBAD" in Path(f).read_text():
        print(f"{f}:1:1: error: bad [misc-bad]")
        bad = True
sys.exit(1 if bad else 0)
'''

UV = r'''
out = Path(args[args.index("--out-dir") + 1]); binary = Path(args[args.index("--service-binary") + 1])
(out / "service.log").write_text("2026-12-16 INFO app started\n")
(out / "load_args.json").write_text(json.dumps(args))
print("load done")
sys.exit(0 if binary.exists() else 1)
'''

TOOLS = {"cmake": CMAKE, "ctest": CTEST, "clang-tidy": TIDY, "uv": UV}


def install(bin_dir: Path) -> dict[str, Path]:
    bin_dir.mkdir(parents=True, exist_ok=True)
    out: dict[str, Path] = {}
    for name, body in TOOLS.items():
        p = bin_dir / name
        p.write_text(f"#!{sys.executable}\nTOOL = {name!r}\n{COMMON}\n{body}")
        p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        out[name] = p
    return out


def path_with(bin_dir: Path) -> str:
    return f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"
