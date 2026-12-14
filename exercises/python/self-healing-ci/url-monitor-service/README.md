# URL Monitor Service

A FastAPI service that watches HTTP endpoints in the background, keeps monitor
configuration and check history in SQLite, and exposes a REST API to manage
monitors and query their status.

- Functional spec: [`docs/spec.md`](docs/spec.md). If code and tests disagree, the spec decides.
- Architecture: [`ARCHITECTURE.md`](ARCHITECTURE.md)

## Quick start

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync --extra dev
uv run python -m app                          # http://127.0.0.1:8000, docs at /docs
```

Start it with the production monitor list:

```bash
SEED_FILE=data/monitors.seed.json uv run python -m app
```

Most production URLs point at the simulated fleet; start it in another terminal
first (see [Production simulation](#production-simulation)):

```bash
uv run python scripts/fake_fleet.py
```

## Configuration

Environment variables (or a `.env` file), read by `app/settings.py`:

| Variable | Default | Meaning |
|----------|---------|---------|
| `DATABASE_PATH` | `url_monitor.db` | SQLite file. |
| `HOST`, `PORT` | `127.0.0.1`, `8000` | Listen address for `python -m app`. |
| `COORDINATOR_TICK_SECONDS` | `5` | How often the scheduler looks for due monitors. |
| `DEFAULT_CHECK_INTERVAL_SECONDS` | `60` | Used when a monitor does not set its own. |
| `DEFAULT_TIMEOUT_SECONDS` | `10` | Used when a monitor does not set its own. |
| `DEFAULT_FAILURE_THRESHOLD` | `3` | Used when a monitor does not set its own. |
| `LOG_LEVEL` | `INFO` | Root log level. |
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
[`docs/spec.md` §7](docs/spec.md#7-logging). Tracebacks follow the line that
logged them.

## Tests

```bash
uv run pytest            # unit, API and scheduler tests
uv run ruff check app tests scripts
```

Tests use a temporary database and log file; they never touch `logs/` or the
real network. `tests/test_fleet_smoke.py` talks to the simulated fleet.

## Production simulation

`scripts/fake_fleet.py` plays the role of the production backends on port 8900.
Each service has a behaviour: healthy, degraded (random 5xx), flapping, slow,
hard down, scheduled outage, redirecting, or a health check on the wrong path.

`scripts/generate_load.py` runs the service like production:

1. starts the fleet;
2. starts the service with the seed file, a fresh database and `COORDINATOR_TICK_SECONDS=1`;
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
| build | `uv sync --extra dev --frozen` | `build.txt` |
| lint | `ruff check app tests scripts` | `lint.txt` |
| test | `pytest -rA --junitxml=...` | `pytest.txt`, `junit.xml` |
| load | `scripts/generate_load.py` | `load.txt`, `service.log`, ... |

```bash
./scripts/ci.sh                         # exit code 0 = all stages green
LOAD_DURATION=60 ./scripts/ci.sh        # shorter simulation
SKIP_LOAD=1 ./scripts/ci.sh             # build, lint and test only
```

## Project layout

```
app/
  main.py               app factory, lifespan, access log, error handlers
  __main__.py           `python -m app` entry point (uvicorn)
  settings.py           pydantic-settings configuration
  logging_config.py     log format and handlers
  seed.py               startup data loader
  db/                   connection and schema.sql
  repositories/         SQL for monitors, checks, transitions
  routers/              health, monitors (+ history), status
  schemas/              pydantic models
  services/checker.py   HTTP probe and UP/DOWN state machine
  services/scheduler.py background loop
data/monitors.seed.json production monitor list
docs/spec.md            functional specification
scripts/                fake_fleet.py, generate_load.py, ci.sh
tests/                  pytest suite
```
