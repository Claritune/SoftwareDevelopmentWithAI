# QRSPI — Research: infrastructure to run the harness locally

Date: 2026-12-16
Scope (from `answers.md`): we run the entire CI loop ourselves, store every output as local files, resolve merge conflicts manually, and don't care about repo hygiene. This document covers **what infrastructure is needed to run the harness on this machine**. It does not classify the service's defects; that is follow-up research.

## 1. Toolchain inventory (verified on this machine)

| Need | Found | Status |
|------|-------|--------|
| C++20 compiler with `std::format` | Apple clang 17.0.0 (arm64) | OK |
| CMake ≥ 3.21 | 4.4.0 (CMakeLists handles the 4.1 SQLite target rename) | OK |
| SQLite3, libcurl headers | macOS SDK (`/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk`) | OK |
| clang-tidy | Homebrew LLVM 22.1.6 at `/opt/homebrew/opt/llvm/bin/clang-tidy`, auto-found by `ci.sh` | OK |
| Python ≥ 3.11 | 3.11.8 (pyenv), 3.12 also available | OK |
| uv | 0.5.2 (old, but `uv sync --frozen` / `uv run --frozen` work) | OK |
| git | 2.50.1 (worktrees supported) | OK |
| sqlite3 CLI, jq, curl, lsof | present | OK, useful for DB invariant queries and port checks |
| Machine | 12 cores, 32 GB RAM, ~145 GB free disk | OK, room for several worktrees |
| VS Code + Copilot Chat | `Visual Studio Code 2.app` installed; no separate `github.copilot*` extension in `~/.vscode/extensions` (recent VS Code ships Copilot Chat built in) | **Confirm by hand** that Copilot Chat is signed in and agent mode works in the workspace we open |

Nothing needs installing.

## 2. Baseline CI run (measured)

`LOAD_DURATION=60 ./scripts/ci.sh` on the main checkout, with the `build/` dir already warm:

| Stage | Result | Time | Evidence |
|-------|--------|------|----------|
| build | PASS | 5 s | `build.txt` |
| lint | **FAIL** (exit 1) | 24 s | `lint.txt`: e.g. `src/app.cpp:112` catch-by-value, raised to an error by `-warnings-as-errors` |
| test | **FAIL** (exit 8) | 2 s | `test.txt`: tests don't compile (`check_url` undeclared; the header declares `probe_url`), so ctest shows only `url_monitor_tests_NOT_BUILT` |
| load | PASS (exit 0) | 63 s | `service.log` (1,416 lines for 60 s), `service-console.txt`, `url_monitor.db`, `load.txt` |

Total wall time: **~95 s**. With the default 180 s load stage it would be ~3.5 min, and the log would be roughly 4,000+ lines (the README says "several thousand").

What this means for the infrastructure:
- `ci.sh` exits 1 even though the load stage passed. The load stage "passing" only means the scripts didn't crash. The client saw `'500': 2`, and the log has 25 ERROR and 15 WARNING lines, 22 `check_crashed` events and `std::invalid_argument` exception blocks. **The harness must parse the stage artifacts; the stage exit codes alone aren't enough.**
- The test stage's real cost is still unknown, because the suite doesn't compile yet. Once it compiles we expect a few seconds to compile the test files, plus ctest running one process per test case (`gtest_discover_tests`), still fast.
- `load.txt` includes a summary of client-side HTTP status counts, which is a cheap signal for the harness to parse.

## 3. Log and artifact shape (for parser sizing)

- `service.log` has one event per line: `<ISO ts> <LEVEL> <logger> <event> key=value ...`. Exception details follow the line that logged them, indented by two spaces (e.g. `  std::invalid_argument: ...`). Values may be quoted (`name='Search API'`, `query=''`).
- Event mix in 60 s: `request` 900, `check_completed` 197, `status_transition` 67, `monitor_updated` 44, `seed_monitor_created` 37, `monitor_created` 37, `validation`/`validation_error` 22/21, `check_crashed` 22, `cycle_finished` 20, plus the lifecycle events twice (the restart happens halfway).
- `service-console.txt` is a copy of the log written to stderr (same line count), so it's redundant evidence. `fleet-console.txt` was empty.
- `junit.xml` comes from ctest. While the suite doesn't compile it holds a single NOT_BUILT entry, so the harness must fall back to `test.txt` (compiler diagnostics) when that happens.
- `url_monitor.db` is SQLite and can be queried with the `sqlite3` CLI or Python's `sqlite3` module.
- Log size is small enough for a deterministic Python parser to read in full in milliseconds. It's only "too big" for the agent's context, so the harness gives the agent clustered summaries and samples.

## 4. Isolation: running candidates in parallel

Tested with a throwaway `git worktree` in the scratchpad (since removed):

| Concern | Finding |
|---------|---------|
| Fresh worktree build cost | **5.3 s** wall time (configure + build `url-monitor`, 12 parallel jobs) when FetchContent reuses the already-downloaded sources via `-DFETCHCONTENT_SOURCE_DIR_{JSON,HTTPLIB,GOOGLETEST}=<main>/build/_deps/*-src`. No network is needed. The README's "about a minute" is without sharing or parallelism. |
| Python env per worktree | `uv sync --frozen` took 0.3 s (served from the uv cache) |
| Ports | `ci.sh` hardcodes the load-stage ports (8000 service, 8900 fleet), but `generate_load.py` accepts `--service-port` and `--fleet-port`. A second instance on 18000/18900 ran cleanly. **Parallel load runs are feasible if the harness runs the load stage itself with distinct ports instead of going through `ci.sh`.** |
| Unit tests | `DbTest` fixtures use `mkdtemp` temp dirs and `MockHttpClient`, so they're safe to run in parallel across worktrees. |
| Exception: `FleetSmokeTest` | `tests/test_fleet_smoke.cpp` hardcodes `http://127.0.0.1:8900` and needs `fake_fleet.py` running. `ci.sh` doesn't start the fleet before ctest, so this test **depends on its environment**. That makes it a likely "environment issue" or "test defect" item, and a source of order-dependent flakiness if a load stage happens to be running on 8900. |
| Artifacts dir | `ci.sh` always writes to `<worktree>/url-monitor-service/ci-artifacts/` and deletes it first, so each worktree has its own copy. The harness must copy artifacts into its run directory after every run. |
| Git layout | The repo root is `SoftwareDevelopmentWithAI` (branch `main`, clean worktree list). Worktrees contain the whole repo. That's fine for us, since hygiene is out of scope. `.gitignore` already ignores `*.db` and `*.log`. |

## 5. What the harness needs to provide (infrastructure only)

1. **Runner.** It reproduces the four `ci.sh` stages per worktree with configurable `BUILD_DIR`, ports and load duration, or calls `ci.sh` directly when running sequentially. Every stage keeps going after an earlier failure, the same as `ci.sh`.
2. **Worktree manager.** It creates and removes `git worktree`s for each candidate and integration branch, and passes the shared FetchContent source dirs so fresh builds take seconds.
3. **Port allocator.** It gives each parallel load run its own service and fleet port pair. Unit tests can run in parallel freely. `FleetSmokeTest` either needs a fleet started on 8900 or gets classified as environment-dependent.
4. **Artifact store.** One local run directory per harness iteration, laid out roughly as `runs/<run-id>/{baseline,candidates/<bug>/<k>,integration}/ci-artifacts/...`, plus parsed JSON, reports and agent task/output files.
5. **Parsers.** Deterministic Python parsers for `build.txt` / `test.txt` (compiler diagnostics), `lint.txt` (clang-tidy `file:line:col: severity: msg [check]`), `junit.xml`, `load.txt` (client status counts), `service.log` (events and exception blocks), and the SQLite DB.
6. **Agent hand-off directory.** Task and output files that Copilot Chat reads and writes. The Copilot configuration (instructions, prompts, agents) goes in the `.github/` of whatever folder we open as the VS Code workspace. Recommendation: open `exercises/cpp/self-healing-ci/` as the workspace.

## 6. Time budget estimate per iteration

| Step | Estimate |
|------|----------|
| Baseline CI, full 180 s load | ~3.5 min |
| Per candidate: fresh worktree build + tests + lint | ~30–40 s (lint dominates at ~24 s; it could be limited to changed files) |
| Per candidate with a short load (60 s) | +~65 s; can run in parallel on separate ports |
| Integration branch, full CI | ~3.5 min |

For example, 6 bugs × 2 candidates, run 4 at a time, comes to about 10–12 min of machine time per iteration, plus the agent's work in Copilot.

## 7. Open items

- Check by hand that Copilot Chat (agent mode) is available and signed in for the workspace we open.
- Test-stage runtime and test count are unknown until the test-compile defect is fixed (that will be the first round's blocking bug).
- Decide whether lint runs on all files (24 s) or only changed files for candidate verification. Recommendation: changed files for candidates, all files for the integration branch.
