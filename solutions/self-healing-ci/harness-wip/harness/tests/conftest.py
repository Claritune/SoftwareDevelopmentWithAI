"""Shared pytest fixtures for every harness test."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from heal.core import clock
from tests.fixtures.temp_repo import TempRepo, make_temp_repo

FIXTURES = Path(__file__).parent / "fixtures"
REAL_WORKSPACE = Path(__file__).resolve().parents[2]


@pytest.fixture
def baseline_dir() -> Path:
    """Real ci-artifacts from the unmodified service (read-only)."""
    return FIXTURES / "baseline"


@pytest.fixture
def real_workspace() -> Path:
    """The real workspace, for READ-ONLY access (service spec, fake_fleet.py)."""
    return REAL_WORKSPACE


@pytest.fixture
def temp_repo(tmp_path: Path) -> TempRepo:
    return make_temp_repo(tmp_path)


@pytest.fixture
def frozen_clock():
    """now() == 2026-12-16T12:00:00Z for the duration of the test."""
    clock.freeze(datetime(2026, 12, 16, 12, 0, 0, tzinfo=UTC))
    yield
    clock.reset()


@pytest.fixture(autouse=True)
def _no_env_workspace(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HEAL_WORKSPACE", raising=False)
