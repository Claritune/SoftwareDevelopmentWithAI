from __future__ import annotations

from pathlib import Path

import pytest

from heal.contracts.models import Stage, StageResult, StageStatus
from heal.core import procs
from heal.core.config import find_workspace, load_config
from heal.core.errors import ConfigError, ProcessError
from heal.core.io import read_models, write_models


def test_find_workspace_from_temp_repo(temp_repo):
    assert find_workspace(temp_repo.service / "src") == temp_repo.workspace


def test_config_defaults_and_toml_override(temp_repo):
    cfg = load_config(temp_repo.workspace)
    assert cfg.flake_runs == 5 and cfg.parallelism == 4
    (temp_repo.workspace / "heal.toml").write_text("flake_runs = 9\n")
    assert load_config(temp_repo.workspace).flake_runs == 9
    assert load_config(temp_repo.workspace, flake_runs=3).flake_runs == 3


def test_config_rejects_unknown_key(temp_repo):
    (temp_repo.workspace / "heal.toml").write_text("bogus = 1\n")
    with pytest.raises(ConfigError):
        load_config(temp_repo.workspace)


def test_procs_capture_and_log(tmp_path):
    r = procs.run(["sh", "-c", "echo out; echo err >&2; exit 3"], cwd=tmp_path)
    assert r.exit_code == 3 and "out" in r.output and "err" in r.output and not r.ok
    log = tmp_path / "x.log"
    r = procs.run(["sh", "-c", "echo hi"], cwd=tmp_path, log_path=log)
    assert r.ok and r.output == "" and "hi" in log.read_text()
    with pytest.raises(ProcessError):
        procs.run(["sh", "-c", "exit 1"], cwd=tmp_path, check=True)


def test_procs_timeout(tmp_path):
    r = procs.run(["sleep", "5"], cwd=tmp_path, timeout=0.2)
    assert r.timed_out and r.exit_code == -1


def test_io_roundtrip_is_deterministic(tmp_path: Path):
    stages = [StageResult(stage=Stage.BUILD, status=StageStatus.PASS, exit_code=0, log_file="build.txt")]
    a = write_models(tmp_path / "a.json", stages).read_text()
    b = write_models(tmp_path / "b.json", stages).read_text()
    assert a == b
    assert read_models(tmp_path / "a.json", StageResult) == stages


def test_procs_tolerates_invalid_utf8(tmp_path):
    r = procs.run(["printf", "a\\377b"], cwd=tmp_path)
    assert r.ok and r.output.startswith("a") and r.output.endswith("b")


def test_procs_timeout_kills_process_group(tmp_path):
    marker = tmp_path / "child-alive"
    # parent shell starts a grandchild that would write the marker after 1.5 s
    script = f"(sleep 1.5; touch {marker}) & sleep 10"
    r = procs.run(["sh", "-c", script], cwd=tmp_path, timeout=0.3)
    assert r.timed_out
    import time
    time.sleep(2.0)
    assert not marker.exists()
