# Self-Healing CI: seeded defects (instructor only)

Do not share with students. The exercise is at
`exercises/python/self-healing-ci/`, and the product under test is
`exercises/python/self-healing-ci/url-monitor-service/`.

The service is the URL monitor from `demos/python/url-monitor-service-reference`,
extended with structured logging, a startup seed file, a simulated production
fleet, a load generator and a CI script. Twelve defects were then injected.

`fix-all-seeded-defects.patch` reverts all of them. Apply it from the service folder:

```bash
cd exercises/python/self-healing-ci/url-monitor-service
git apply -p1 ../../../../solutions/self-healing-ci/fix-all-seeded-defects.patch
```

Once it is applied, `ruff` is clean and `pytest` reports 84 passed, 1 skipped (the fleet smoke test
skips when the fleet is not running).

## Defect list

| ID | Kind | Where | Surfaces in | Fix |
|----|------|-------|-------------|-----|
| B1 | Build (lint) + runtime | `app/main.py` access-log middleware, `except` branch uses `req_id` (variable is `request_id`) | `ruff` F821. At runtime every unhandled exception turns into `NameError`: the 500 is logged by `uvicorn.error` as a chained traceback and gets **no** `app.access` line | Use `request_id` |
| B2 | Build (test collection) | `app/services/checker.py`: `check_url` renamed to `probe_url`; `tests/test_probe.py` and `tests/test_fleet_smoke.py` still import `check_url` | `pytest`: "Interrupted: 2 errors during collection", **0 tests run** | Rename back (patch) or update the test imports. Both are valid |
| R1 | Runtime regression | `checker.py`: `success = 200 <= status < 300` | 6 failures `test_status_below_400_is_success[301..308]`. Logs: redirecting services (Partner gateway 307, Public status page 302, Docs portal 301, Marketing site 308) fail with `error='HTTP 30x'` and go DOWN | `status < 400` (spec §2) |
| R2 | Runtime regression | `checker.py`: `consecutive > threshold` | ~9 failures: `test_down_after_exactly_threshold_failures[1..5]`, `test_failure_threshold_unknown_to_down`, `test_run_cycle_failure_then_recovery`, `test_create_monitor_check_via_scheduler`, `test_check_and_transition_are_logged`. Logs: `to=DOWN` appears at `consecutive_failures=4/3` | `>=` (spec §3) |
| R3 | Runtime regression | `repositories/monitors.py`: `LIMIT ?, ?` (SQLite reads it as `LIMIT offset, count`) | 12 failures: 10 × `test_list_monitors_page[...]` (the `(3,3)` case passes by coincidence), `test_list_monitors_paginated`, `test_seed_creates_monitors`. Logs: list requests return 200 with empty or wrong pages; no error | `LIMIT ? OFFSET ?` |
| R4 | Runtime regression | `repositories/monitors.py` `update_monitor`: `if data.enabled:` | `test_update_monitor`, `test_disable_stops_checks`. Logs: `monitor_updated monitor_id=N fields=enabled`, then `check_completed monitor_id=N` keeps appearing | `if data.enabled is not None:` |
| L1 | Runtime, **logs only** | `checker.py` timeout branch: `elapsed_ms` left as float, so `CheckResult` raises `ValidationError` (`int_from_float`) | Tests pass (no timeout test). Logs: `ERROR app.services.scheduler check_crashed` with traceback for each timeout (~60 per 180 s run): user-profile, fraud-check, image-resizer, geo-ip, recommendations. The check is never stored, so these monitors **never go DOWN** | `int(...)` |
| L2 | Runtime, **logs only** | `app/seed.py`: `break` instead of `continue` after an invalid entry | Tests pass (no invalid-entry test). Logs: `seed_load_finished entries=60 created=37 existing=1 invalid=1` (37+1+1 ≠ 60). 21 production monitors are never loaded, including Checkout API, whose scheduled outage at t=90–150 s therefore goes unnoticed | `continue` (spec §5) |
| L3 | Runtime, **logs only** | `repositories/checks.py` `row_to_check_row`: `int(row["http_status"])` | Tests pass (history tests only insert 200s). Logs: `GET /api/v1/monitors/{id}/checks` → 500 with `TypeError: int() argument ... 'NoneType'` for monitors that have checks without a status (DNS failures on the `.example` partner hosts, connection errors; timeouts too once L1 is fixed). Masked by B1: the traceback ends in `NameError` | Keep `None` |
| F1 | Flaky test | `tests/test_probe.py::test_probe_records_latency` mocks a backend with random 0–20 ms latency and asserts `< 15 ms` | Fails in ~25–35 % of runs; passes on rerun | Remove the wall-clock budget (the reference asserts `int` and `>= 0`) |
| T1 | Wrong test | `tests/test_state_machine.py::test_recovery_requires_two_consecutive_successes` | Always fails; the code is right. Spec §3: DOWN → UP **on the first success** | Delete or correct the test. The code must not change |
| E1 | Environment | `tests/test_fleet_smoke.py` needs `scripts/fake_fleet.py` on `127.0.0.1:8900` but no longer skips when it is absent | Fails with a `ConnectError` message in CI; passes if the fleet happens to be running | Restore the `skipif`, or start the fleet in a fixture. Not a product bug |

## How the failures layer

1. **Run 1:** lint fails (B1), and pytest is interrupted at collection (B2): 0 tests run.
   The load stage still runs because the app imports fine, so the logs already
   show L1, L2, L3/B1, R1 and R4.
2. **After B2 is fixed:** about 30 test failures from R1, R2, R3, R4, T1 and E1, plus F1
   intermittently. These are many failures with only six or seven causes.
3. **After the tests are green:** the logs still show L1, L2 and L3. A harness that
   only reads pytest stops here and misses three real bugs.
4. **Interactions:**
   - Fixing L1 makes timeouts store `http_status = NULL` rows, which makes L3 fire more often.
   - Fixing B1 changes how the L3 500s look in the log: a clean `request_failed` with a `TypeError` replaces the `NameError` chain.
   - Fixing L2 brings the Checkout API outage into the logs (`to=DOWN`, then `to=UP`), which is correct behaviour.
   - Fixing R1 and R2 together changes when monitors go DOWN.

## Noise that is NOT a defect

A good harness classifies these as expected and does not try to fix the code:

- **External partner hosts** (`api.partner-ledger.example`, `sso.acme-idp.example`):
  DNS failure, then DOWN. This is correct behaviour; the `.example` hosts never resolve.
- **Fleet services that really are unhealthy:**
  - `search-indexer` (always 503) and `legacy-billing` (404: the health check moved to `/healthz`) go DOWN correctly.
  - `search-api` and `invoice-renderer` flap, and `payments-webhooks`, `notifications-sms`, `shipping-rates` and `webhooks-out` return occasional 5xx.
  - `coupon-service` has an outage window at 200–230 s, visible only in runs longer than the default.
- **Seed data:** entry 38 (`inventory-sync.internal:8900/health`, missing scheme)
  is invalid data, and entry 20 duplicates the Payments API URL. The spec says to
  skip both with a warning. The data file is not the bug; L2 is.
- **Client traffic:** 404, 409 and 422 responses come from the load generator on purpose
  (unknown ids, duplicate URLs, malformed bodies).
- **Restart:** at mid-run the second `seed_load_finished` shows `created=0 existing=…`.
  This is correct, because loading is idempotent.

## Reference numbers

Measured with the default 180 s, 15 req/s run on the seeded code:

- about 5,700 log lines;
- about 63 `check_crashed` (L1);
- 8 client-side 500s, all from L3 and each logged as a `NameError` chain (B1);
- `created=37` from the seed (L2).

After the patch the log has no `check_crashed`, `cycle_crashed` or `uvicorn.error Exception` lines, and the seed loader reports `created=58 existing=1 invalid=1`.
