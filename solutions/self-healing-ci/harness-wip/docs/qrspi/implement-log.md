# Implementation log

## 2026-12-16 — Wave 0 (lead)

- Harness skeleton in `harness/`: uv project, frozen contracts (`models`, `interfaces`, `paths`), core (config, clock, procs, state, io, errors), CLI with `status`/`next`, stubs with frozen signatures for every worker module.
- Fixtures: real `ci.sh` artifacts (60 s load) copied read-only to `harness/tests/fixtures/baseline/`; temp sandbox repo builder.
- 22 tests.

## 2026-12-16 — Wave 1 (dev-infra, dev-parsers, dev-agents, dev-tools, in parallel)

- Decision at wave start: **sandbox repo** (`sandbox/repo/`) instead of worktrees of the exercise repo (`answers.md`).
- Delivered: gitops, port pool, CI runner mirroring `ci.sh`, sandbox import, `heal start`; seven parsers; flake re-runs and `heal log`/`heal db`; seven agent definitions, task building, validators, accept/reject, Claude Code runner, `heal agents sync`, G1 fingerprint, guard hook (wired, disabled).

## 2026-12-16 — Gate 1

- **Review (dev-reviewer):** 17 findings: 1 critical, 2 high, the rest medium or low.
- **Live run 1 was invalid.** The CI runner leased fleet port 18900, but the seed file hard-codes `127.0.0.1:8900`. The result was 121 failed checks and 15 DOWN, against a reference of 13 and 1. The run was deleted. Explainer: `docs/qrspi/implementation/port-bug.html`.
- **Other real-run bug:** CLI `heal start` didn't create the sandbox, because it injects `GitOps(sandbox)`. Fixed in the CLI, with a regression test.
- **Contract and core fixes (lead):**
  - computed fields are no longer written to disk;
  - new fields `RunState.sandbox_main_commit`, `AcceptResult.notes` and `FlakeResult.note`;
  - new paths `RunPaths.service_fingerprint` and `RunPaths.fix_no_fix`;
  - a timeout now kills the whole process group;
  - pydantic `>=2.12`;
  - a V3 failure or error rejects REPRO in the CLI;
  - `heal next` lists pending dispatches;
  - accept prints notes;
  - `heal verify` builds the REVIEW task.
- **Fix round:**
  - **dev-infra:** seed rewrite to the leased fleet port, `--no-renames`, git confinement to the sandbox plus protected `main`, `sandbox_main_commit` and `from_run` recorded at start.
  - **dev-agents:** fix tasks require V3 PASS; coverage is taken from run data, not task files, and edited task files are rejected; G1 also checks the sandbox `main` and respects `.gitignore`; guard rewritten with a shell lexer (holes closed, false blocks removed, `runs/` protected except `agent/out` and `drafts`); quoted diff paths; hunk-only line counts; accept requires WAITING_AGENT or REJECTED and rejects stale outputs; compile repros need a build cluster.
- **Live run 2** (`runs/20261216-143313`, 60 s load) matches the reference run exactly: 184 OK, 13 failed, 1 DOWN, 22 `check_crashed`, client 500 ×2. The exercise repo has no `heal/*` branches and no service changes.
- **Tests:** 428 passed.
- **Carried to wave 2:**
  - dev-rules: build failures without `file:line` (linker or CMake errors) need a stage-level evidence item; filter clang-tidy notes.
  - lead: `pipeline/triage.py` must call `build_tasks(ANALYZE)`.
- **Known guard gaps** (accepted; G1 checks at accept are the backstop): `find -exec`/`-delete`, `xargs`, shell variables in paths, interpreters writing files.
