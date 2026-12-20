"""Limit checker for the end-of-line test station. See SPEC.md."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

PASS = "PASS"
MARGINAL = "MARGINAL"
FAIL = "FAIL"
ERROR = "ERROR"
NO_LIMIT = "NO_LIMIT"

# Worst first. Used to pick the board verdict.
SEVERITY = [FAIL, ERROR, MARGINAL, PASS]

_SCALE = {"V": ("V", 1.0), "mV": ("V", 0.001), "A": ("A", 1.0), "mA": ("A", 0.001), "C": ("C", 1.0)}


@dataclass(frozen=True)
class Limit:
    name: str
    low: float | None
    high: float | None
    unit: str
    guard_band_pct: float = 5.0


@dataclass(frozen=True)
class Measurement:
    name: str
    value: float | None
    unit: str


@dataclass
class BoardResult:
    verdict: str
    results: dict[str, str] = field(default_factory=dict)


def convert(value: float, from_unit: str, to_unit: str) -> float | None:
    """Convert value between units of the same quantity. None if incompatible."""
    if from_unit == to_unit:
        return value
    if from_unit not in _SCALE or to_unit not in _SCALE:
        return None
    base_from, factor_from = _SCALE[from_unit]
    base_to, factor_to = _SCALE[to_unit]
    if base_from != base_to:
        return None
    return value * factor_from / factor_to


def check(measurement: Measurement, limit: Limit) -> str:
    value = measurement.value
    if value is None or math.isnan(value):
        return ERROR

    value = convert(value, measurement.unit, limit.unit)
    if value is None:
        return ERROR

    if limit.low is not None and value < limit.low:
        return FAIL
    if limit.high is not None and value > limit.high:
        return FAIL

    if limit.low is not None and limit.high is not None:
        band = (limit.high - limit.low) * limit.guard_band_pct / 100
        if value < limit.low + band or value > limit.high - band:
            return MARGINAL

    return PASS


def check_board(measurements: list[Measurement], limits: list[Limit]) -> BoardResult:
    if not measurements:
        return BoardResult(verdict=ERROR)

    by_name = {limit.name: limit for limit in limits}
    results: dict[str, str] = {}
    for m in measurements:
        limit = by_name.get(m.name)
        results[m.name] = check(m, limit) if limit else NO_LIMIT

    verdicts = [r for r in results.values() if r != NO_LIMIT]
    if any(name not in results for name in by_name):
        verdicts.append(ERROR)

    for level in SEVERITY:
        if level in verdicts:
            return BoardResult(verdict=level, results=results)
    return BoardResult(verdict=PASS, results=results)


def should_retest(verdict: str, attempt: int, max_attempts: int = 3) -> bool:
    return verdict in (FAIL, ERROR) and attempt < max_attempts


def _percent(part: int, whole: int) -> float:
    if whole == 0:
        return 0.0
    return round(100 * part / whole, 1)


def yield_report(runs: list[tuple[str, int, str]]) -> dict:
    first: dict[str, str] = {}
    last: dict[str, tuple[int, str]] = {}
    for serial, attempt, verdict in runs:
        if attempt == 1:
            first[serial] = verdict
        if serial not in last or attempt > last[serial][0]:
            last[serial] = (attempt, verdict)

    good = (PASS, MARGINAL)
    boards = len(last)
    first_pass = sum(1 for v in first.values() if v in good)
    final = sum(1 for _, v in last.values() if v in good)
    rejected = sorted(s for s, (_, v) in last.items() if v not in good)

    return {
        "boards": boards,
        "first_pass_yield": _percent(first_pass, boards),
        "final_yield": _percent(final, boards),
        "rejected": rejected,
    }
