# QRSPI — Specify: Self-Healing CI Harness

Date: 2026-12-16
Status: **Revised after design review** (2026-12-16): Claude Code is the agent host; one shared reproduction per bug; agents work in draft worktrees
Inputs: `README.md`, `questions.md`, `answers.md`, `research.md`, `url-monitor-service/docs/spec.md`

This document says **what** the harness does, its inputs and outputs, and what a human sees. It doesn't say how the code is structured; that belongs to Plan.

---

## 1. Purpose

Starting from a red CI run of `url-monitor-service/`, the harness produces:

1. a short list of **distinct bugs**, each classified and backed by evidence;
2. for each bug, **one or more candidate fixes on separate git branches**, each verified by deterministic checks;
3. a **recommended combination** of candidates;
4. after a human picks one candidate (or none) per bug, an **integration branch** with the picks merged and re-tested, which becomes the starting point for the next iteration if anything is still red.

## 2. Scope and non-goals

In scope:
- Local runs on this machine (toolchain verified in `research.md` §1).
- Evidence from all four CI stages: build, lint, test, load (log, DB, client status counts).
- Agent steps carried out by Claude Code subagents, behind a file contract that Copilot or an LLM API could later fill instead.

Out of scope:
- Real CI integration, merging to `main`, rollout.
- Automatic resolution of merge conflicts (manual for now).
- Repo hygiene: nothing is committed upstream. Branches and worktrees may be left behind.
- Editing the service by hand. Every change to the service goes through a candidate branch.

## 3. Actors and responsibilities

| Actor | Does | Never does |
|-------|------|------------|
| **Harness** (Python CLI `heal`, deterministic) | Runs CI, parses artifacts, normalises and clusters failures, re-runs tests to detect flakiness, manages git worktrees and branches, applies patches, verifies candidates, scores the recommendation, merges selections, writes all reports | Judges root cause, writes fixes, decides what ships |
| **Agent** (Claude Code subagents now; Copilot or an API later) | Reads task files and evidence packs, investigates the source, classifies clusters, writes hypotheses; edits a reproduction or a fix **inside the draft worktree the harness assigned it** | Runs git, builds, tests or the verifier; marks anything as "fixed" or "verified"; edits files outside its output directory or draft worktree |
| **Human** (developer) | Starts each step or the `/heal-cycle` command in Claude Code, reviews the report, edits `selection.yaml`, resolves merge conflicts, decides whether to iterate | Edits service code outside the harness |

The line between script and agent is fixed: **every verdict that something works comes from the harness.** The agent's claims are recorded but never trusted.

## 4. Workflow

One **iteration** = one run directory `runs/<run-id>/`. `<run-id>` = `YYYYMMDD-HHMMSS`. Each step is a `heal` subcommand, and `heal status` always prints the current step and the next action.

```
 heal start [--from <ref>]        create base branch + worktree, run baseline CI         [script]
 heal triage                      parse → normalise → cluster → flake re-runs → tasks   [script]
   ▶ heal-build-analyst           classify build / test-compile / lint clusters          [agent]
   ▶ heal-test-analyst            classify failing-test clusters                         [agent]
   ▶ heal-runtime-analyst         classify log / DB / load clusters                      [agent]
 heal accept analyze              validate analyst outputs (coverage, schema)            [script]
   ▶ heal-triage-lead             one disposition per cluster, merge into bugs           [agent]
 heal accept triage               validate, write bugs/B-<n>                             [script]
 heal repro                       create one draft worktree + task per bug               [script]
   ▶ heal-reproducer <bug>        write a minimal failing test in the draft              [agent]
 heal accept repro                capture diff, check paths, V3: must fail on base       [script]
 heal propose                     create draft worktrees + task per bug                  [script]
   ▶ heal-fixer <bug>             write 1–3 candidate fixes in the drafts                [agent]
 heal accept fix                  capture diffs, check paths, collapse duplicates        [script]
 heal verify                      build, test, lint, load per candidate (V1–V8)          [script]
   ▶ heal-reviewer                advisory comparison per bug                            [agent]
 heal recommend                   score, trial-merge recommended set, write report       [script]
   ✎ Human: edit selection.yaml   pick one candidate or none per bug                     [human]
 heal integrate                   merge picks → integration branch → full CI → report    [script]
   ✎ Human (if conflict): resolve in worktree, then `heal integrate --continue`
 heal start --from heal/<run-id>/integration      next iteration, if still red
```

Analysts only run for domains that have clusters. Agent steps (▶) run as Claude Code subagents; the `/heal-cycle` command drives every step from `heal start` up to the human gate at `selection.yaml` and stops there.

Steps are restartable: re-running a step replaces that step's outputs and invalidates every later step (recorded in `state.json`).

---

## 5. Step specifications

### 5.1 `heal start` — baseline

- **Input:** a git ref (default: current `HEAD`).
- **Behaviour:**
  - Works in the **sandbox repo** `sandbox/repo/`: a standalone git repo created by `heal sandbox init` from the tracked files of the real `url-monitor-service/`, so no branch or worktree is ever created in the exercise repo. The default ref is the sandbox's `main`.
  - Creates branch `heal/<run-id>/base` at the ref and a git worktree for it under `runs/<run-id>/worktrees/base`.
  - Runs the full CI there: the four stages of `scripts/ci.sh` with the default 180 s load, run by the harness so it can set `BUILD_DIR`, the shared FetchContent sources and the ports.
  - Copies all artifacts into `runs/<run-id>/baseline/ci-artifacts/`.
- **Output:** `baseline/ci-artifacts/*`, `baseline/stages.json` (exit code and duration for each stage).
- Stage exit codes are recorded but **not** treated as the verdict (research §2: the load stage "passed" while the log shows defects).

### 5.2 `heal triage` — evidence → clusters (deterministic)

**Detectors.** Each produces *evidence items* `{id, source, signature, location, excerpt, count, first_seen}`:

| Source | Detector | Emits |
|--------|----------|-------|
| build / test compile | Compiler diagnostics from `build.txt` / `test.txt` | one item per `file:line: error` (warnings: low priority) |
| lint | clang-tidy `file:line:col: severity: msg [check]` | one item per finding (errors in scope; warnings reported, low priority) |
| tests | `junit.xml`; `test.txt` for assertion text | one item per failing test case; a `*_NOT_BUILT` entry is linked to the compile items it is masking |
| log | `service.log` checked against a machine-readable copy of service spec §7 | items for: events not in the spec; wrong level for the event; `check_crashed` / `cycle_crashed` / `request_failed` (always defects per spec); exception detail blocks; unparseable lines; 5xx requests whose input was valid |
| log invariants | Cross-line checks | e.g. a DOWN transition before `failure_threshold` consecutive failures; UP without a successful check; duplicate `seed_monitor_created` for one URL after the restart; lifecycle events out of order |
| DB | SQL invariant queries on `url_monitor.db` | e.g. duplicate monitors by URL; transitions without a matching check; status inconsistent with the latest checks |
| load client | `load.txt` status counts | 5xx count > 0 |

Expected noise is **not** an item: a backend that `fake_fleet.py` declares down, flapping or slow, which produces `check_completed` WARNING and `status_transition` lines at the levels the spec requires. `fake_fleet.py` profiles are treated as the expected behaviour of each backend.

**Normalisation and clustering.**
- Signatures strip ids, timestamps, durations, ports, request ids and URLs down to their path template.
- Items with an equal `(source kind, signature)` form one **cluster** `C-<nn>` with a count and up to 10 representative excerpts.

**Flake check.**
- Every failing test case is re-run K=5 times in isolation (`--gtest_filter`, `--gtest_repeat`).
- A mix of passes and fails gives `flaky=true`, with the pass/fail ratio recorded. Always fails gives `flaky=false`.

**Masking.** When the test binary or the service doesn't build, the triage marks the downstream stages as **unobserved** and says so in every report: "N failures may be hidden".

**Outputs:**
- `triage/evidence.jsonl`
- `triage/clusters.json`
- `triage/flake.json`
- `triage/evidence-pack/C-<nn>.md`: a bounded excerpt per cluster, plus the relevant service spec sections
- `agent/tasks/triage.json`

Every agent task gets a query tool: `heal log grep --event <e> [--monitor <id>] [--limit N]` and `heal log around <line> [--context N]`, so the agent never opens the full log.

### 5.3 Agent steps: domain analysis and triage lead

Triage is done in two agent stages (see `design.md` §3.1):

1. **Domain analysts** (`heal-build-analyst`, `heal-test-analyst`, `heal-runtime-analyst`). Each gets `agent/tasks/analyze-<domain>.json` with only its domain's clusters and evidence pack, and writes `agent/out/analyze-<domain>.json`: for every cluster of its domain, a proposed disposition, a spec citation and hypotheses. `heal accept analyze` checks schema and per-domain coverage.
2. **Triage lead** (`heal-triage-lead`). Gets `agent/tasks/triage-lead.json`, which points to the accepted analyst outputs and the cluster index (not the raw evidence). It writes the final `agent/out/triage.json`, merging clusters from different domains into one bug when they share a root cause.

- **Final output:** `agent/out/triage.json`. Every cluster id must appear exactly once with one disposition:

| Disposition | Meaning | Required fields |
|-------------|---------|-----------------|
| `bug` | Belongs to bug `B-<n>` (several clusters may map to one bug) | `bug_id` |
| `flaky` | Non-deterministic test | must agree with `flake.json`, otherwise rejected |
| `environment` | Caused by the machine or setup, not code (e.g. a test needing the fleet on :8900) | `remediation` |
| `expected` | The service behaving correctly per spec | `spec_ref` |
| `undetermined` | Not enough evidence | `reason` |

- Each **bug** has:
  - `title`;
  - `class`: `regression` (code wrong vs spec) | `test_defect` (test wrong vs spec) | `environment_in_repo` (fixable in repo, e.g. test setup) | `undetermined`;
  - `spec_ref` (**required** for `regression` and `test_defect`);
  - `clusters[]`;
  - `hypotheses[]`, ranked, each with `statement`, `evidence_refs[]` and `suspect_locations[]`;
  - `masked_by` (optional bug id);
  - `severity`: blocker | high | medium | low.
- `heal accept triage` validates the file:
  - it matches the JSON schema;
  - every cluster is covered, with none missing, duplicated or unknown;
  - each spec reference points at a section that exists;
  - every `flaky` verdict agrees with `flake.json`.
- On failure it prints the exact problems and stops. The agent is re-prompted with that list.
- **Output after accept:** `bugs/B-<n>/bug.json` and `bugs/B-<n>/report.md` (evidence, hypotheses, the clusters that make up the bug, counts).

### 5.4 Reproduction and fix (`heal repro`, `heal propose`)

Agents don't write patch files by hand. The harness gives each one a **draft worktree** (a git worktree of the base under `runs/<id>/drafts/`), the agent edits files there, and on `accept` the harness captures `git diff` as the patch. The agent never runs git, builds or tests.

**Reproduction: once per bug, by `heal-reproducer`.**
- `heal repro` creates `drafts/B-<n>/repro/` and `agent/tasks/repro-B-<n>.json` (bug, hypotheses, evidence pack, test support helpers, allowed paths: `tests/**` and `CMakeLists.txt` only).
- The reproducer writes one of:
  - a minimal new or changed GoogleTest case under `tests/` that fails on the base;
  - for `test_defect` bugs: `agent/out/repro-B-<n>.json` naming the existing failing test, and no diff;
  - for runtime-only bugs where a unit test isn't feasible: `agent/out/repro-B-<n>.json` describing a deterministic check (a 60 s load run plus a log or DB signature that must be absent).
- `heal accept repro` captures `repro.patch`, checks paths, then runs **V3 once per bug**: the repro must fail on the base. A repro that passes is rejected before any fix is written.
- The accepted repro is shared by **all** candidates of the bug, so every candidate is measured against the same test and no fixer can shape the test around its own fix.

**Fixes: by `heal-fixer`.**
- `heal propose` creates `drafts/B-<n>/cand-<k>/` (k = 1..3), each a worktree of the base **with the repro commit applied**, and `agent/tasks/fix-B-<n>.json`.
- For each candidate the fixer edits its draft and writes `agent/out/fix-B-<n>/cand-<k>.json`: `strategy` (one line: how this differs from the other candidates), `rationale`, `risk`, `spec_ref`. It may leave unused drafts empty.
- The fixer must not change the repro. Any change to the repro's files makes the candidate fail V1.
- `heal accept fix` captures each `fix.patch`.

- **Allowed paths:**

  | Path | Rule |
  |------|------|
  | `url-monitor-service/src/**` | always allowed |
  | `url-monitor-service/tests/**` | allowed; changing or deleting an **existing assertion** requires bug class `test_defect` |
  | `CMakeLists.txt` | only for adding or renaming test files |
  | `docs/spec.md`, `scripts/**`, `data/**`, `.clang-tidy` | read-only |

- The harness checks that every bug has 1–3 candidates or an explicit `no_fix_reason`. Patches whose diffs are identical once whitespace is ignored are collapsed into one.

### 5.5 `heal verify` — deterministic verification

For each candidate the harness creates branch `heal/<run-id>/B-<n>/cand-<k>` from the base with **two commits**:
1. the shared reproduction of the bug (V3 already passed at `accept repro`);
2. the candidate's fix.

Then it runs the checks below in its own worktree (shared FetchContent sources, its own `BUILD_DIR`), with up to 4 candidates in parallel and load runs on distinct port pairs. Each check is pass / fail / skipped / n/a:

| # | Check | Pass condition |
|---|-------|----------------|
| V1 | Applies | Both patches apply cleanly; only allowed paths are touched; the fix doesn't modify the repro's files |
| V2 | Builds | Service and test binary compile at commit 2 |
| V3 | Repro fails before | Checked once per bug at `accept repro` and copied into every candidate's result: at commit 1 the repro fails (for a test-defect bug: the existing test fails on the base). A repro that passes before the fix proves nothing and is **rejected** |
| V4 | Repro passes after | At commit 2 the repro passes, 5 times in a row (`--gtest_repeat=5`) |
| V5 | No regressions | Every test that passed on the base still passes. Newly revealed failures (previously masked) are **reported, not counted as regressions** |
| V6 | Lint | No new clang-tidy findings in the changed files; the lint clusters of this bug are gone |
| V7 | Log/DB signature | For bugs with log, DB or load clusters: a 60 s load run in which every cluster signature of this bug is absent, and no new error-level signatures appear |
| V8 | Scope | Diff size (files and lines) recorded; an existing assertion changed without class `test_defect` fails the check |

- A candidate is **verified** only if every applicable check passes.
- **Outputs:** `verify/B-<n>/cand-<k>/result.json` (every check, its command, exit code, duration and log path), the logs themselves, and `diff.patch` / `diffstat.txt`.
- The agent never writes into `verify/`.

### 5.6 `heal recommend` — combination + report

- **Per bug**, the default pick is:
  - the verified candidate with the fewest V5 "newly revealed" failures, then the smallest diff, then the lowest candidate index;
  - `none` if no candidate is verified.
- **Trial merge:** the harness merges the recommended set onto the base in severity order (blockers first) in a scratch worktree, then builds and runs the tests.
- **Conflicts:**
  - Any textual conflict is reported as a pair: which candidates, which files.
  - Any test that passes for each candidate alone but fails in the combination is reported as an **interaction**.
  - The recommendation doesn't change automatically; conflicts are flagged for the human.
- **Outputs:**
  - `REPORT.md` (see §6)
  - `selection.yaml`, pre-filled with the recommendation
  - `recommend/trial.json`

### 5.7 `heal integrate`

- **Input:** `selection.yaml`, in which each bug maps to `cand-<k>` or `none`.
- **Behaviour:**
  - Creates `heal/<run-id>/integration` from the base and merges each selected candidate branch (`--no-ff`) in severity order.
  - **On conflict** it stops and leaves the worktree mid-merge. It prints the conflicting files and the commands to resolve them. `heal integrate --continue` resumes after the human resolves.
  - Then it runs the **full CI** (180 s load, full lint) and the same triage detectors as §5.2.
- **Output:** `integration/REPORT.md` with:
  - per selected bug: whether every cluster signature of that bug is **gone** in the integration run (confirmed fixed) or **still present**;
  - new clusters (revealed or introduced);
  - the overall stage summary;
  - a final verdict: **GREEN** (all stages pass and there are no unexplained log, DB or load clusters) or **RED**, together with the exact next command.
- The harness never touches `main` and never pushes.

### 5.8 Next iteration

- `heal start --from heal/<run-id>/integration` starts a new run directory.
- It carries forward a link to the previous run and the list of bugs previously judged `expected`, `environment` or `flaky`, so they are labelled "seen before" rather than re-triaged from scratch. They still appear in the coverage check.

---

## 6. What the human sees

### `REPORT.md` (one file, read top to bottom in minutes)

1. **Header:** run id, base ref, stage results, counts (clusters → bugs, flaky, environment, expected), any **masking warning**.
2. **Recommendation table:** one row per bug with columns bug, class, severity, recommended candidate, verified, diffstat and conflicts. This is the whole decision on one screen.
3. **Per bug** (aim: decide in under 2 minutes):
   - **one-line title;**
   - **class and spec reference** (quoted spec sentence);
   - **evidence:** counts per cluster plus 3 representative lines;
   - **top hypothesis;**
   - **reproduction:** test name and how to run it;
   - **candidate comparison table** with columns strategy, V1–V8 ✓/✗, files and lines changed, and newly revealed failures;
   - **inline diff of each verified candidate** (folded with `<details>` if longer than 40 lines).
4. **Non-bug dispositions:** flaky (with pass ratio), environment (with remediation), expected (with spec reference), undetermined (with reason).
5. **Next step:** "edit `selection.yaml`, then run `heal integrate`".

### `selection.yaml`

```yaml
run: 20261216-153000
picks:
  B-1: cand-1   # recommended
  B-2: cand-2   # recommended
  B-3: none     # no verified candidate
```

### `heal status`

Prints the current step, what is pending (e.g. "agent output missing for fix-B-3"), validation errors and the next command.

---

## 7. Agent interface (Claude Code now; Copilot or an API later)

- **Contract:** every agent step is defined by
  - a task file `agent/tasks/<step>.json` holding the step name, the schema version, the input paths, the draft worktree (if any), the allowed paths and the output path, and
  - a JSON schema for its output, stored in the harness.
- **Single definition per agent** in `harness/agents/<name>/` (`role.md`, `task.schema.json`, `output.schema.json`). Host-specific files are generated from it by `heal agents sync`.
- **Interchangeable executors:** the harness talks only to an `AgentRunner` boundary:
  - `ClaudeCodeRunner` (now): `heal` writes the task and prints which subagent to run on it. The Claude Code session (by hand, or the `/heal-cycle` command) starts the subagent with the task file path, then runs `heal accept <step>`.
  - `CopilotRunner` and `ApiRunner` (later): the same task, role and output files, a different host.
- **Claude Code configuration** in the workspace `exercises/cpp/self-healing-ci/`:
  - `CLAUDE.md`: global rules — the role split from §3, allowed paths, the service is changed only through the harness, never run git/cmake/ctest/`ci.sh` directly, use `heal log|db` instead of opening big artifacts, cite the spec.
  - `.claude/agents/heal-<name>.md` (generated): one subagent per agent in `design.md` §3, with its tools restricted (read and search everywhere; write and edit only where its task allows; Bash only for `heal log|db|status`).
  - `.claude/commands/heal-<step>.md` (generated): one slash command per step, plus `/heal-cycle`, which runs script steps and subagents in order and stops at the human gate.
- **The orchestrating session is bound by the same rules:** it runs `heal` and starts subagents, and never edits `url-monitor-service/` itself (G1 is checked at every `accept`).
- **How skipped work and unearned claims are caught:**
  - coverage validation (every task id has exactly one answer);
  - schema validation;
  - drafts' diffs must stay inside allowed paths;
  - V3 rejects a repro that doesn't fail before the fix;
  - any "fixed" or "verified" field in agent output is ignored (only `verify/` decides);
  - every agent output is stored next to its task, so the record can be audited.

## 8. Run directory layout

```
runs/<run-id>/
  state.json                 step status, timestamps, invalidation
  baseline/                  ci-artifacts/, stages.json
  triage/                    evidence.jsonl, clusters.json, flake.json, evidence-pack/
  agent/tasks/               analyze-<domain>.json, triage-lead.json, repro-B-<n>.json, fix-B-<n>.json, review.json
  agent/out/                 analyze-<domain>.json, triage.json, repro-B-<n>.json?, fix-B-<n>/cand-<k>.json, review/B-<n>.md, *.rejected.md
  drafts/B-<n>/              repro/, cand-<k>/   (agent-edited worktrees)
  bugs/B-<n>/                bug.json, report.md, repro.patch (captured at accept repro)
  verify/B-<n>/cand-<k>/     result.json, logs/, diff.patch, diffstat.txt
  recommend/                 trial.json
  REPORT.md
  selection.yaml
  integration/               ci-artifacts/, triage/, REPORT.md
  worktrees/                 base/, B-<n>-cand-<k>/, trial/, integration/
```

## 9. Guarantees (testable)

- **G1.** No harness step or agent modifies the exercise repo (its `url-monitor-service/` is only read) or the sandbox's `main`. All changes live in draft worktrees and on `heal/*` branches. Every `accept` checks that the main checkout's service tree is unchanged.
- **G2.** Every evidence item belongs to exactly one cluster, and every cluster has exactly one disposition. The report shows the totals, so nothing is silently dropped.
- **G3.** A candidate is shown as "verified" only when `verify/.../result.json` says so.
- **G4.** Given the same artifacts, triage produces the same clusters (no randomness, stable ordering).
- **G5.** The harness only proposes. It never selects; `selection.yaml` is the only input to integration.
- **G6.** Every report states what was not observable (masked stages).

## 10. Acceptance criteria (for Implement)

1. **Baseline triage.** `heal start` + `heal triage` on the current `main` gives a cluster list in which the test-compile error is a blocker bug that masks the test stage, the lint error is a bug, and the log clusters (`check_crashed`, `std::invalid_argument`, 5xx) appear.
2. **Rejection paths.** An agent output that omits a cluster, or proposes a repro that already passes, is rejected with a clear message.
3. **Full iteration.** One full iteration ends with an integration branch, a re-run CI and an integration report.
4. **Re-run.** A second iteration can be started from that integration branch.
5. **Live run.** The final deliverable is a live run that ends GREEN, or RED with a report explaining what is still failing.

## 11. Resolved review points (2026-12-16)

- **Load length per candidate:** 60 s for V7 is enough.
- **Flake re-runs:** K defaults to 5 and is configurable (`--flake-runs`).
- **Interactions:** always left to the human. The recommender flags them and never drops a candidate on its own.
