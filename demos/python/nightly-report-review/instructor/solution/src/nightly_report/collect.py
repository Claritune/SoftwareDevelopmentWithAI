"""Find the latest run of every bench and parse it."""

from dataclasses import dataclass, field
from pathlib import Path

from nightly_report.junit import BrokenResultFile, TestResult, parse_file


@dataclass
class BenchRun:
    run_id: str | None
    results: list[TestResult] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def _run_number(name: str) -> int | None:
    prefix, _, number = name.partition("-")
    return int(number) if prefix == "run" and number.isdigit() else None


def latest_run(bench_dir: Path) -> str | None:
    runs = [d.name for d in bench_dir.iterdir() if d.is_dir() and _run_number(d.name) is not None]
    return max(runs, key=_run_number, default=None)


def collect_bench(bench_dir: Path) -> BenchRun:
    run_id = latest_run(bench_dir)
    if run_id is None:
        return BenchRun(None, problems=["no runs found"])
    run = BenchRun(run_id)
    files = sorted((bench_dir / run_id).glob("*.xml"))
    if not files:
        run.problems.append("run has no result files")
    for file in files:
        try:
            run.results += parse_file(file, bench_dir.name)
        except BrokenResultFile as exc:
            run.problems.append(f"broken result file: {exc}")
    return run


def collect(results_dir, expected_benches: list[str] = ()) -> dict[str, BenchRun]:
    results_dir = Path(results_dir)
    collected = {d.name: collect_bench(d) for d in sorted(results_dir.iterdir()) if d.is_dir()}
    for bench in expected_benches:
        if bench not in collected:
            collected[bench] = BenchRun(None, problems=["no results"])
    return dict(sorted(collected.items()))
