---
name: mx-test
description: "MutantX Phase 3 — Test each mutant by applying patches, running the test suite, and recording results."
user_invocable: true
arguments: []
---

# MutantX — Phase 3: Mutant Testing

The deterministic Python script `mx-test.py` applies each mutant patch, runs the test suite, records results, and reverts the patch.

## How to Run

```bash
python3 .cursor/scripts/mx-test.py --mutants-dir .mutants
```

### Options

| Flag | Description |
|---|---|
| `--mutants-dir PATH` | Path to `.mutants/` (default: `.mutants`) |
| `--timeout N` | Test command timeout in seconds (default: 120) |
| `--skip-baseline` | Skip the baseline test run |
| `--no-clean-check` | Skip the clean-tree check on files to be mutated |
| `--strict-clean` | Require the whole working tree to be clean |
| `--retest` | Re-test all cached results |
| `--skip-final-check` | Skip running tests on unmutated code after the final mutant |

## What the Script Does

1. Checks that files to be mutated have no uncommitted changes (the whole tree with `--strict-clean`) and runs baseline tests.
2. For each pending mutant, applies its patch, runs the optional build command and test command, records the result, then reverts the patch and verifies the original bytes are restored.
3. Re-runs the tests on unmutated code and fails loudly if they no longer pass.
4. Saves progress after each mutant and supports resuming; cached results reset when test files or the test command change.

Results include `killed`, `killed-crash`, `killed-build`, `timeout`, `survived`, or `skipped`. Crashes and build failures count as killed, but should be distinguished from assertions that caught a behavioral mutant.
