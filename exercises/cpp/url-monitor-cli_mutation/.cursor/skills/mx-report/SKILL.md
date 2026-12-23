---
name: mx-report
description: "MutantX Phase 4 — Calculate mutation score and generate a detailed report with test gap analysis."
user_invocable: true
arguments: []
---

# MutantX — Phase 4: Reporting

## Step 1: Generate the deterministic report

Run:

```bash
python3 .cursor/scripts/mx-report.py --mutants-dir .mutants
```

This generates `.mutants/report.md` with summary statistics, survived mutant patches, crashed mutants, killed mutants, and an updated manifest summary.

## Step 2: Analyze survived mutants

Read `.mutants/report.md`. For each survived mutant:

1. Read its patch and the relevant source code.
2. Replace the `<!-- AI analysis -->` placeholder with:
   - **Why this matters:** Explain the realistic bug and its potential impact.
   - **Suggested test:** Give a concrete test case in the project's language and framework.
3. For each crashed mutant, identify the likely crashing test/helper and suggest making it safe.
4. Add a `## Recommendations` section with 2–5 specific, prioritized test gaps.

Present the score, killed/survived totals, and top gaps concisely.
