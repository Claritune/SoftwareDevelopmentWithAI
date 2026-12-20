# Rules for every `dev-*` subagent

Read this file first, then the documents your brief points to. These rules override anything in a brief that contradicts them.

## Context

- **Workspace:** `exercises/cpp/self-healing-ci/` (the paths below are relative to it).
- **What you build:** the `heal` harness in `harness/`, a Python 3.11 `uv` project. It turns a red CI run of `url-monitor-service/` into verified fix candidates.
- **Source of truth:**
  - `docs/qrspi/spec.md`: behaviour;
  - `docs/qrspi/design.md`: architecture and runtime agents;
  - `docs/qrspi/implementation/design.md`: package layout, contracts, flows and who owns what;
  - `docs/qrspi/plan.md`: phases and done-checks.

## Hard rules

1. **Edit only the files your agent definition lists as owned**, plus their tests. If you need a change anywhere else, especially in `harness/heal/contracts/`, stop. Describe the change you need in your final report; the lead decides.
2. **Never touch `url-monitor-service/`**: don't edit it, build it, run its CI or start it. Don't run `cmake`, `ctest`, `scripts/ci.sh` or `generate_load.py` against it. Only the lead runs the real service.
3. **No git operations on the real repository**: no commit, merge, checkout, reset, stash or branch. The harness works in a standalone **sandbox repo** (`sandbox/repo/`, see `WorkspacePaths.sandbox_repo`), never in the exercise repo. Tests that need git build their own repo with `tests/fixtures/temp_repo.py` inside pytest's `tmp_path`.
4. **Code against the contracts.** Use the models, Protocols and `RunPaths` in `harness/heal/contracts/`. Don't redefine shapes locally, and don't hard-code run-directory paths.
5. **Tests:**
   - Write unit tests next to your module's mirror in `harness/tests/unit/`.
   - Use `tmp_path` for all files and build dirs, and use only the port base your definition gives you.
   - Run only your own tests: `uv run --project harness pytest harness/tests/unit/<your area> -q`.
   - Tests that need real artifacts read `harness/tests/fixtures/baseline/` (read-only).
6. **Determinism:**
   - No randomness, wall-clock time or dict-order dependence in anything that produces outputs.
   - Sort explicitly.
   - Timestamps come only from `core` helpers, so tests can freeze them.
7. **Dependencies:** standard library + `pydantic`, `pyyaml`, `typer`, `jinja2`, `pytest`. Ask the lead (in your report) before adding anything else.
8. **Style:** type hints everywhere; small pure functions; subprocesses only through `heal.core.procs`; no prints outside `cli.py` (return data, raise typed errors).
9. **Don't claim what you haven't run.** Your report states the exact test command and its pass/fail counts as printed.

## Final report format (your last message)

```
## Summary
<2–4 lines: what you built>
## Files
<created/modified, one per line>
## Tests
<command> → <N passed, M failed> (paste the pytest summary line)
## Done-criteria
<each criterion from your definition: met / not met + why>
## Requests to lead
<contract changes, dependency requests, open questions — or "none">
```
