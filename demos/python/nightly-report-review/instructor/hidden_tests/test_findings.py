"""Acceptance tests for the review findings. They fail on the original code.

Run against the original:  python -m pytest -o pythonpath=src instructor/hidden_tests
Run against a fix:         python -m pytest -o pythonpath=instructor/solution/src instructor/hidden_tests

They only use the command line entry point, so any reasonable fix passes them.
"""
import re
import subprocess
import urllib.request

import pytest

from nightly_report.cli import main


def case(name, kind=None, message="boom"):
    inner = f'<{kind} message="{message}">trace</{kind}>' if kind else ""
    return f'<testcase classname="suite" name="{name}" time="1">{inner}</testcase>'


def write_run(root, bench, run_id, *cases, filename="results.xml", raw=None):
    run = root / bench / run_id
    run.mkdir(parents=True, exist_ok=True)
    text = raw if raw is not None else '<testsuite name="s">' + "".join(cases) + "</testsuite>"
    (run / filename).write_text(text)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("NIGHTLY_WEBHOOK_URL", "https://example.test/hook/from-env")
    results = tmp_path / "results"
    results.mkdir()
    return results


def run_cli(results, capsys, *extra):
    code = main([str(results), "--db", str(results.parent / "h.db"), "--dry-run", *extra])
    return code, capsys.readouterr().out


def test_broken_result_file_makes_the_night_red(env, capsys):
    write_run(env, "bench-01", "run-1", case("t1"))
    write_run(env, "bench-01", "run-1", filename="truncated.xml", raw='<testsuite name="s"><testcase name="t')
    code, out = run_cli(env, capsys)
    assert code == 1 and "RED" in out


def test_error_element_counts_as_failing(env, capsys):
    write_run(env, "bench-01", "run-1", case("t1", "error"))
    code, out = run_cli(env, capsys)
    assert code == 1 and "RED" in out


def test_latest_run_is_the_highest_number(env, capsys):
    write_run(env, "bench-01", "run-9", case("t1"))
    write_run(env, "bench-01", "run-10", case("t1", "failure"))
    code, out = run_cli(env, capsys)
    assert "run-10" in out and code == 1


def test_missing_expected_bench_makes_the_night_red(env, capsys):
    write_run(env, "bench-01", "run-1", case("t1"))
    benches = env.parent / "benches.txt"
    benches.write_text("bench-01\nbench-02\n")
    code, out = run_cli(env, capsys, "--benches", str(benches))
    assert code == 1 and "bench-02" in out


def test_run_with_no_result_files_makes_the_night_red(env, capsys):
    (env / "bench-01" / "run-1").mkdir(parents=True)
    code, out = run_cli(env, capsys)
    assert code == 1


def test_apostrophe_in_test_name(env, capsys):
    write_run(env, "bench-01", "run-1", case("test_door[driver's side]"))
    code, out = run_cli(env, capsys)
    assert code == 0


def test_running_twice_does_not_change_classification(env, capsys):
    write_run(env, "bench-01", "run-1", case("t1"))
    run_cli(env, capsys)
    write_run(env, "bench-01", "run-2", case("t1", "failure"))
    _, first = run_cli(env, capsys)
    _, second = run_cli(env, capsys)
    assert "new failure" in first
    assert "new failure" in second, "rerunning the report must not record the same run twice"


def test_one_pass_rate(env, capsys):
    write_run(env, "bench-01", "run-1", case("a"), case("b", "failure"), case("c", "skipped"))
    _, out = run_cli(env, capsys)
    rates = set(re.findall(r"pass rate:?\s*([\d.]+)%", out, re.IGNORECASE))
    assert rates == {"50.0"}


def test_webhook_url_comes_from_the_environment(env, capsys):
    write_run(env, "bench-01", "run-1", case("t1"))
    _, out = run_cli(env, capsys)
    assert "x9KqP2vLmR8sT1wZ" not in out


def test_no_shell_when_posting(env, capsys, monkeypatch):
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: calls.append(k) or subprocess.CompletedProcess(a, 0))

    class FakeResponse:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False

    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: FakeResponse())
    write_run(env, "bench-01", "run-1", case("t1", "failure", message="it's 'quoted'"))
    main([str(env), "--db", str(env.parent / "h.db")])
    assert not any(k.get("shell") for k in calls)
