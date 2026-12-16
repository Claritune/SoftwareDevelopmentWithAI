#!/usr/bin/env bash
# Local CI pipeline for the URL monitor service.
#
# Stages (each writes its output to ci-artifacts/):
#   1. build   CMake configure + build the service binary       -> build.txt
#   2. lint    clang-tidy over src/ (rules in .clang-tidy)      -> lint.txt
#   3. test    build the GoogleTest suite, run it with ctest    -> test.txt, junit.xml
#   4. load    production simulation with the seed data         -> service.log, ...
#
# Every stage runs even if an earlier one failed, so one run collects all the
# evidence. The script exits non-zero if any stage failed.
#
# Environment:
#   BUILD_DIR       CMake build directory (default build); kept between runs
#   CLANG_TIDY      clang-tidy executable (default: PATH, then Homebrew llvm)
#   LOAD_DURATION   seconds of simulated production traffic (default 180)
#   LOAD_RPS        API requests per second during the simulation (default 15)
#   SKIP_LOAD=1     skip stage 4

set -u
cd "$(dirname "$0")/.."
ROOT=$PWD

OUT=ci-artifacts
BUILD_DIR=${BUILD_DIR:-build}
/bin/rm -rf "$OUT"
mkdir -p "$OUT"

JOBS=$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 4)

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

build() {
  # A failed compile leaves the previous binary behind; never test a stale one.
  /bin/rm -f "$BUILD_DIR/url-monitor"
  cmake -S . -B "$BUILD_DIR" -DCMAKE_BUILD_TYPE=Debug &&
    cmake --build "$BUILD_DIR" --target url-monitor --parallel "$JOBS"
}

find_clang_tidy() {
  if [[ -n "${CLANG_TIDY:-}" ]]; then echo "$CLANG_TIDY"; return; fi
  if command -v clang-tidy >/dev/null 2>&1; then command -v clang-tidy; return; fi
  if command -v brew >/dev/null 2>&1; then
    local candidate
    candidate="$(brew --prefix llvm 2>/dev/null)/bin/clang-tidy"
    if [[ -x "$candidate" ]]; then echo "$candidate"; return; fi
  fi
  return 1
}

lint() {
  local tidy
  if ! tidy=$(find_clang_tidy); then
    echo "clang-tidy not found: install LLVM or set CLANG_TIDY" >&2
    return 127
  fi
  if [[ ! -f "$BUILD_DIR/compile_commands.json" ]]; then
    echo "$BUILD_DIR/compile_commands.json missing: the build stage did not configure" >&2
    return 2
  fi
  local -a extra=()
  if [[ "$(uname)" == "Darwin" ]]; then
    # A Homebrew clang-tidy does not know where Apple's SDK headers are.
    extra=(--extra-arg=-isysroot --extra-arg="$(xcrun --show-sdk-path)")
  fi
  echo "$("$tidy" --version | grep -i version | head -1)"
  find src -name '*.cpp' | sort | xargs "$tidy" -p "$BUILD_DIR" --quiet "${extra[@]}"
}

test_suite() {
  # As in build(): without this a failed compile would run the old test binary.
  /bin/rm -f "$BUILD_DIR/url_monitor_tests"
  local rc=0
  echo "--- build tests"
  cmake --build "$BUILD_DIR" --target url_monitor_tests --parallel "$JOBS" || rc=$?
  echo "--- run tests"
  # Run ctest even if the build failed: it then reports url_monitor_tests_NOT_BUILT.
  ctest --test-dir "$BUILD_DIR" --timeout 60 --output-on-failure \
    --output-junit "$ROOT/$OUT/junit.xml" || rc=$?
  return $rc
}

stage build build.txt build
stage lint  lint.txt  lint
stage test  test.txt  test_suite
if [[ "${SKIP_LOAD:-0}" != "1" ]]; then
  stage load load.txt uv run --frozen python scripts/generate_load.py \
    --out-dir "$OUT" --service-binary "$BUILD_DIR/url-monitor" \
    --duration "${LOAD_DURATION:-180}" --rps "${LOAD_RPS:-15}"
fi

echo
echo "CI summary"
printf '  %s\n' "${SUMMARY[@]}"
exit $FAILED
