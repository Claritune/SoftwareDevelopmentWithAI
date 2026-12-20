# QRSPI — High-level design: Self-Healing CI Harness

Date: 2026-12-16
Status: **Accepted** (2026-12-16), with the agent host changed to Claude Code
Builds on: `spec.md` (what), `research.md` (infrastructure). This document covers **how the harness is put together** and **which agents it uses**. Step-by-step work breakdown belongs to Plan.

---

## 1. Design principles

1. **Script first, agent second.**
   - The agent is only called where judgment is needed: what a failure *means*, why it happens, and how to fix it.
   - Anything countable, parseable or verifiable is code.
2. **Narrow agents with narrow inputs.**
   - Each agent has one job, one task file, one output schema and a bounded evidence pack.
   - Small, focused agents are easier to check and to replace with an API later.
3. **Files are the only interface.**
   - Agents and the harness hand work to each other through files in `runs/<id>/agent/`.
   - No hidden state lives in a chat.
4. **Independent checks.**
   - The agent that writes the reproduction is not the agent that writes the fix.
   - The harness, never an agent, decides whether a fix works.
5. **Restartable, deterministic pipeline.**
   - Each step reads files and writes files.
   - `state.json` records what is done and what a re-run invalidates.

---

## 2. Component overview

```mermaid
flowchart LR
  subgraph Harness["heal (Python, deterministic)"]
    CLI[cli + state]
    RUN[ci runner]
    GIT[git/worktree manager]
    PAR[parsers]
    DET[detectors + rules]
    CLU[clusterer + flake checker]
    AG[agent gateway]
    VER[verifier]
    REC[recommender]
    REP[report writer]
    INT[integrator]
  end
  subgraph Agents["Agents (Claude Code subagents now; Copilot / API later)"]
    A1[build-analyst]
    A2[test-analyst]
    A3[runtime-analyst]
    A4[triage-lead]
    A5[reproducer]
    A6[fixer]
    A7[reviewer]
  end
  SUT[(url-monitor-service<br/>on heal/* worktrees)]
  FS[("runs/#lt;id#gt;/ files")]

  CLI --> RUN --> SUT
  RUN --> PAR --> DET --> CLU --> AG
  AG <-->|task / output files| Agents
  AG --> VER --> REC --> REP
  REP --> FS
  INT --> GIT --> SUT
  VER --> GIT
```

### 2.1 Harness modules

| Module | Responsibility | Key inputs → outputs |
|--------|----------------|----------------------|
| `cli`, `state` | `heal` subcommands, `heal status`, step ordering, invalidating later steps | `state.json` |
| `config` | Paths, ports, K flake runs, load durations, parallelism, allowed paths | `heal.toml` (defaults built in) |
| `gitops` | Branches `heal/<run>/…`, worktrees, two-commit candidates, merges, diffstat | refs → worktrees |
| `ci_runner` | Runs the stages build / lint (all or changed files) / test / load in a worktree, with its own `BUILD_DIR`, shared FetchContent sources and a port pair | worktree → `ci-artifacts/`, `stages.json` |
| `parsers` | Compiler diagnostics, clang-tidy, junit + gtest text, `load.txt`, `service.log` (events and exception blocks), SQLite reader | artifacts → typed records |
| `rules` | Machine-readable service spec §7 (event → logger, level), fleet expectations from `fake_fleet.py` profiles, log and DB invariants | records → evidence items |
| `cluster` | Normalise signatures, group items, choose representative excerpts, link masking (`NOT_BUILT` → compile items) | evidence → `clusters.json` |
| `flake` | Re-run failing gtests K times in isolation | failing tests → `flake.json` |
| `logq` | `heal log grep/around`, `heal db query` (read-only): the agent's window onto the large artifacts | artifacts → bounded text |
| `agent_gateway` | Builds task files and evidence packs, validates outputs (schema, coverage, cross-checks), `AgentRunner` interface | clusters/bugs ↔ `agent/` |
| `verifier` | Checks V1–V8 for each candidate, run in parallel worktrees | candidate → `result.json` |
| `recommender` | Default pick per bug, trial merge, conflict and interaction detection | results → `trial.json`, `selection.yaml` |
| `report` | `REPORT.md`, `bugs/B-n/report.md`, `integration/REPORT.md` | everything → Markdown |
| `integrator` | Merge the selection, pause on conflict, full CI, re-triage, GREEN/RED verdict | `selection.yaml` → integration branch + report |

Stack: Python 3.11, a `uv` project in `harness/`, standard library plus `pydantic` (schemas), `pyyaml` and `typer` (CLI). No services or databases.

---

## 3. Agent roster

Seven agents. Triage is split **by evidence domain**, because each domain needs different context and different skills (reading compiler errors is not reading a production log). One **lead** then joins findings across domains into bugs, since one root cause often shows up in several domains, e.g. a `check_crashed` in the log and a failing checker test.

### 3.1 Triage phase

| Agent | Called when | Sees | Produces | Must not |
|-------|-------------|------|----------|----------|
| **build-analyst** | Clusters from build, test compile or lint exist | Compiler and clang-tidy clusters, the source files they point to, `.clang-tidy`, service spec | For each cluster: what is wrong, whether it masks other stages, and whether the code or the test is out of line with the spec/API (e.g. tests call `check_url`, the header declares `probe_url`) | Guess at runtime behaviour |
| **test-analyst** | Failing-test clusters exist (only after the suite compiles) | Failing test cases with assertion text, `flake.json`, the test source, the code under test, the matching spec sections | For each cluster: regression vs test defect vs flaky vs environment, with a spec citation; hypotheses | Overrule `flake.json` |
| **runtime-analyst** | Log, DB or load-client clusters exist | Log clusters with excerpts, `heal log …` / `heal db query` tools, service spec §7, fleet profile summary, related source | For each cluster: defect vs expected behaviour, with a spec citation; hypotheses with suspect locations; whether the restart is involved | Open the full log; call a down backend a bug when the fleet declares it down |
| **triage-lead** | After the domain analysts | All analyst outputs (not the raw evidence), cluster index | Final `triage.json`: exactly one disposition per cluster, clusters merged into bugs `B-n`, class, severity, `masked_by`, ranked hypotheses | Invent clusters; drop any |

Notes:
- The harness only issues tasks for domains that have clusters. Most first iterations will be build-analyst → triage-lead, because the test binary doesn't compile and masks the test domain.
- The analysts work independently and can run as parallel Claude Code subagents.

### 3.2 Fix phase

| Agent | Called when | Sees | Produces | Must not |
|-------|-------------|------|----------|----------|
| **reproducer** | Once per bug | `bug.json`, evidence pack, source, test support (`tests/support.hpp`: `DbTest`, `MockHttpClient`, `LogCapture`) | `repro.patch`: a minimal failing GoogleTest, *or* `repro.json` (a load + log/DB signature check) for runtime-only bugs, *or* a pointer to the existing failing test for test defects | Touch `src/`; write a fix |
| **fixer** | Once per bug, after the repro has passed V3 (it fails on the base) | `bug.json`, hypotheses, the repro (read-only), source, allowed paths | 1–3 candidates, each with a different stated **strategy** (e.g. align the code with the spec vs align the test with the spec, minimal guard vs structural fix): `fix.patch` + `candidate.json` | Modify the repro; claim verification |
| **reviewer** | After `verify`, before `recommend` | Verified and failed results, diffs, bug report | `review.md` for each bug: 3–5 lines comparing the candidates for the human (risk, what each changes, spec fit). Advisory only | Change the pick; touch code |

**Change to the spec (§5.4):** the reproduction is written **once per bug by the reproducer** and shared by all candidates. Each candidate is then `repro commit + fix commit`.
- **Why:** every candidate is measured against the same test, and the fixer can't shape the test around its own fix.
- **V3 (fails before)** is checked once per bug, right after the reproducer, so a weak repro is rejected before any fix is written.

### 3.3 What is not an agent (and why)

| Job | Done by | Reason |
|-----|---------|--------|
| Running build, lint, tests, load | `ci_runner` | Mechanical; needs to be reproducible |
| Parsing and clustering, incl. the log | `parsers`, `cluster` | Deterministic, fast (milliseconds over the whole log), testable; satisfies G2 and G4 |
| Flakiness | `flake` | A count of re-runs, not an opinion |
| "Is this fix good?" | `verifier` | Requirement 6 |
| Default recommendation | `recommender` | A deterministic rule; the reviewer only adds explanation |
| Merging and conflicts | `integrator` + human | Manual conflict resolution, per `answers.md` |

---

## 4. Agent contract and runtime

### 4.1 One definition, two runners

Each agent is defined once in `harness/agents/<name>/`:

```
role.md          system prompt: role, rules, what it must not do
task.schema.json schema of the task file the harness writes
output.schema.json schema the output must satisfy
```

- **Claude Code runner (now).** `heal agents sync --target claude` generates:
  - `.claude/agents/heal-<name>.md`: a subagent from `role.md`, with tools restricted to read/search, write/edit (only where the task allows) and Bash for `heal log|db|status`;
  - `.claude/commands/heal-<step>.md`: one slash command per step, plus `/heal-cycle`, which runs every script step and subagent in order and stops at the human gate (`selection.yaml`).
- **Reproducer and fixer edit draft worktrees.** They work in git worktrees under `runs/<id>/drafts/` instead of writing patch files by hand. At `accept` the harness captures the diff and checks its paths.
- **Copilot runner and API runner (later).** `--target copilot` would generate `.github/agents|prompts` from the same definitions. An API runner reads the same `role.md` and task file, exposes `heal log|db` as tools, and writes the same output file. Nothing else changes.

`CLAUDE.md` in the workspace holds the global rules for every agent and for the orchestrating session:
- write only under `runs/<id>/agent/out/` or your assigned draft worktree;
- never edit `url-monitor-service/` in the main checkout;
- never run git, cmake, ctest or `ci.sh` directly (the harness does);
- use `heal log`/`heal db` instead of opening big files;
- every classification cites `url-monitor-service/docs/spec.md`.

### 4.2 Hand-off sequence

```mermaid
sequenceDiagram
  participant H as Human
  participant S as heal (script)
  participant A as Agent (Claude Code subagent)
  H->>S: heal start / heal triage
  S->>S: run CI, parse, cluster, flake
  S-->>H: tasks ready: analyze-build, analyze-runtime
  H->>A: heal-build-analyst, heal-runtime-analyst
  A->>S: agent/out/analyze-*.json
  H->>S: heal accept analyze
  S-->>H: valid → task ready: triage-lead
  H->>A: heal-triage-lead
  A->>S: agent/out/triage.json
  H->>S: heal accept triage
  S->>S: bugs/B-n written, repro tasks
  H->>A: heal-reproducer B-n
  H->>S: heal accept repro → V3 run (must fail on base)
  H->>A: heal-fixer B-n
  H->>S: heal verify (V1–V8, parallel)
  H->>A: heal-reviewer
  H->>S: heal recommend → REPORT.md, selection.yaml
  H->>S: heal integrate
```

### 4.3 Validation at every `accept`

| Check | Applies to |
|-------|-----------|
| JSON matches the schema | all |
| Coverage: every id in the task appears exactly once in the output | analysts, lead |
| No unknown ids; no clusters outside the agent's domain | analysts, lead |
| Every spec citation resolves to an existing section heading | analysts, lead, fixer |
| `flaky` agrees with `flake.json` | test-analyst, lead |
| Patch applies; touches only allowed paths | reproducer, fixer |
| The repro fails on the base (V3) | reproducer |
| Candidates have distinct strategies and non-identical diffs | fixer |

On failure, `heal accept` writes `agent/out/<step>.rejected.md` listing every problem. The next prompt run includes that file automatically, so the agent fixes exactly what was listed.

---

## 5. Data flow and key artifacts

```
ci-artifacts ─parsers─▶ records ─rules─▶ evidence.jsonl ─cluster─▶ clusters.json ─┬▶ evidence-pack/<domain>/C-nn.md
                                                                                  └▶ tasks/analyze-<domain>.json
analyze-*.json ─▶ tasks/triage-lead.json ─▶ triage.json ─▶ bugs/B-n/bug.json
bug.json ─▶ repro ─(V3)─▶ fix tasks ─▶ candidates ─verifier─▶ verify/…/result.json
results + review.md ─recommender─▶ trial.json, REPORT.md, selection.yaml ─integrator─▶ integration/REPORT.md
```

Stable identifiers make everything traceable:
- `C-nn`: cluster; stable within a run, ordered by (domain, severity, count).
- `B-n`: bug.
- `cand-k`: candidate.
- `sig`: normalised signature, stable *across* runs. Iteration N+1 and the integration report use it to say "still present / gone / new".

---

## 6. Concurrency and resources

- **Worktrees:**
  - The base, each candidate and the trial merge each get one worktree.
  - All of them share the FetchContent sources from the main checkout's `build/_deps`, so a fresh build takes about 5 s.
- **Parallelism:**
  - The verifier runs up to 4 candidates at once (configurable).
  - The port pool for load runs is `18000+2i` / `18900+2i`.
  - `FleetSmokeTest` needs a fleet on :8900. The harness starts a fleet on 8900 during test stages only when a cluster is classified `environment` and the human enables `start_fleet_for_tests` in `heal.toml`. Otherwise it is reported as an environment issue, as the spec requires.
- **Agents:** analysts can run as parallel subagents, and so can reproducers and fixers for different bugs. The harness doesn't care about order, only that the outputs are there at `accept`.

---

## 7. Failure modes the design handles

| Situation | Handling |
|-----------|----------|
| Build or test compile fails (masking) | Only build-analyst runs. Reports carry a masking warning, and the next iteration exposes the hidden failures. |
| Agent skips a cluster or invents one | Rejected by the coverage check at `accept` |
| Agent says "fixed" | Ignored; only `verify/` decides |
| Repro already passes on the base | Rejected at V3, before any fix work |
| Fix weakens a test | V8 fails unless the bug class is `test_defect` with a spec citation |
| A fix reveals new failures | Reported as "newly revealed" (not a regression), clustered and handled in the next iteration |
| Candidates conflict, or interact badly | Flagged in `REPORT.md`; the human decides; integrate pauses on a textual conflict |
| Harness is interrupted | Steps are idempotent; `state.json` resumes; worktrees are reused |

---

## 8. Decisions requested

1. **Domain split.** Three analysts plus a lead, rather than a single triage agent. It costs a few more agent invocations per iteration, but each input stays small and focused.
2. **Reproducer separate from fixer**, with one shared repro per bug (the spec change in §3.2).
3. **Reviewer agent.** Advisory only. It could be dropped to save one invocation per iteration; the deterministic report alone already meets the spec.
4. **Generated agent files.** `.claude/agents|commands` (and later `.github/agents|prompts`) are generated from `harness/agents/` (single source of truth) rather than written by hand.
