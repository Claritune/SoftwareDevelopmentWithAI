# URL Monitor Service

A C++20 service that watches HTTP endpoints in the background, keeps monitor
configuration and check history in SQLite, and exposes a REST API to manage
monitors and query their status.

- Functional spec: [`docs/spec.md`](docs/spec.md). If code and tests disagree, the spec decides.
- Architecture: [`ARCHITECTURE.md`](ARCHITECTURE.md)

## Prerequisites

| Tool | Version | Used for |
|------|---------|----------|
| C++ compiler | Clang 17+ / Apple Clang 15+ / GCC 13+ (C++20 with `std::format`) | service and tests |
| CMake | 3.21+ | build, ctest |
| SQLite 3, libcurl | development headers | ship with macOS; on Debian/Ubuntu `apt install libsqlite3-dev libcurl4-openssl-dev` |
| clang-tidy | any recent LLVM | lint stage (`brew install llvm` on macOS; it is found automatically) |
| Python 3.11+ and [uv](https://docs.astral.sh/uv/) | | simulated fleet and load generator in `scripts/` |

nlohmann/json, cpp-httplib and GoogleTest are downloaded by CMake on the first
configure (pinned by hash in `CMakeLists.txt`), so the first build needs network
access.

## Quick start

```bash
cmake -S . -B build
cmake --build build                    # builds build/url-monitor
./build/url-monitor                    # http://127.0.0.1:8000
```

Start it with the production monitor list:

```bash
SEED_FILE=data/monitors.seed.json ./build/url-monitor
```

Most production URLs point at the simulated fleet; start it in another terminal
first (see [Production simulation](#production-simulation)):

```bash
uv run python scripts/fake_fleet.py
```

Stop the service with Ctrl-C (SIGINT) or SIGTERM; it shuts down gracefully.

## Configuration

Environment variables (or a `.env` file in the working directory), read by
`src/settings.cpp`:

| Variable | Default | Meaning |
|----------|---------|---------|
| `DATABASE_PATH` | `url_monitor.db` | SQLite file. |
| `HOST`, `PORT` | `127.0.0.1`, `8000` | Listen address. |
| `COORDINATOR_TICK_SECONDS` | `5` | How often the scheduler looks for due monitors. |
| `DEFAULT_CHECK_INTERVAL_SECONDS` | `60` | Used when a monitor does not set its own. |
| `DEFAULT_TIMEOUT_SECONDS` | `10` | Used when a monitor does not set its own. |
| `DEFAULT_FAILURE_THRESHOLD` | `3` | Used when a monitor does not set its own. |
| `LOG_LEVEL` | `INFO` | Minimum log level (`DEBUG`, `INFO`, `WARNING`, `ERROR`). |
| `LOG_FILE` | `logs/url-monitor.log` | Log file; empty to log to stderr only. |
| `SEED_FILE` | unset | JSON file with monitors to load at startup. |

## API

| Method | Path | |
|--------|------|-|
| `GET` | `/health`, `/ready` | Liveness / readiness |
| `POST` | `/api/v1/monitors` | Create a monitor |
| `GET` | `/api/v1/monitors?limit=&offset=` | List monitors |
| `GET`, `PATCH`, `DELETE` | `/api/v1/monitors/{id}` | Read, update, delete one monitor |
| `GET` | `/api/v1/monitors/{id}/checks` | Check history, newest first |
| `GET` | `/api/v1/monitors/{id}/transitions` | UP/DOWN transitions, newest first |
| `GET` | `/api/v1/status/summary` | Counts by status plus one line per monitor |

```bash
curl -s -X POST localhost:8000/api/v1/monitors \
  -H 'content-type: application/json' \
  -d '{"url": "https://example.com", "check_interval_seconds": 30, "tags": ["demo"]}'
curl -s localhost:8000/api/v1/status/summary
```

## Startup data

`data/monitors.seed.json` is the production monitor list: about 60 monitors
across payments, checkout, identity, search, notifications, edge, billing and
partner integrations. Most point at the simulated fleet on `127.0.0.1:8900`; two
point at external partner hosts. Loading is idempotent: monitors that already
exist (by URL) are left alone, so restarts do not duplicate them. See
[`docs/spec.md` §5](docs/spec.md#5-startup-data-seed-file).

## Logs

The service logs to stderr and to `LOG_FILE`, one event per line:

```
2026-12-14T09:30:01.123Z INFO  app.services.checker check_completed monitor_id=4 check_id=17 url=http://127.0.0.1:8900/checkout-web/ result=ok http_status=200 latency_ms=12 consecutive_failures=0/2 error=None
2026-12-14T09:30:07.502Z ERROR app.services.checker status_transition monitor_id=9 name='Search API' url=http://127.0.0.1:8900/search-api/health from=UP to=DOWN check_id=88
2026-12-14T09:30:07.611Z INFO  app.access request method=GET path=/api/v1/status/summary query='' status=200 duration_ms=3 request_id=lg-000412
```

The list of events and their levels is in
[`docs/spec.md` §7](docs/spec.md#7-logging). Exception details (type, message,
nested causes) follow the line that logged them, indented by two spaces.

## Tests

The GoogleTest suite is not part of the default build:

```bash
cmake --build build --target url_monitor_tests
ctest --test-dir build --output-on-failure      # one ctest entry per test case
./build/url_monitor_tests --gtest_filter='StateMachine*'   # or run the binary directly
```

Tests use a temporary database and log file and replace the network with
`MockHttpClient` (`tests/support.hpp`); they never touch `logs/` or the real
network. `tests/test_fleet_smoke.cpp` talks to the simulated fleet.

Lint (the rules are in `.clang-tidy`):

```bash
clang-tidy -p build src/*.cpp src/*/*.cpp
```

## Production simulation

`scripts/fake_fleet.py` plays the role of the production backends on port 8900.
Each service has a behaviour: healthy, degraded (random 5xx), flapping, slow,
hard down, scheduled outage, redirecting, or a health check on the wrong path.

`scripts/generate_load.py` runs the service like production:

1. starts the fleet;
2. starts `build/url-monitor` with the seed file, a fresh database and `COORDINATOR_TICK_SECONDS=1`;
3. sends client traffic (dashboards, operators, automation, malformed requests);
4. restarts the service halfway through, as a deploy would;
5. shuts everything down gracefully.

```bash
uv run python scripts/generate_load.py                    # 180 s, ~15 req/s
uv run python scripts/generate_load.py --duration 600 --rps 30
```

Outputs go to `ci-artifacts/`: `service.log` (the application log),
`service-console.txt`, `fleet-console.txt` and `url_monitor.db`.

## CI

`scripts/ci.sh` is the full pipeline. It runs every stage even when an earlier
one fails, and writes all evidence to `ci-artifacts/`:

| Stage | Command | Output |
|-------|---------|--------|
| build | `cmake -S . -B build && cmake --build build --target url-monitor` | `build.txt` |
| lint | `clang-tidy -p build` over `src/**/*.cpp` | `lint.txt` |
| test | `cmake --build build --target url_monitor_tests && ctest --output-junit ...` | `test.txt`, `junit.xml` |
| load | `scripts/generate_load.py` | `load.txt`, `service.log`, ... |

```bash
./scripts/ci.sh                         # exit code 0 = all stages green
LOAD_DURATION=60 ./scripts/ci.sh        # shorter simulation
SKIP_LOAD=1 ./scripts/ci.sh             # build, lint and test only
```

The `build/` directory is kept between runs, so later runs only recompile what
changed. If the test binary does not compile, ctest reports a single failing
entry, `url_monitor_tests_NOT_BUILT`, and the compiler errors are in `test.txt`.

## Project layout

```
src/
  main.cpp              entry point: settings, signals, HTTP server
  app.{hpp,cpp}         App: lifecycle, routing, access log, error handling
  settings.*            configuration from environment / .env
  logging.*             log format, outputs, exception details, LogCapture (tests)
  seed.*                startup data loader
  errors.hpp            AppError, NotFoundError, ConflictError, ValidationError
  db/                   SQLite wrapper, schema
  http/                 router, request/response types, server adapter, HTTP client
  models/               request validation, monitors, checks, JSON output
  repositories/         SQL for monitors, checks, transitions
  routes/               health, monitors (+ history), status
  services/checker.*    HTTP probe and UP/DOWN state machine
  services/scheduler.*  background loop
  util/                 time, URL validation, text helpers
tests/                  GoogleTest suite (support.* holds the fixtures)
data/monitors.seed.json production monitor list
docs/spec.md            functional specification
scripts/                ci.sh, fake_fleet.py, generate_load.py
CMakeLists.txt          build, pinned dependencies, test registration
pyproject.toml, uv.lock Python tooling for scripts/
```
