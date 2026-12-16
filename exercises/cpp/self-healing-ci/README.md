# Exercise: Self-Healing CI Harness

Module: Failure triage and logs
Language: the system under test is C++20 (CMake, GoogleTest); the harness you build is Python 3.11+
Agent: GitHub Copilot in VS Code, standing in for an LLM API

## The problem

CI went red. There are hundreds of failing tests, a log far too large to read, and some errors that show up only in the logs while the tests pass. Some failures are real bugs, some are flaky tests, some are wrong tests, and some come from the environment.

Build a harness that turns this into a short list of bugs. For each bug it should propose ready-to-merge fixes, so a developer can choose what ships in minutes.

## What you get

- `url-monitor-service/`: the system under test, a C++ service with a GoogleTest suite. It contains seeded defects, and you don't know which ones or how many. Its `README.md` explains how to run it.
- `url-monitor-service/scripts/ci.sh`: the CI pipeline. Run it to get the red build your harness starts from.
- `url-monitor-service/scripts/generate_load.py`: runs the service like production and produces a large application log.
- `url-monitor-service/docs/spec.md`: the functional spec, the source of truth when code and tests disagree.

## The system under test

The URL monitor service is a C++ HTTP service (cpp-httplib, libcurl, SQLite) that watches HTTP endpoints for uptime.

- **What it does.** It checks every configured URL on its own schedule in the background. A URL becomes DOWN after N consecutive failed checks and UP again after a successful one. The service stores the monitors, every check result and every status change in SQLite, and exposes a REST API to manage monitors and query status and history.
- **Production setup.** At startup the service loads its monitor list from `data/monitors.seed.json`: about 60 monitors for a fictional shop's payments, checkout, identity, search, notification, billing and partner services. Those backends are simulated by `scripts/fake_fleet.py`, a small Python program. Like real production, some backends are healthy, some are slow or flaky, and some are really down.
- **A CI run.** `scripts/ci.sh` runs four stages and keeps going when a stage fails, so one run collects all the evidence in `url-monitor-service/ci-artifacts/`:

  | Stage | What it does | Evidence |
  |-------|--------------|----------|
  | build | CMake configure (downloads pinned dependencies on the first run) and build of the service binary | `build.txt` |
  | lint | `clang-tidy` over `src/` | `lint.txt` |
  | test | build the GoogleTest suite, run it with `ctest` | `test.txt`, `junit.xml` |
  | load | `generate_load.py`: starts the fleet and the service, sends API traffic for 3 minutes, restarts the service halfway like a deploy | `service.log`, `url_monitor.db`, console output |

  Use `LOAD_DURATION=60` for a quicker run, or `SKIP_LOAD=1` to skip the load stage. The `build/` directory is kept between runs, so only changed files are recompiled; a fresh clone or worktree compiles everything once (about a minute).
- **The log.** `service.log` is a plain-text application log of several thousand lines per run, with one event per line, followed by indented exception details when there are some. It records service startup and shutdown, seed loading, every check, every UP/DOWN change and every API request:

  ```
  2026-12-14T09:30:01.123Z INFO  app.services.checker check_completed monitor_id=4 check_id=17 url=http://127.0.0.1:8900/checkout-web/ result=ok http_status=200 latency_ms=12 consecutive_failures=0/2 error=None
  2026-12-14T09:30:07.502Z ERROR app.services.checker status_transition monitor_id=9 name='Search API' url=http://127.0.0.1:8900/search-api/health from=UP to=DOWN check_id=88
  2026-12-14T09:30:07.611Z INFO  app.access request method=GET path=/api/v1/status/summary query='' status=200 duration_ms=3 request_id=lg-000412
  ```

  Section 7 of the spec lists every event and its level. Not every warning or error is a bug in the service: a monitored backend that is down is the service doing its job.

- **Prerequisites.** A C++20 compiler with `std::format` (Clang 17+, Apple Clang 15+ or GCC 13+), CMake 3.21+, SQLite and libcurl headers, clang-tidy, and Python 3.11+ with uv for the scripts and your harness. See `url-monitor-service/README.md`.

## Requirements

1. Detect problems from test failures and from logs, including logs of runs where all tests pass.
2. Reduce raw failures to distinct bugs. Hundreds of failures may share one cause.
3. Tell real regressions apart from flaky tests, test defects and environment issues.
4. For each bug, produce a report with evidence, root-cause hypotheses and a minimal reproduction.
5. For each bug, create one or more git branches, each with a different candidate fix.
6. Verify every candidate in a deterministic way. The agent does not decide whether its own fix works.
7. Propose a recommended combination of candidates across all bugs.
8. Let a human review the proposals and select one candidate (or none) per bug, quickly.
9. Merge all selected candidates into a new branch and test that branch again.
10. If the new branch still fails, the process can run again from that branch.

## Constraints

- There is no LLM API. Agent steps run in Copilot Chat in VS Code. Design the harness so the Copilot steps could later be replaced by API calls without rewriting it.
- Fix the URL monitor service only through the harness, never by hand.
- The harness must not merge to main or decide on its own what ships.

## Method: QRSPI

Work through each phase and keep its output in `docs/qrspi/`. Have the instructor review your Specify and Plan outputs before you implement.

1. Question: what do you need to know before you can design this? List the open questions and the assumptions you are making.
2. Research: explore the URL monitor service, its tests, its logs and its spec with the agent. What kinds of failure exist? What do the logs look like?
3. Specify: write your own specification of the harness. What does it do, what are its inputs and outputs, what does a human see?
4. Plan: break the work into steps. Decide which parts are deterministic code and which are agent judgment, and how they hand work to each other.
5. Implement: build it, then run it end to end on the URL monitor service.
6. Verify (optional): how do you know your harness found everything?

## Things to think about

- Which work should a script do, and which should the model do?
- The log is too big for the context window. How will the agent use it anyway?
- How will you notice when the agent skips items or claims success it didn't earn?
- What does a developer need to see to choose between two fixes in under two minutes?
- What happens when two good fixes conflict, or one fix reveals a new bug?

## Deliverables

- Your QRSPI documents.
- The harness code and its Copilot configuration (instructions, prompts, agents).
- A live run on the URL monitor service that ends with a tested integration branch, or a clear report explaining what is still failing.

## Out of scope

- Real CI integration. The harness runs locally.
- Merging to main or production rollout.