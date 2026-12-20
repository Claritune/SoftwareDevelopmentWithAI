# QRSPI — Question: Self-Healing CI Harness

Date: 2026-12-16
Phase: Question (no research conclusions, no design yet)

## Goal summary

Build a local Python 3.11+ harness that takes a red CI run of `url-monitor-service/` (C++20, CMake, GoogleTest), turns build/lint/test/log evidence into a short list of distinct bugs, proposes one or more candidate fixes per bug on separate git branches, verifies each candidate deterministically, recommends a combination, lets a human pick one (or none) per bug, merges the picks into a fresh integration branch and re-runs CI there — repeatable until green. Agent steps run in Copilot Chat today and must be swappable for an LLM API later.

## Known constraints (from `README.md` and the service docs)

- Fixes to the service happen only through the harness, never by hand.
- The harness never merges to `main` and never decides what ships.
- `docs/spec.md` is the source of truth when code and tests disagree.
- `scripts/ci.sh` runs all four stages (build, lint, test, load) even after failures and writes evidence to `ci-artifacts/`; `LOAD_DURATION` / `SKIP_LOAD` control the load stage.
- QRSPI outputs live in `docs/qrspi/`; Specify and Plan need instructor review before Implement.

## Early observation that shapes the questions

The current `ci-artifacts/test.txt` shows the test binary **does not compile** (`check_url` undeclared in `test_probe.cpp` and `test_fleet_smoke.cpp`), so ctest reports a single `url_monitor_tests_NOT_BUILT`. The "hundreds of failing tests" are hidden behind this one compile error. Build of the service itself passes; lint produces output (not yet classified). This means the harness must handle failures that *mask* other failures, i.e. it is inherently multi-round.

---

## Questions

### A. Scope and inputs

1. **What exactly is the harness's input: a fresh CI run it triggers itself, or an existing `ci-artifacts/` directory?**
   - *Why it matters*: Determines whether the harness owns running `ci.sh` (and its duration/flakiness) or is a pure analyser of evidence.
   - *Default if unanswered*: The harness can do both: `collect` runs `ci.sh` on a given branch/worktree and snapshots `ci-artifacts/` into a run directory; `triage` works from any snapshot.

2. **Which CI stages count as "red" for the harness? Are clang-tidy lint findings bugs to fix, or noise?**
   - *Why it matters*: Lint output may be large and mostly stylistic; including it changes the bug count and fix scope.
   - *Default if unanswered*: A lint stage *failure* (non-zero exit / errors) is in scope; warnings are reported but treated as low priority and not auto-fixed unless they point at a real defect (e.g. bugprone-*, concurrency checks).

3. **How long may one full pipeline run take, and how many times may the harness run it per iteration?** Verifying N candidates × full CI (including a 3-minute load stage) could take a long time.
   - *Why it matters*: Drives whether verification uses the full pipeline per candidate or a targeted subset plus one full run on the integration branch.
   - *Default if unanswered*: Per-candidate verification = build + full test suite + a short load run (`LOAD_DURATION=60`) when the bug was log-derived; the integration branch gets the full default pipeline.

4. **Can candidates be verified in parallel (separate git worktrees with separate `build/` dirs), given a full fresh compile takes ~1 minute and the load stage binds fixed ports (8000, 8900)?**
   - *Why it matters*: Parallel load runs would collide on ports and the fleet; sequential is slow.
   - *Default if unanswered*: Build+test in parallel worktrees (each with its own `BUILD_DIR`); load stages run sequentially. Ports are not changed in the service.

### B. Turning evidence into bugs

5. **How should the harness treat failures that mask others (e.g. the current test compile error hiding the whole suite)?**
   - *Why it matters*: The first iteration may see one "bug" whose fix reveals hundreds of test failures; the harness must not report "1 bug, done".
   - *Default if unanswered*: Blocking failures (build/test-compile) are triaged first and the report states that downstream stages were not observable; Requirement 10 (re-run from the new branch) is the main mechanism, and a candidate's verification report includes newly revealed failures.

6. **What is the clustering key for "distinct bug"?** Options: failing test name/suite, assertion message signature, stack/exception type, log event name + fields, source file touched.
   - *Why it matters*: Under-clustering floods the human; over-clustering hides separate bugs behind one fix.
   - *Default if unanswered*: Deterministic pre-clustering by normalised signature (stage + test suite + assertion/exception type + log event name, with ids/timestamps/URLs normalised), then an agent step that may merge clusters only with a written justification referencing evidence; the script keeps the mapping so nothing is dropped.

7. **How does the harness know which log lines are bugs versus the service correctly reporting a down backend?** Spec §7 lists events and levels, and `fake_fleet.py` intentionally has down/flaky/slow backends.
   - *Why it matters*: Without a baseline, every `status_transition` ERROR looks like a bug.
   - *Default if unanswered*: Encode spec §7 as a machine-readable allow-list (event → expected level, expected fields) and use `fake_fleet.py`'s declared behaviours as expected outcomes per monitor; anomalies are: events not in the spec, wrong level, exceptions/stack details, malformed lines, 5xx on valid API requests, invariant violations (e.g. state flips inconsistent with threshold), duplicates after the mid-run restart. Is it acceptable for the harness to read `fake_fleet.py` as ground truth, or is that "cheating"?

8. **Is the SQLite database (`url_monitor.db`) from the load run in scope as evidence?**
   - *Why it matters*: Some bugs (duplicate seeds after restart, wrong transitions, bad timestamps) may be easier to prove with SQL queries than from logs.
   - *Default if unanswered*: Yes; the harness runs deterministic invariant queries on it.

9. **How is "flaky" established?** By rerunning failed tests N times, by comparing across CI runs, or by reading the test code for timing/network dependence?
   - *Why it matters*: Flaky classification must be deterministic evidence, not the agent's opinion (Requirement 6 spirit).
   - *Default if unanswered*: Re-run each failing test K=5 times in isolation (`--gtest_filter`, `--gtest_repeat`); pass-and-fail mixed ⇒ flaky. Agent may then hypothesise *why*.

10. **How is "test defect" vs "real regression" decided?**
    - *Why it matters*: The fix lands in a different place (test vs `src/`), and the spec is the arbiter.
    - *Default if unanswered*: The agent must cite the specific `docs/spec.md` section that the test or code contradicts; without a citation the bug is marked "undetermined" and both directions may be offered as candidates.

11. **What counts as an "environment issue" and what should the harness do with one?** (e.g. missing clang-tidy, SDK path, no network for CMake FetchContent, port in use, `test_fleet_smoke` needing the fleet running.)
    - *Why it matters*: These should not produce code-fix branches, but may need a different remedy (CI script / test setup).
    - *Default if unanswered*: Environment issues are reported with remediation instructions; a candidate fix is only produced if the fix lives in the repo (e.g. test fixture setup), never by changing the machine.

### C. Fix candidates and verification

12. **How many candidates per bug, and what makes two candidates "different"?**
    - *Why it matters*: Requirement 5 asks for alternatives; near-duplicates waste the reviewer's time.
    - *Default if unanswered*: 1–3 per bug, each with a stated strategy (e.g. "fix in code to match spec" vs "fix the test" vs "minimal guard vs proper refactor"); identical diffs are deduplicated by the script.

13. **What is the deterministic verification contract for one candidate?** Suggested: (a) applies cleanly on the base branch, (b) builds, (c) the bug's reproduction now passes and failed before, (d) no previously passing test regresses, (e) lint does not get worse, (f) for log-derived bugs the triggering log signature disappears in a load run, (g) the diff only touches allowed paths.
    - *Why it matters*: Defines "verified" independently of the agent.
    - *Default if unanswered*: All of (a)–(g); results recorded as machine-readable JSON per candidate.

14. **What form does the "minimal reproduction" take?** A new GoogleTest case, a gtest filter on an existing test, a shell/curl script against the running service, or a SQL query on the DB?
    - *Why it matters*: The reproduction is what makes verification (c) possible; for log-only bugs there may be no failing test yet.
    - *Default if unanswered*: Preferred: a new failing GoogleTest added on the candidate branch (and kept as a regression test). Fallback: a scripted repro the harness can run deterministically.

15. **May candidate fixes modify tests, the spec, `CMakeLists.txt`, `scripts/` or the seed data?**
    - *Why it matters*: A fix that "passes" by weakening tests or changing the spec defeats the purpose.
    - *Default if unanswered*: `src/` and `tests/` are allowed; editing or deleting an existing test assertion requires the bug to be classified as "test defect" with a spec citation; `docs/spec.md`, `scripts/`, seed data and CI config are read-only.

### D. Recommendation, human review and integration

16. **How should the recommended combination be chosen when candidates conflict (textual merge conflict or behavioural interaction)?**
    - *Why it matters*: Each candidate is verified alone; combinations may fail together.
    - *Default if unanswered*: Script tries the recommended set merged in dependency order and reports conflicts; recommendation prefers verified, smallest-diff, spec-cited candidates. Combination is checked with build+test before it is presented.

17. **What does the human review interface look like?** A Markdown report + CLI prompt, a generated HTML page, or a YAML/JSON selection file the developer edits?
    - *Why it matters*: Requirement 8 says "quickly" — the target is under two minutes per bug.
    - *Default if unanswered*: A single generated Markdown (and/or static HTML) report per bug — evidence, hypothesis, per-candidate diff stat + verification table — plus a `selection.yaml` pre-filled with the recommendation that the human edits and then runs `harness integrate`.

18. **Naming and lifecycle of branches**: base branch, candidate branches, integration branches — where do they live and when are they cleaned up?
    - *Why it matters*: Multiple iterations will produce many branches; the human must be able to tell them apart.
    - *Default if unanswered*: `heal/<run-id>/bug-<n>/cand-<k>` and `heal/<run-id>/integration`; next iteration bases on the previous integration branch; nothing is deleted automatically.

19. **When should the loop stop?** Max iterations, "no new bugs found", or always one iteration per human command?
    - *Why it matters*: Requirement 10 allows re-running; Constraint 3 forbids autonomous shipping.
    - *Default if unanswered*: One iteration per explicit human command; the harness reports what remains red and suggests running again from the integration branch.

### E. Agent boundary (Copilot now, API later)

20. **What is the contract between the harness and the agent?**
    - *Why it matters*: The constraint requires swapping Copilot for an API without rewriting.
    - *Default if unanswered*: Each agent step is a task file (`task.json` + prompt Markdown with bounded evidence excerpts) written by the script, and a required output file with a JSON schema (`hypotheses.json`, `candidates/<k>.patch` + `candidate.json`). The script validates outputs against the schema and refuses to continue on missing/invalid items. A future API runner just reads the same task and writes the same output.

21. **How much may the agent read directly from the repo versus only what the harness hands it?**
    - *Why it matters*: The log is too big for context; but forbidding repo access makes root-causing hard.
    - *Default if unanswered*: The agent gets a curated evidence pack (clustered signatures, counts, 5–20 representative log lines/test failures, relevant spec sections) and may read source files freely; it may run the harness's query commands (e.g. `harness log grep --event X`) rather than open the full log.

22. **How does the harness detect an agent that skips items or claims unearned success?**
    - *Why it matters*: Explicit concern in the README.
    - *Default if unanswered*: Every cluster ID handed out must come back with a disposition (bug / merged-into / flaky / env / not-a-bug + reason); missing IDs fail validation. "Fixed" status is only ever set by the verifier, never accepted from the agent's output.

23. **Is Copilot in agent mode allowed to run git and build commands itself, or only to write files the harness then commits?**
    - *Why it matters*: Branch hygiene and reproducibility; an API-based agent later will likely only return patches.
    - *Default if unanswered*: The agent only writes patches/files into the run directory; the harness owns git (worktrees, branches, commits) and all builds.

### F. Practicalities

24. **Where does the harness code live and how is it run?** (e.g. `harness/` at the exercise root, a `uv` project, CLI entry point `heal`.)
    - *Default if unanswered*: `harness/` at the exercise root as its own `uv` project with a `heal` CLI; Copilot configuration in `.github/` (instructions, prompt files, custom agents).

25. **Is the git repo shared with other exercises a problem for branching?** The exercise sits inside a larger repo whose `main` holds other work.
    - *Default if unanswered*: Branch from the current commit of `main`; use git worktrees under a gitignored directory so the main working tree is never touched; commits touch only `url-monitor-service/`.

26. **How will we judge completeness (the optional Verify phase)?** Is there an instructor answer key of seeded defects we can compare against at the end, or should we rely on independent signals (e.g. green CI + clean log invariants)?
    - *Default if unanswered*: No answer key during the work; completeness is measured by green pipeline + zero unexplained log anomalies + every cluster accounted for.

---

## Assumptions (to confirm or reject)

- A1. The service's seeded defects are in `src/` and/or `tests/`; the CI script, fake fleet, load generator and spec are correct and trustworthy.
- A2. The toolchain on this machine (Apple Clang, Homebrew LLVM 22 clang-tidy, CMake, uv) is the reference environment; a failure caused by it is an environment issue, not a service bug.
- A3. Network access is available for the first CMake configure in each new worktree (or we can share the `_deps` download cache).
- A4. Determinism means: same inputs ⇒ same verdict, with flaky behaviour handled by repetition counts, not by agent judgment.
- A5. A single human operator runs the harness locally; no multi-user or CI-server concerns.
- A6. It is acceptable for one harness iteration to end with some bugs still open, as long as the report says so clearly.
