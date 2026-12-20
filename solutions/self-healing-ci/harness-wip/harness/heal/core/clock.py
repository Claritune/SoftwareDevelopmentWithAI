"""The only source of time in the harness, so tests can freeze it."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

_now: Callable[[], datetime] = lambda: datetime.now(UTC)  # noqa: E731


def now() -> datetime:
    return _now()


def now_iso() -> str:
    return now().strftime("%Y-%m-%dT%H:%M:%SZ")


def new_run_id() -> str:
    return now().strftime("%Y%m%d-%H%M%S")


def freeze(dt: datetime) -> None:
    """Test hook: make now() return `dt`."""
    global _now
    _now = lambda: dt  # noqa: E731


def reset() -> None:
    global _now
    _now = lambda: datetime.now(UTC)  # noqa: E731
