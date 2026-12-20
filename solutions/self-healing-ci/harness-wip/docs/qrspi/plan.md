# QRSPI — Plan: Self-Healing CI Harness

Date: 2026-12-16
Status: **Draft for review** (instructor review required before Implement)
Builds on: `spec.md` (revised), `design.md` (accepted), `research.md`, `answers.md`

The plan delivers a **vertical slice first**: a real run that reaches the first agent hand-off as early as possible, because iteration 1 is dominated by one blocker (the test suite doesn't compile). Later phases add the fix loop, recommendation and integration. Each phase ends with a check that a script runs, not a judgment call.

---

## 0. Ground rules for implementation

- **Harness code:**
  - lives in `harness/`, a `uv` project with the CLI entry point `heal`;
  - is run as `uv run --project harness heal …` from the workspace root `exercises/cpp/self-healing-ci/`.
- **Runs** go to `runs/`. **Agent definitions** go to `harness/agents/`. **Generated** Claude Code files go to `.claude/` and `CLAUDE.md`.
- **The service** (`url-monitor-service/`) is never edited by hand, in this session or by a subagent. It changes only through harness branches. This is enforced by a guard hook (phase 4).
- **Harness tests** use `pytest`:
  - Parsers and rules are tested against **fixtures copied from real artifacts**: the baseline CI run and the probe run in `research.md`.
  - Git logic is tested against a **tiny throwaway repo** created in a pytest temp dir, never the real repo.
- Every phase ends with `uv run pytest` green plus its own end-to-end check.

---

## 1. Phases

### Phase 1: Skeleton, config, state

| Task | Output |
|------|--------|
| 1.1 | `harness/pyproject.toml` (Python 3.11; deps `typer`, `pydantic`, `pyyaml`, `pytest`), package `heal/` |
| 1.2 | `config.py`: defaults + optional `heal.toml` (paths, `flake_runs=5`, `parallelism=4`, port pool base 18000/18900, load durations 180/60, allowed paths) |
| 1.3 | `state.py`: `runs/<id>/state.json` with the ordered steps, statuses and timestamps; re-running a step invalidates later steps |
| 1.4 | `cli.py`: `heal status` (current step and next command), stub subcommands |

**Done when:** `heal status` with no runs prints "no run, start with `heal start`", and the unit tests for state transitions and invalidation pass.

### Phase 2: Git worktrees and the CI runner → `heal start`

| Task | Output |
|------|--------|
| 2.1 | `gitops.py`: create branch + worktree, remove, commit a patch, diff a worktree against its base, merge (`--no-ff`) with conflict detection, diffstat. Tested on a temp repo. |
| 2.2 | `ci_runner.py`: stages build / lint(all \| files) / test / load in a given worktree, each with its own `BUILD_DIR`, `-DFETCHCONTENT_SOURCE_DIR_*` pointing at the main checkout's `build/_deps`, and a port pair from the pool. It mirrors `ci.sh` (keeps going after failures, removes stale binaries) and writes `stages.json`. |
| 2.3 | `heal start [--from REF] [--load-seconds N]`: run id, `heal/<id>/base` branch + worktree, baseline CI, artifacts copied to `baseline/ci-artifacts/` |

**Done when:** `heal start --load-seconds 60` produces `baseline/stages.json` with the same pass/fail per stage as `ci.sh` gave in `research.md` §2 (build PASS, lint FAIL, test FAIL/NOT_BUILT, load PASS), and the main checkout's `git status` is unchanged.

### Phase 3: Parsers, rules, clustering, flake, log queries → `heal triage`

| Task | Output |
|------|--------|
| 3.1 | `parsers/`: compiler diagnostics, clang-tidy, junit + gtest output, `load.txt` status counts, `service.log` (line → event record; indented exception blocks attached to their line), SQLite reader. Fixtures from the baseline artifacts. |
| 3.2 | `rules/spec_events.yaml`: service spec §7 as data (event → logger, level, "always a defect", conditional level such as 5xx → WARNING, `check_completed` success/failure). `rules/fleet.py` derives each fleet service's expected behaviour from the `fake_fleet.py` profiles by parsing its `PROFILES` table, not by importing it. |
| 3.3 | `detectors.py`: evidence items for every row of spec §5.2 (compile, lint, test, log-vs-spec, exception blocks, unparseable lines, 5xx, log invariants, DB invariants, client 5xx). Expected noise filtered out with the fleet rules. |
| 3.4 | `cluster.py`: signature normalisation, clusters `C-nn` with stable ordering, representative excerpts, masking links (`NOT_BUILT` → compile clusters), cross-run `sig` hash |
| 3.5 | `flake.py`: re-run failing gtests K times (`--flake-runs`) and write `flake.json`. A no-op while the suite doesn't build. |
| 3.6 | `logq.py`: `heal log grep --event/--monitor/--level/--limit`, `heal log around <line>`, `heal db query "<SELECT…>"` (read-only connection, `SELECT` only) |
| 3.7 | Evidence packs `triage/evidence-pack/<domain>/C-nn.md`, each with a size cap (about 4 KB per cluster) |

**Done when:**
- `heal triage` on the phase 2 run yields clusters that include the test-compile cluster (`check_url` undeclared) marked as masking the test stage, the clang-tidy `misc-throw-by-value-catch-by-reference` cluster, and log clusters for `check_crashed` / `std::invalid_argument` and the 500s.
- Running triage twice gives byte-identical `clusters.json` (G4).
- The cluster counts add up to the evidence counts (G2).

### Phase 4: Agent gateway, definitions, Claude Code wiring, guard

| Task | Output |
|------|--------|
| 4.1 | `harness/agents/<name>/{role.md, task.schema.json, output.schema.json}` for the 7 agents in `design.md` §3 (pydantic models generate the schemas) |
| 4.2 | `agent_gateway.py`: task builders for each step; validators (schema, coverage, unknown or out-of-domain ids, spec references resolve against the headings of `docs/spec.md`, flaky agrees with `flake.json`, diff paths, distinct strategies); `*.rejected.md` on failure; `heal accept <step>` |
| 4.3 | `AgentRunner` interface + `ClaudeCodeRunner` (prints the subagent name and task path; `heal next` prints exactly what to run) |
| 4.4 | `heal agents sync --target claude` → `.claude/agents/heal-*.md` (tools restricted per agent), `.claude/commands/heal-*.md`, and the workspace `CLAUDE.md` rules section |
| 4.5 | **Guard hook** `.claude/hooks/guard.py` (PreToolUse, in the workspace `.claude/settings.json`): blocks Edit/Write to `url-monitor-service/**` in the main checkout and outside `runs/` drafts and `agent/out`, and blocks Bash `cmake`, `ctest`, `ci.sh`, `git commit|merge|checkout|reset` unless run through `heal`. This makes "fixed only through the harness" something a script enforces. |

**Done when:**
- Validator unit tests cover these rejections: a missing cluster, a duplicate, an unknown id, a bad spec reference, a flaky verdict that contradicts `flake.json`, a diff outside allowed paths (acceptance criterion 2, first half).
- `heal agents sync` output is checked in, and Claude Code lists the `heal-*` subagents.
- The guard blocks a test Edit of `url-monitor-service/src/app.cpp`.

### Phase 5: First live triage (vertical slice)

| Task | Output |
|------|--------|
| 5.1 | Run `heal triage` on the baseline, then the analyst subagents for the domains that have clusters, then `heal accept analyze` |
| 5.2 | Run `heal-triage-lead`, then `heal accept triage` → `bugs/B-n/{bug.json, report.md}` |
| 5.3 | Tune detectors and role prompts from what we see (e.g. clusters that are noise and belong in the rules, not in the agent's verdict) |

**Done when:** accepted `triage.json` covers every cluster, and the bug list contains at least a blocker for the test compile. Results are recorded in `docs/qrspi/implement-log.md`.

### Phase 6: Reproduction → `heal repro` / `accept repro` (V3)

| Task | Output |
|------|--------|
| 6.1 | Draft worktrees `drafts/B-n/repro`; task `repro-B-n.json` |
| 6.2 | `accept repro`: capture the diff, check paths (`tests/**`, `CMakeLists.txt`), commit the repro on a temp branch, build and run the named test(s) → must **fail**; for runtime repros (`repro-B-n.json` signature check) run a 60 s load and check the signature is present |
| 6.3 | For the compile-blocker class: the repro is "the test binary builds", taken from the existing compile failure, with no new test needed (the `test_defect`/build case of spec §5.4) |

**Done when:**
- A deliberately passing repro (a test fixture in a temp repo) is rejected (acceptance criterion 2, second half).
- A live reproducer run is accepted for at least one bug.

### Phase 7: Fix drafts and the verifier → `heal propose` / `accept fix` / `heal verify`

| Task | Output |
|------|--------|
| 7.1 | `propose`: `drafts/B-n/cand-k` worktrees on base + repro commit; task `fix-B-n.json` |
| 7.2 | `accept fix`: capture the diffs, check paths and that repro files are untouched, collapse identical diffs, require distinct strategies |
| 7.3 | `verifier.py`: candidate branch (repro commit + fix commit), checks V1–V8 in a fresh worktree, a parallel pool (default 4) with distinct port pairs, `result.json` + logs + diffstat. V5 compares against the base test results; failures first seen in a stage that the base couldn't run (masked) count as "newly revealed" |
| 7.4 | Lint changed files only (decision in `answers.md`) |

**Done when:** a live run verifies all candidates for the iteration's bugs, each `result.json` records every check with its command and exit code, and a hand-made failing candidate in the temp-repo tests is reported as not verified.

### Phase 8: Reviewer, recommender, report → `heal recommend`

| Task | Output |
|------|--------|
| 8.1 | `heal-reviewer` task: results + diffs → `review/B-n.md` (advisory, ≤5 lines per bug) |
| 8.2 | `recommender.py`: default pick rule (verified → fewest newly revealed → smallest diff → lowest k); trial merge in severity order in `worktrees/trial`; build + test; report textual conflicts and interactions without acting on them |
| 8.3 | `report.py`: `REPORT.md` (layout per spec §6), `bugs/B-n/report.md`, `selection.yaml` pre-filled with comments |

**Done when:** `REPORT.md` for the live run shows a one-screen recommendation table, plus for each bug the evidence, the hypothesis, the repro, a V1–V8 table and the diffs.

### Phase 9: Integration and the next iteration → `heal integrate`, `heal start --from`

| Task | Output |
|------|--------|
| 9.1 | `integrator.py`: integration branch, merges in severity order, **pause on conflict** (worktree left mid-merge, instructions printed), `--continue` |
| 9.2 | Full CI (180 s load, full lint), triage detectors, cross-run comparison by `sig`: per selected bug gone / still present; new clusters; GREEN/RED verdict + next command |
| 9.3 | `heal start --from heal/<id>/integration` links the previous run and labels "seen before" dispositions |
| 9.4 | `/heal-cycle` command: runs script steps and subagents in order, retries a rejected agent step up to 2 times by passing its `*.rejected.md` to the agent, and stops at `selection.yaml` |

**Done when:**
- In temp-repo tests, a conflicting selection pauses and then resumes with `--continue`.
- A live integration produces `integration/REPORT.md` (acceptance criterion 3).
- A second run starts from it (acceptance criterion 4).

### Phase 10: Live end-to-end iterations

- Run `/heal-cycle` → review → `heal integrate` → repeat from the integration branch until GREEN, or until an iteration finds no new verified candidates.
- Record each iteration (bugs, picks, verdict, time spent) in `docs/qrspi/implement-log.md`.

**Done when:** the final integration report says GREEN, or RED with an explicit list of what is still failing and why (acceptance criterion 5).

### Phase 11 (optional): Verify

- Audit G1–G6 against the real runs. For example: the service tree in the main checkout is untouched, every cluster has a disposition in every iteration, and no agent-written "verified" field reached a report.
- Answer "how do we know we found everything": zero unexplained clusters, the log/DB invariants hold on the final run, and a list of known blind spots.

---

## 2. Script vs agent, per step

| Step | Deterministic (harness) | Agent (Claude Code subagent) | Hand-off file |
|------|-------------------------|------------------------------|---------------|
| start | CI run, worktrees | none | `baseline/` |
| triage | parse, detect, cluster, flake, packs | none | `agent/tasks/analyze-<domain>.json` |
| analyze | validate | build / test / runtime analyst | `agent/out/analyze-<domain>.json` |
| triage-lead | validate, write bugs | triage-lead | `agent/out/triage.json` |
| repro | drafts, V3 | reproducer | draft diff + `repro-B-n.json` |
| fix | drafts, diff capture, dedupe | fixer | draft diffs + `cand-k.json` |
| verify | V1–V8 | none | `verify/…/result.json` |
| review | none | reviewer (advisory) | `review/B-n.md` |
| recommend | pick rule, trial merge, report | none | `REPORT.md`, `selection.yaml` |
| select | none | none (**human**) | `selection.yaml` |
| integrate | merge, CI, re-triage, verdict | none (**human** resolves conflicts) | `integration/REPORT.md` |

---

## 3. Order, checkpoints, rough effort

| Phase | Checkpoint with the user | Rough effort |
|-------|--------------------------|--------------|
| 1–3 | Show `heal triage` cluster list on the real baseline | largest code chunk (parsers + rules) |
| 4–5 | **Review the first live bug list** before writing fixes | medium |
| 6–8 | Show the first `REPORT.md` | medium |
| 9–10 | Human selection, then integration report(s) | small code, run time dominated by CI (~3.5 min per full run) |

---

## 4. Risks and mitigations

| Risk | Mitigation |
|------|------------|
| Iteration 1 only shows the compile blocker; the real volume of bugs (hundreds of test failures) appears only in iteration 2 | Expected. Phases 5–9 are built on iteration 1; the clustering is then stress-tested on iteration 2's test failures, so plan time to tune `cluster.py` there. |
| Log rules too strict (noise floods the agent) or too loose (bugs hidden as "expected") | Fleet profiles + spec §7 as data; every filtered line is counted in `triage/filtered.json` so filtering is visible and auditable. |
| Bash restrictions can't be set per subagent in Claude Code | A guard hook (4.5) plus `accept`-time checks (G1, diff paths) catch violations deterministically. |
| Agents write repros that "fail" for the wrong reason (e.g. a compile error) | V3 requires the named test to *run and fail* (an assertion failure), not a build failure, except for the compile-blocker class. |
| `FleetSmokeTest` depends on a fleet on :8900 | Classified `environment`. `start_fleet_for_tests` stays off unless the human enables it. |
| Long CI runs slow the loop | 60 s load per candidate, parallel verifier, shared FetchContent sources (fresh build ~5 s), changed-file lint |
| Stale worktrees / ports in use after a crash | `heal start` and `verify` check the port pool with a bind test and `git worktree prune`; `heal clean --run <id>` |
