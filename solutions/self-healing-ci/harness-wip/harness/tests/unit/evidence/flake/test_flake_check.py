"""heal.evidence.flake against a fake gtest binary (a Python script)."""

from __future__ import annotations

import stat
import sys
from pathlib import Path

import pytest

from heal.core.errors import HealError
from heal.evidence.flake import check_flaky, skipped, tally_output

FAKE_GTEST = '''\
import os, sys

args = dict(a.split("=", 1) for a in sys.argv[1:] if "=" in a)
name = args.get("--gtest_filter", "*")
repeat = int(args.get("--gtest_repeat", "1"))
KNOWN = {"Suite.Flaky", "Suite.AlwaysFails", "Suite.AlwaysPasses", "Suite.Crashes"}

def out(s=""):
    sys.stdout.write(s + "\\n")
    sys.stdout.flush()

any_failed = False
for it in range(1, repeat + 1):
    if repeat > 1:
        out(f"\\nRepeating all tests (iteration {it}) . . .\\n")
    out(f"Note: Google Test filter = {name}")
    if name not in KNOWN:
        out("[==========] Running 0 tests from 0 test suites.")
        out("[==========] 0 tests from 0 test suites ran. (0 ms total)")
        out("[  PASSED  ] 0 tests.")
        continue
    suite = name.split(".")[0]
    out("[==========] Running 1 test from 1 test suite.")
    out(f"[----------] 1 test from {suite}")
    out(f"[ RUN      ] {name}")
    if name == "Suite.Crashes" and it == 3:
        out("terminate called after throwing an instance of 'std::runtime_error'")
        os._exit(134)
    fail = (name == "Suite.AlwaysFails") or (name == "Suite.Flaky" and it % 2 == 0)
    if fail:
        any_failed = True
        out("test.cpp:10: Failure")
        out("Expected equality of these values:")
        out(f"[  FAILED  ] {name} (0 ms)")
    else:
        out(f"[       OK ] {name} (0 ms)")
    out(f"[----------] 1 test from {suite} (0 ms total)")
    out("[==========] 1 test from 1 test suite ran. (0 ms total)")
    if fail:
        out("[  PASSED  ] 0 tests.")
        out("[  FAILED  ] 1 test, listed below:")
        out(f"[  FAILED  ] {name}")
        out("")
        out(" 1 FAILED TEST")
    else:
        out("[  PASSED  ] 1 test.")
sys.exit(1 if any_failed else 0)
'''


@pytest.fixture
def fake_gtest(tmp_path: Path) -> Path:
    path = tmp_path / "bin" / "fake_tests"
    path.parent.mkdir()
    path.write_text(f"#!{sys.executable}\n{FAKE_GTEST}", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def _by_name(report):
    return {r.test: r for r in report.results}


def test_flaky_alternating_is_flaky(fake_gtest: Path, tmp_path: Path) -> None:
    rep = check_flaky(fake_gtest, ["Suite.Flaky"], 5, tmp_path)
    (r,) = rep.results
    assert (r.runs, r.passes, r.fails, r.flaky) == (5, 3, 2, True)
    assert rep.skipped_reason is None
    assert rep.model_dump()["results"][0]["flaky"] is True


def test_always_failing_not_flaky(fake_gtest: Path, tmp_path: Path) -> None:
    (r,) = check_flaky(fake_gtest, ["Suite.AlwaysFails"], 5, tmp_path).results
    assert (r.passes, r.fails, r.flaky) == (0, 5, False)


def test_always_passing_not_flaky(fake_gtest: Path, tmp_path: Path) -> None:
    (r,) = check_flaky(fake_gtest, ["Suite.AlwaysPasses"], 4, tmp_path).results
    assert (r.passes, r.fails, r.flaky) == (4, 0, False)


def test_crash_counts_remaining_iterations_as_failures(fake_gtest: Path, tmp_path: Path) -> None:
    logs = tmp_path / "logs"
    (r,) = check_flaky(fake_gtest, ["Suite.Crashes"], 5, tmp_path, log_dir=logs).results
    # iterations 1-2 pass, 3 crashes, 4-5 never run
    assert (r.passes, r.fails, r.flaky) == (2, 3, True)
    log = (logs / "flake_Suite.Crashes.log").read_text()
    assert "--gtest_filter=Suite.Crashes" in log
    assert "exited with code 134 after 3/5 iterations" in log


def test_unknown_test_counts_all_as_failures(fake_gtest: Path, tmp_path: Path) -> None:
    logs = tmp_path / "logs"
    (r,) = check_flaky(fake_gtest, ["Nope.Missing"], 3, tmp_path, log_dir=logs).results
    assert (r.passes, r.fails) == (0, 3)
    assert "filter matched no test" in (logs / "flake_Nope.Missing.log").read_text()


def test_results_sorted_deduped_and_logged(fake_gtest: Path, tmp_path: Path) -> None:
    logs = tmp_path / "logs"
    names = ["Suite.Flaky", "Suite.AlwaysPasses", "Suite.AlwaysFails", "Suite.Flaky"]
    rep = check_flaky(fake_gtest, names, 4, tmp_path, log_dir=logs)
    assert [r.test for r in rep.results] == ["Suite.AlwaysFails", "Suite.AlwaysPasses", "Suite.Flaky"]
    assert rep.runs_per_test == 4
    assert sorted(p.name for p in logs.iterdir()) == [
        "flake_Suite.AlwaysFails.log", "flake_Suite.AlwaysPasses.log", "flake_Suite.Flaky.log",
    ]
    assert _by_name(rep)["Suite.Flaky"].flaky
    # deterministic: same inputs -> same JSON
    again = check_flaky(fake_gtest, list(reversed(names)), 4, tmp_path)
    assert again.model_dump_json() == rep.model_dump_json()


def test_missing_binary_is_skipped(tmp_path: Path) -> None:
    rep = check_flaky(tmp_path / "missing", ["Suite.Flaky"], 5, tmp_path)
    assert rep.results == [] and rep.skipped_reason and "not found" in rep.skipped_reason


def test_no_tests_is_empty_report(fake_gtest: Path, tmp_path: Path) -> None:
    rep = check_flaky(fake_gtest, [], 5, tmp_path)
    assert rep.results == [] and rep.skipped_reason is None


def test_runs_must_be_positive(fake_gtest: Path, tmp_path: Path) -> None:
    with pytest.raises(HealError):
        check_flaky(fake_gtest, ["Suite.Flaky"], 0, tmp_path)


def test_skipped_helper() -> None:
    rep = skipped("test stage not observed (build failed)", 5)
    assert rep.skipped_reason == "test stage not observed (build failed)"
    assert rep.runs_per_test == 5 and rep.results == []


def test_tally_ignores_summary_lines_and_other_tests() -> None:
    out = "\n".join([
        "[ RUN      ] S.T",
        "[  FAILED  ] S.T (1 ms)",
        "[ RUN      ] S.Other",
        "[       OK ] S.Other (0 ms)",
        "[  FAILED  ] 1 test, listed below:",
        "[  FAILED  ] S.T",
        "[  FAILED  ] S.T, where GetParam() = 3",
        "[ RUN      ] S.T",
        "[       OK ] S.T (0 ms)",
    ])
    t = tally_output(out, "S.T", 2, exit_code=1)
    assert (t.passes, t.fails, t.note) == (1, 1, None)


def test_tally_timeout_notes_and_fills_failures() -> None:
    out = "[ RUN      ] S.T\n[       OK ] S.T (0 ms)\n[ RUN      ] S.T\n"
    t = tally_output(out, "S.T", 5, exit_code=-1, timed_out=True)
    assert (t.passes, t.fails) == (1, 4)
    assert t.note and "timed out after 2/5" in t.note


def test_tally_skipped_counts_as_pass() -> None:
    t = tally_output("[ RUN      ] S.T\n[  SKIPPED ] S.T (0 ms)\n", "S.T", 1)
    assert (t.passes, t.fails) == (1, 0)
