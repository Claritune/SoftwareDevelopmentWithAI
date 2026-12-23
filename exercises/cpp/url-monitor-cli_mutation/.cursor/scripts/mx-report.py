#!/usr/bin/env python3
"""MutantX deterministic report generator.

Reads .mutants/manifest.json, calculates the mutation score, and generates
a report with summary statistics, survived mutant details, and killed mutant
table. Zero AI tokens.

Usage:
    python mx-report.py [--mutants-dir .mutants]
"""

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


def git_short_hash() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=10,
        )
        return result.stdout.strip() if result.returncode == 0 else "unknown"
    except Exception:
        return "unknown"


def project_name() -> str:
    return Path.cwd().name


def read_patch(mutants_dir: Path, patch_file: str) -> str:
    path = mutants_dir / patch_file
    if path.exists():
        return path.read_text()
    return "(patch file not found)"


KILLED_STATUSES = ("killed", "killed-crash", "killed-build", "timeout")


def score_interpretation(score: float) -> str:
    if score > 0.8:
        return "Strong test suite — tests catch most injected bugs."
    elif score >= 0.6:
        return "Moderate — there are meaningful gaps in test coverage."
    return "Weak — many realistic bugs would go undetected."


def generate_report(manifest: dict, mutants_dir: Path) -> str:
    mutants = manifest.get("mutants", [])
    killed = [m for m in mutants if m["status"] == "killed"]
    crashed = [m for m in mutants if m["status"] == "killed-crash"]
    build_failed = [m for m in mutants if m["status"] == "killed-build"]
    survived = [m for m in mutants if m["status"] == "survived"]
    timeout = [m for m in mutants if m["status"] == "timeout"]
    skipped = [m for m in mutants if m["status"] == "skipped"]
    all_killed = [m for m in mutants if m["status"] in KILLED_STATUSES]
    total = len(mutants)
    testable = len(all_killed) + len(survived)
    score = len(all_killed) / testable if testable > 0 else 0.0
    killed_pct = f"{len(killed)/total*100:.0f}" if total else "0"
    survived_pct = f"{len(survived)/total*100:.0f}" if total else "0"
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    commit = git_short_hash()

    lines = [
        "# MutantX — Mutation Testing Report",
        "",
        f"**Project:** {project_name()}",
        f"**Date:** {now}",
        f"**Commit:** {commit}",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "|--------|-------|",
        f"| Total mutants | {total} |",
        f"| Killed | {len(killed)} ({killed_pct}%) |",
        f"| Killed by crash | {len(crashed)} |",
        f"| Killed by build failure | {len(build_failed)} |",
        f"| Timeout | {len(timeout)} |",
        f"| Survived | {len(survived)} ({survived_pct}%) |",
        f"| Skipped | {len(skipped)} |",
        f"| **Mutation Score** | **{score:.0%}** |",
        "",
        "## Score Interpretation",
        "",
        f"**{score:.0%}** — {score_interpretation(score)}",
        "",
        "- **> 80%**: Strong test suite — tests catch most injected bugs.",
        "- **60–80%**: Moderate — there are meaningful gaps in test coverage.",
        "- **< 60%**: Weak — many realistic bugs would go undetected.",
        "",
    ]

    if survived:
        lines.extend([
            "## Survived Mutants ⚠️",
            "",
            "These mutants were NOT caught by your tests. Each one represents a potential gap in your test coverage.",
            "",
        ])
        for m in survived:
            mid = m["id"]
            cat = m.get("category", "unknown").replace("_", " ").title()
            f = m.get("file", "unknown")
            line = m.get("line", "?")
            desc = m.get("description", "")
            patch = read_patch(mutants_dir, m.get("patch_file", ""))
            lines.extend([
                f"### Mutant {mid} — {cat} in `{f}`",
                "",
                f"**Line {line}:** {desc}",
                "",
                "```diff",
                patch.rstrip(),
                "```",
                "",
                "<!-- AI analysis: run /mx-report for 'why this matters' and 'suggested test' -->",
                "",
            ])

    if crashed:
        lines.extend([
            "## Crashed Mutants",
            "",
            "These mutants made the test process crash. They count as killed, but the crash stopped the run early, so other failing tests went unobserved, and a crash from undefined behaviour may not reproduce on another platform. Check the tests for unsafe helpers, such as indexing an empty container after a non-fatal assertion.",
            "",
        ])
        for m in crashed:
            lines.extend([
                f"### Mutant {m['id']} — `{m.get('file', 'unknown')}`:{m.get('line', '?')}",
                "",
                m.get("description", ""),
                "",
                "```text",
                m.get("test_output", "").rstrip(),
                "```",
                "",
            ])

    if all_killed:
        lines.extend([
            "## Killed Mutants ✓",
            "",
            "| ID | File | Line | Category | Description |",
            "|----|------|------|----------|-------------|",
        ])
        notes = {
            "killed-crash": " (crash)",
            "killed-build": " (build failed)",
            "timeout": " (timeout)",
        }
        for m in all_killed:
            lines.append(
                f"| {m['id']} | {m.get('file', '')} | {m.get('line', '')} | "
                f"{m.get('category', '').replace('_', ' ')}{notes.get(m['status'], '')} | "
                f"{m.get('description', '')} |"
            )
        lines.append("")

    if skipped:
        lines.extend([
            "## Skipped Mutants",
            "",
            "| ID | File | Reason |",
            "|----|------|--------|",
        ])
        for m in skipped:
            lines.append(
                f"| {m['id']} | {m.get('file', '')} | {m.get('test_output', 'unknown')} |"
            )
        lines.append("")

    return "\n".join(lines)


def update_manifest_summary(manifest: dict) -> dict:
    mutants = manifest.get("mutants", [])

    def count(status: str) -> int:
        return sum(1 for m in mutants if m["status"] == status)

    killed = count("killed")
    crashed = count("killed-crash")
    build_failed = count("killed-build")
    survived = count("survived")
    timeout_count = count("timeout")
    skipped = count("skipped")
    total = len(mutants)
    all_killed = killed + crashed + build_failed + timeout_count
    testable = all_killed + survived
    score = all_killed / testable if testable > 0 else 0.0
    manifest["summary"] = {
        "total": total,
        "killed": killed,
        "killed_crash": crashed,
        "killed_build": build_failed,
        "survived": survived,
        "timeout": timeout_count,
        "skipped": skipped,
        "score": round(score, 4),
        "tested_at": datetime.now(timezone.utc).isoformat(),
    }
    return manifest


def main():
    parser = argparse.ArgumentParser(description="MutantX deterministic report generator")
    parser.add_argument("--mutants-dir", type=Path, default=Path(".mutants"),
                        help="Path to the mutants directory (default: .mutants)")
    args = parser.parse_args()

    manifest_path = args.mutants_dir / "manifest.json"
    if not manifest_path.exists():
        print(f"ERROR: {manifest_path} not found. Run /mx-generate first.", file=sys.stderr)
        sys.exit(1)
    with open(manifest_path) as f:
        manifest = json.load(f)

    mutants = manifest.get("mutants", [])
    pending = [m for m in mutants if m.get("status") == "pending"]
    if pending:
        print(f"WARNING: {len(pending)} mutants still pending. Run mx-test.py first.", file=sys.stderr)
        print("Generating report with available results anyway.", file=sys.stderr)

    report = generate_report(manifest, args.mutants_dir)
    report_path = args.mutants_dir / "report.md"
    report_path.write_text(report)
    print(f"Report written to {report_path}")

    manifest = update_manifest_summary(manifest)
    with open(manifest_path, "w") as f:
        json.dump(manifest, f, indent=2)

    summary = manifest["summary"]
    all_killed = (
        summary["killed"] + summary["killed_crash"]
        + summary["killed_build"] + summary["timeout"]
    )
    testable = all_killed + summary["survived"]
    score_val = summary["score"]
    print("\nMutation Testing Complete!")
    print(f"  Score: {score_val:.0%} ({all_killed} killed / {testable} testable)")
    if summary["killed_crash"]:
        print(f"  Crashed: {summary['killed_crash']} mutants — see the Crashed Mutants section")
    if summary["killed_build"]:
        print(f"  Build failed: {summary['killed_build']} mutants — the generator should avoid these")
    if summary["survived"] > 0:
        print(f"  Survived: {summary['survived']} mutants — see {report_path} for details")
    else:
        print("  All testable mutants were killed!")


if __name__ == "__main__":
    main()
