# Baseline fixture (read-only)

Real artifacts from `LOAD_DURATION=60 ./scripts/ci.sh` on the unmodified service,
2026-12-16 (see `docs/qrspi/research.md` §2). Stages: build PASS, lint FAIL,
test FAIL (test binary not built: `check_url` undeclared), load PASS (60 s,
1,416 log lines, client 500s present).

`service-console.txt` (duplicate of service.log) and the empty `fleet-console.txt`
are omitted. Never edit these files; add new fixtures in a sibling directory.
