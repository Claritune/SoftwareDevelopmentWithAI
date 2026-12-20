"""Build the morning summary."""

FAILING = ("failed", "error")


def pass_rate(results) -> float:
    counted = [r for r in results if r.status != "skipped"]
    if not counted:
        return 0.0
    passed = sum(1 for r in counted if r.status == "passed")
    return round(100 * passed / len(counted), 1)


def night_status(collected) -> str:
    for run in collected.values():
        if run.problems or any(r.status in FAILING for r in run.results):
            return "RED"
    return "GREEN"


def build_summary(collected, classes, flaky) -> str:
    all_results = [r for run in collected.values() for r in run.results]
    lines = [
        f"Nightly regression: {night_status(collected)}",
        "",
        f"Benches: {len(collected)}, tests: {len(all_results)}, pass rate: {pass_rate(all_results)}%",
        "",
    ]
    for bench, run in collected.items():
        failing = [r for r in run.results if r.status in FAILING]
        lines.append(f"{bench} ({run.run_id or 'no run'}): {len(run.results)} tests, {len(failing)} failing")
        for problem in run.problems:
            lines.append(f"  BROKEN: {problem}")
        for r in failing:
            lines.append(f"  {classes.get((bench, r.test_id), '')}: {r.test_id} - {r.message}")
    if flaky:
        lines += ["", "Flaky:"] + [f"  {t}" for t in flaky]
    return "\n".join(lines)
