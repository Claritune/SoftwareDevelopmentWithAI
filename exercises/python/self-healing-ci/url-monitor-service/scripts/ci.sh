#!/usr/bin/env bash
# Local CI pipeline for the URL monitor service.
#
# Stages (each writes its output to ci-artifacts/):
#   1. build   uv sync (locked dependencies)                -> build.txt
#   2. lint    ruff check                                   -> lint.txt
#   3. test    pytest with JUnit XML                        -> pytest.txt, junit.xml
#   4. load    production simulation with the seed data     -> service.log, ...
#
# Every stage runs even if an earlier one failed, so one run collects all the
# evidence. The script exits non-zero if any stage failed.
#
# Environment:
#   LOAD_DURATION   seconds of simulated production traffic (default 180)
#   LOAD_RPS        API requests per second during the simulation (default 15)
#   SKIP_LOAD=1     skip stage 4

set -u
cd "$(dirname "$0")/.."

OUT=ci-artifacts
rm -rf "$OUT"
mkdir -p "$OUT"

declare -a SUMMARY=()
FAILED=0

stage() {
  local name=$1; shift
  local logfile=$1; shift
  echo "==> $name"
  local start=$SECONDS
  if "$@" >"$OUT/$logfile" 2>&1; then
    SUMMARY+=("PASS  $name ($((SECONDS - start))s)  -> $OUT/$logfile")
  else
    local rc=$?
    SUMMARY+=("FAIL  $name ($((SECONDS - start))s, exit $rc)  -> $OUT/$logfile")
    FAILED=1
  fi
}

stage build build.txt uv sync --extra dev --frozen
stage lint  lint.txt  uv run --frozen ruff check app tests scripts
stage test  pytest.txt uv run --frozen pytest -rA --junitxml="$OUT/junit.xml"
if [[ "${SKIP_LOAD:-0}" != "1" ]]; then
  stage load load.txt uv run --frozen python scripts/generate_load.py \
    --out-dir "$OUT" --duration "${LOAD_DURATION:-180}" --rps "${LOAD_RPS:-15}"
fi

echo
echo "CI summary"
printf '  %s\n' "${SUMMARY[@]}"
exit $FAILED
