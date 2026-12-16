# URL Monitor Service: functional specification

This document is the source of truth for how the service must behave. When the
code and the tests disagree, this document decides which one is wrong.

## 1. Monitors

A monitor is a URL to watch plus its settings.

| Field | Type | Default | Notes |
|-------|------|---------|-------|
| `url` | absolute `http`/`https` URL | required | Unique across all monitors. |
| `display_name` | string or null | null | Free text. |
| `tags` | list of strings | `[]` | Returned as a JSON array, in the order given. |
| `enabled` | bool | `true` | Disabled monitors are never checked; their history is kept. |
| `check_interval_seconds` | int | `DEFAULT_CHECK_INTERVAL_SECONDS` (60) | Minimum time between two checks of this monitor. |
| `timeout_seconds` | int | `DEFAULT_TIMEOUT_SECONDS` (10) | Per-request timeout. |
| `failure_threshold` | int | `DEFAULT_FAILURE_THRESHOLD` (3) | Consecutive failures that mark the monitor DOWN. |

Runtime state kept per monitor: `status` (`UNKNOWN`, `UP`, `DOWN`),
`consecutive_failures`, `last_checked_at`.

A new monitor starts in `UNKNOWN` with `consecutive_failures = 0`.

## 2. Checks

A check is one HTTP `GET` of the monitor URL with the monitor's timeout.
Redirects are **not** followed.

- The check **succeeds** when a response arrives with status code **below 400**
  (1xx, 2xx and 3xx all count as success).
- The check **fails** when the status code is 400 or higher, when the request
  times out, or when no response arrives (DNS failure, connection refused, TLS
  error, ...).

Every check is recorded, whatever its outcome:

| Field | Notes |
|-------|-------|
| `checked_at` | UTC timestamp, ISO 8601. |
| `http_status` | Integer status code, or `null` when no response arrived. |
| `response_time_ms` | Integer milliseconds from request start to response or failure. Always present. |
| `success` | bool |
| `error_message` | `null` on success; `"HTTP <code>"` for status failures; `"Request timed out"` for timeouts; the transport error text otherwise. |

## 3. Status state machine

| Current status | Check result | New status | Transition recorded |
|----------------|--------------|------------|---------------------|
| `UNKNOWN` | success | `UP` | yes |
| `UP` | success | `UP` | no |
| `DOWN` | success | `UP` (**on the first success**) | yes |
| any | failure | unchanged, unless... | |
| `UNKNOWN` or `UP` | failure that brings `consecutive_failures` to **exactly** `failure_threshold` | `DOWN` | yes |
| `DOWN` | failure | `DOWN` | no |

- A success resets `consecutive_failures` to 0.
- A failure increments `consecutive_failures` by 1.
- With `failure_threshold = N`, the N-th consecutive failure marks the monitor
  DOWN. N-1 consecutive failures never do.
- A transition record holds `transitioned_at`, `from_status`, `to_status` and the
  id of the check that caused it.

## 4. Scheduling

- The scheduler starts with the service and stops cleanly on shutdown.
- Every `COORDINATOR_TICK_SECONDS` it checks all **enabled** monitors whose
  `last_checked_at` is empty or at least `check_interval_seconds` old.
- Checks of different monitors run concurrently. A problem while checking one
  monitor must not stop the checks of other monitors or later cycles.
- API requests and the scheduler share one SQLite database; neither blocks the
  other for long.

## 5. Startup data (seed file)

When `SEED_FILE` points at a JSON file, the service loads it at startup, before
the scheduler starts.

- The file is a JSON array; each element has the same fields as
  `POST /api/v1/monitors`.
- An entry whose `url` already exists in the database is skipped and left
  unchanged (restarts are idempotent; changes made through the API survive).
- An **invalid entry is skipped with a warning and loading continues** with the
  next entry. One bad entry must never prevent the other monitors from loading.
- A missing seed file logs a warning; the service still starts.
- At the end, the service logs how many entries were created, already existed
  and were invalid. `created + existing + invalid` equals the number of entries.

## 6. REST API

All endpoints return JSON. No authentication.

| Method | Path | Success | Errors |
|--------|------|---------|--------|
| `GET` | `/health` | 200 `{"status": "ok"}` | |
| `GET` | `/ready` | 200 `{"status": "ready"}` (database reachable) | |
| `POST` | `/api/v1/monitors` | 201 monitor | 409 duplicate URL, 422 invalid body |
| `GET` | `/api/v1/monitors?limit&offset` | 200 page of monitors, ordered by id | 422 bad paging |
| `GET` | `/api/v1/monitors/{id}` | 200 monitor | 404 |
| `PATCH` | `/api/v1/monitors/{id}` | 200 monitor; only the fields present in the body change | 404, 409, 422 |
| `DELETE` | `/api/v1/monitors/{id}` | 204; checks and transitions are deleted too | 404 |
| `GET` | `/api/v1/monitors/{id}/checks?limit&offset` | 200 page of checks, newest first | 404 |
| `GET` | `/api/v1/monitors/{id}/transitions?limit&offset` | 200 page of transitions, newest first | 404 |
| `GET` | `/api/v1/status/summary` | 200 counts by status plus one line per monitor | |

- `PATCH` with `{"enabled": false}` disables the monitor: no further checks run
  until it is enabled again.
- Pagination: `limit` 1–200 (default 50), `offset` ≥ 0 (default 0). A page is
  the items at positions `offset` to `offset + limit - 1` of the ordered list.
  `total` is the number of items without paging.
- Error body: `{"error": "<CODE>", "message": "<text>"}` with codes
  `NOT_FOUND`, `CONFLICT`, `VALIDATION_ERROR`.
- Unexpected server errors return 500 and must be logged with the original
  exception: its type and its message (see §7).

## 7. Logging

The service writes one log line per event to stderr and to `LOG_FILE`
(default `logs/url-monitor.log`). Format:

```
<UTC timestamp>Z <LEVEL> <logger> <event> key=value key=value ...
```

Events logged "with exception details" are followed by indented lines that
describe the exception: its type and message, then each nested cause:

```
2026-12-14T09:30:07.502Z ERROR app.services.scheduler cycle_crashed
  Exception: std::runtime_error: <what() of the exception>
  Caused by: std::system_error: <what() of the nested exception>
```

Required events:

| Event | Logger | Level |
|-------|--------|-------|
| `service_starting`, `service_started`, `service_stopping`, `service_stopped` | `app.main` | INFO |
| `server_listening`, `shutdown_requested` | `app.main` | INFO |
| `service_start_failed` (with exception details), `server_bind_failed` | `app.main` | ERROR |
| `seed_load_started`, `seed_monitor_created`, `seed_load_finished` | `app.seed` | INFO |
| `seed_entry_invalid`, `seed_file_missing` | `app.seed` | WARNING |
| `scheduler_started`, `scheduler_stopped`, `cycle_finished` | `app.services.scheduler` | INFO |
| `check_completed` (success) | `app.services.checker` | INFO |
| `check_completed` (failure) | `app.services.checker` | WARNING |
| `status_transition` to `UP` | `app.services.checker` | INFO |
| `status_transition` to `DOWN` | `app.services.checker` | ERROR |
| `check_crashed`, `cycle_crashed` (with exception details) | `app.services.scheduler` | ERROR |
| `monitor_created`, `monitor_updated`, `monitor_deleted`, `monitor_create_conflict` | `app.routes.monitors` | INFO |
| `request` (one per HTTP request, 5xx at WARNING) | `app.access` | INFO |
| `request_failed` (unhandled exception, with exception details) | `app.access` | ERROR |
| `validation_error` | `app.main` | INFO |

Every request line carries `request_id`: the caller's `x-request-id` header, or a
generated id. The same id is returned in the `x-request-id` response header.

`check_crashed`, `cycle_crashed` and `request_failed` mean a defect in the
service, not a problem with a monitored URL. In normal operation they do not
appear.
