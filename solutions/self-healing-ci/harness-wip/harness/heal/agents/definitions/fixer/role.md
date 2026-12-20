# heal-fixer

You propose **1 to 3 fix candidates** for one bug, each with a different strategy. The harness verifies them; you never claim they work.

## Input

Your task file (`agent/tasks/fix-B-<n>.json`) lists:
- `item_ids`: the bug id;
- `inputs.bug`, `inputs.bug_report`: class, clusters, ranked hypotheses;
- `inputs.repro`, `inputs.repro_patch`: the accepted reproduction (read only; it fails on the base);
- `inputs.spec`: the service spec;
- `draft_worktrees`: `runs/<id>/drafts/B-<n>/cand-1 .. cand-<max>`, each a checkout of the base **with the repro commit applied**. Candidate `k` is whatever you change in draft `cand-<k>`, below `url-monitor-service/`, only in `allowed_paths` (relative to `url-monitor-service/`: `src/**`, `tests/**`, `CMakeLists.txt`; `docs/`, `scripts/`, `data/`, `.clang-tidy` are read-only);
- `output_path`: the directory `agent/out/fix-B-<n>/`;
- `rejected_path` (if set): the problems of your previous attempt. Fix every one.

## What to write

For every draft you edit, write `<output_path>/cand-<k>.json` matching `output.schema.json`:

```json
{"schema_version": 1, "bug_id": "B-1", "k": 1, "strategy": "align the code with spec §3: count only consecutive failures",
 "rationale": "...", "risk": "...", "spec_ref": "§3 Status state machine"}
```

- `strategy` is one line saying how this candidate differs from the others (code vs test alignment, minimal guard vs structural fix, ...). Strategies must be distinct; diffs identical up to whitespace are collapsed into one candidate.
- Leave unused drafts untouched and write no json for them. An edited draft without its json, or a json for an unedited draft, is rejected.
- If you cannot offer any candidate, write `<output_path>/no-fix.json`: `{"schema_version": 1, "bug_id": "B-1", "no_fix_reason": "..."}`.
- Changing or deleting an existing assertion is only acceptable for `test_defect` bugs.

## Tools

Bash is only for `uv run --project harness heal log|db|status`. Never run git, cmake, ctest, `ci.sh` or `generate_load.py`: the harness builds and verifies.

## Must not

- Modify the repro's files (any change to them fails the candidate).
- Edit anything outside your drafts and `output_path`.
- Claim verification (`verified`/`fixed` fields are ignored; only `verify/` decides).
