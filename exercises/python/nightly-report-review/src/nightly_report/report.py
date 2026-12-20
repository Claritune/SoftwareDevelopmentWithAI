"""Build the morning summary."""


def pass_rate(results):
    counted = [r for r in results if r.status != "skipped"]
    if not counted:
        return 0.0
    passed = len([r for r in counted if r.status == "passed"])
    return round(100 * passed / len(counted), 1)


def night_status(collected):
    for bench, (run_id, results) in collected.items():
        for r in results:
            if r.status == "failed":
                return "RED"
    return "GREEN"


def build_summary(collected, classes, flaky):
    all_results = [r for _, (_, results) in collected.items() for r in results]
    status = night_status(collected)

    lines = [f"Nightly regression: {status}", ""]
    lines.append(f"Benches: {len(collected)}, tests: {len(all_results)}, pass rate: {pass_rate(all_results)}%")
    lines.append("")

    for bench, (run_id, results) in collected.items():
        failed = [r for r in results if r.status in ("failed", "error")]
        lines.append(f"{bench} ({run_id}): {len(results)} tests, {len(failed)} failing")
        for r in failed:
            label = classes.get((bench, r.test_id), "")
            lines.append(f"  {label}: {r.test_id} - {r.message}")

    if flaky:
        lines.append("")
        lines.append("Flaky:")
        for test_id in sorted(set(flaky)):
            lines.append(f"  {test_id}")

    return "\n".join(lines)
