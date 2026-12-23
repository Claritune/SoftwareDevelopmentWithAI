---
name: mx-validate
description: "MutantX — AI review of mutants flagged as needs-review after source file changes."
user_invocable: true
arguments: []
---

# MutantX — Mutation Validation (AI Review)

Review mutants that were flagged as `needs-review` by the deterministic validator. These mutants' source files changed since generation, but their patches still apply cleanly, so their semantic validity is uncertain.

## Workflow

1. Read `.mutants/manifest.json` and find mutants with `status: "needs-review"`. If none exist, report that there is nothing to review.
2. For each such mutant, read its patch from `.mutants/patches/NNN.patch` and the current source file.
3. Decide whether the mutant still targets the same logical code, changes observable behavior, and represents a realistic bug.
4. Set status to `pending` if it remains valid and explain why in `validation_note`; otherwise set it to `stale` and explain why.
5. After reviewing all mutants for a file, update its `file_hashes` entry to the current SHA-256 using `shasum -a 256 <file>`.
6. Save the updated manifest and report how many mutants were promoted or discarded.

Promoted mutants are ready to test with `python3 .cursor/scripts/mx-test.py`; stale mutants can be regenerated with `/mx-generate`.
