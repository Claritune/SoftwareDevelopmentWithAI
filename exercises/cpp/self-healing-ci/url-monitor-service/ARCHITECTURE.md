# URL Monitor API: Architecture

A long-running C++20 service that persists monitor configuration in SQLite, probes URLs on a background schedule, and exposes a versioned REST API for configuration and observability.

## High-level diagram

```mermaid
flowchart TB
    subgraph Clients
        HTTP["HTTP clients"]
    end

    subgraph Platform["Platform"]
        Main["src/main.cpp\nsettings · signals · HTTP server"]
        App["src/app.cpp\nlifecycle · access log · error handling"]
        Server["src/http/server.cpp\ncpp-httplib adapter"]
        Seed["src/seed.cpp\nstartup data"]
        Logging["src/logging.cpp"]
        Settings["src/settings.cpp"]
        DB["src/db/\nDatabase · schema"]
        Health["src/routes/health.cpp\n/health · /ready"]
    end

    subgraph API["HTTP API layer"]
        Router["src/http/router.cpp"]
        MonitorAPI["Monitor API\nsrc/routes/monitors.cpp\nCRUD /api/v1/monitors"]
        Observability["Observability\nsrc/routes/monitors.cpp (history)\nsrc/routes/status.cpp"]
    end

    subgraph Domain["Domain services"]
        Coordinator["Coordinator\nsrc/services/scheduler.cpp\nthread · std::async per check"]
        CheckEngine["Check Engine\nsrc/services/checker.cpp\nprobe · state machine"]
        Client["src/http/http_client.cpp\nHttpClient · CurlHttpClient"]
    end

    subgraph Persistence["Persistence"]
        Repos["src/repositories/\nmonitors · checks · transitions"]
        Models["src/models/\nvalidation · rows · JSON"]
        SQLite[("SQLite")]
    end

    subgraph External
        Targets["Monitored URLs\n(HTTP GET)"]
    end

    HTTP --> Server --> App --> Router
    Router --> Health
    Router --> MonitorAPI
    Router --> Observability

    Main --> Settings
    Main --> Logging
    Main --> App
    App --> Seed
    App --> DB
    App --> Coordinator
    Seed --> Repos

    MonitorAPI --> Models
    MonitorAPI --> Repos
    Observability --> Repos
    Coordinator --> Repos
    CheckEngine --> Repos
    Repos --> DB --> SQLite

    Coordinator -->|"due monitors each tick"| CheckEngine
    CheckEngine --> Client -->|"libcurl"| Targets
```

## Runtime flows

### API request (configuration / queries)

```mermaid
sequenceDiagram
    participant Client
    participant Server as HttpServer (httplib thread pool)
    participant App as App::handle
    participant Route as route handler
    participant Repo as Repository
    participant DB as SQLite

    Client->>Server: HTTP request
    Server->>App: HttpRequest
    App->>Route: Router::dispatch
    Route->>Repo: repo call
    Repo->>DB: parameterized SQL
    DB-->>Repo: rows
    Repo-->>Route: MonitorRow / CheckRow ...
    Route-->>App: HttpResponse (JSON)
    App-->>Server: + x-request-id, access log line
    Server-->>Client: response
```

Handlers throw domain exceptions (`NotFoundError`, `ConflictError`, `ValidationError`); `App::dispatch` maps them to structured JSON (`{"error", "message"}`). Anything else is caught in `App::handle`, logged as `request_failed` and answered with 500.

`App` does not depend on cpp-httplib: `src/http/server.cpp` adapts it to a socket, and the tests call `App::handle()` directly.

### Background monitoring (no API trigger)

```mermaid
sequenceDiagram
    participant App as App::start / stop
    participant Scheduler as Coordinator thread
    participant Checker as Check Engine
    participant Repo as Repository
    participant URL as Target URL
    participant DB as SQLite

    App->>Repo: load seed file (if SEED_FILE set)
    App->>Scheduler: Scheduler::start()
    loop every coordinator_tick_seconds
        Scheduler->>Repo: get_monitors_due_for_check()
        Repo->>DB: SELECT enabled monitors
        par one std::async task per due monitor
            Scheduler->>Checker: process_monitor_check(monitor)
            Checker->>URL: GET (timeout from monitor config)
            URL-->>Checker: response / error
            Checker->>Repo: insert check, update status, maybe insert transition
            Repo->>DB: INSERT / UPDATE
        end
    end
    App->>Scheduler: Scheduler::stop() on shutdown (waits for the running cycle)
```

The API threads and the scheduler share one `Database` (one SQLite connection) opened at startup. Each `Database` call holds the connection's mutex; calls from different threads interleave between calls. Writes open a transaction implicitly and repositories call `commit()` (the DB-API convention). Monitor creation does not trigger an immediate check: the coordinator picks up new monitors on the next eligible cycle.

## Vertical modules

The codebase is organized into five modules:

| Module | Responsibility | Key paths |
|--------|----------------|-----------|
| **Platform** | Bootstrap, settings, logging, startup data, DB, errors, HTTP plumbing, health | `src/main.cpp`, `src/app.*`, `src/settings.*`, `src/logging.*`, `src/seed.*`, `src/errors.hpp`, `src/db/`, `src/http/`, `src/routes/health.cpp` |
| **Monitor API** | Monitor CRUD, validation, pagination | `src/routes/monitors.cpp` (CRUD), `src/repositories/monitors.*`, `src/models/monitors.*`, `src/models/common.*` |
| **Check Engine** | HTTP probe, UP/DOWN state machine | `src/services/checker.*`, `src/http/http_client.*`, `src/repositories/checks.*`, `src/repositories/transitions.*` |
| **Coordinator** | Background tick loop, due-monitor selection | `src/services/scheduler.*`, scheduler wiring in `App::start` |
| **Observability** | History, transitions, status summary | `src/routes/status.cpp`, history routes in `src/routes/monitors.cpp`, `src/models/checks.*` |

## Data model

```mermaid
erDiagram
    monitors ||--o{ checks : "has"
    monitors ||--o{ transitions : "has"
    checks ||--o| transitions : "triggers"

    monitors {
        int id PK
        string url UK
        string display_name
        string tags
        int enabled
        int check_interval_seconds
        int timeout_seconds
        int failure_threshold
        string status
        int consecutive_failures
        string last_checked_at
        string created_at
        string updated_at
    }

    checks {
        int id PK
        int monitor_id FK
        string checked_at
        int http_status
        int response_time_ms
        int success
        string error_message
    }

    transitions {
        int id PK
        int monitor_id FK
        string transitioned_at
        string from_status
        string to_status
        int check_id FK
    }
```

- **`monitors`**: configuration plus current runtime state (`status`, `consecutive_failures`, `last_checked_at`).
- **`checks`**: append-only log of every HTTP probe result.
- **`transitions`**: append-only log of status changes (`UNKNOWN` / `UP` / `DOWN`).

The schema lives in `src/db/schema.cpp`. Timestamps are ISO 8601 UTC strings with microseconds.

## State machine (Check Engine)

| Event | Current status | Result |
|-------|----------------|--------|
| Probe success | `UNKNOWN` or `DOWN` | → `UP`, record transition |
| Probe success | `UP` | stay `UP`, reset failure counter |
| Probe failure | any | increment `consecutive_failures` |
| Failures ≥ threshold | `UP` or `UNKNOWN` | → `DOWN`, record transition |

Default threshold: 3 consecutive failures. One success flips `DOWN` back to `UP`.
The full rules are in [`docs/spec.md`](docs/spec.md#3-status-state-machine).

## Technology stack

| Layer | Choice |
|-------|--------|
| Language / build | C++20, CMake, dependencies pinned with FetchContent |
| HTTP server | cpp-httplib (thread pool), behind `HttpServer` |
| HTTP client | libcurl, behind the `HttpClient` interface |
| Database | SQLite (C API) via `Database`, raw SQL repositories |
| JSON | nlohmann/json |
| Config | `Settings::from_env()` (environment / `.env`) |
| Concurrency | one scheduler thread, `std::async` per check, joined each cycle |
| Logging | `Logger`, one `event key=value` line per event, stderr + file |
| Tests | GoogleTest + ctest; `App::handle()` called in-process, `MockHttpClient` for the network |
| Lint | clang-tidy (`.clang-tidy`) |

## API surface (summary)

| Method | Path | Module |
|--------|------|--------|
| GET | `/health`, `/ready` | Platform |
| POST, GET, PATCH, DELETE | `/api/v1/monitors` … | Monitor API |
| GET | `/api/v1/monitors/{id}/checks` | Observability |
| GET | `/api/v1/monitors/{id}/transitions` | Observability |
| GET | `/api/v1/status/summary` | Observability |

## Logging

`src/logging.cpp` writes every record to stderr and, when `LOG_FILE` is set, appends it to that file. `Logger::exception()` adds the exception's type, message and nested causes on indented lines after the record. Event names and levels are listed in [`docs/spec.md` §7](docs/spec.md#7-logging).

## Production simulation

```mermaid
flowchart LR
    Load["scripts/generate_load.py\nclient traffic"] -->|REST| Service["URL Monitor\nbuild/url-monitor"]
    Service -->|"HTTP GET checks"| Fleet["scripts/fake_fleet.py\n~50 simulated services\n127.0.0.1:8900"]
    Seed[("data/monitors.seed.json")] -->|SEED_FILE| Service
    Service --> Log[("ci-artifacts/service.log")]
```

The simulation scripts are Python (run with `uv`); they only talk to the service over HTTP.
