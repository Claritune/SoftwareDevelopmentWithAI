# Implementation Plan

## Overview

Build a single-threaded foreground `url-monitor` that checks positional `http://` and `https://` URLs with libcurl and prints a line only when a URL transitions UP or DOWN. This is a high-level multi-agent plan: `structure.md` and `research.md` are not in the artifact directory, so the work is split by the five modules in `design.md` (one agent each), with interfaces frozen here so agents do not renegotiate product behavior.

Padding is closed: the keyword is a left-aligned 4-column field, then two spaces, then the URL, then two spaces, then the parenthetical. That matches the README sample (`UP` is followed by four spaces before the URL). C++17 only: format timestamps with `gmtime_r` and `strftime`, not `std::format`.

## Modules

### Agent 1 — Config

**Owns:** `include/config.hpp`, `src/config.cpp`, `tests/config_test.cpp`.

**Does:** Hand-rolled argv parse. Flags may appear before positionals. Form is `--flag value` (space, not `=`). Defaults: `--interval` 30, `--timeout` 10, `--failure-threshold` 3. `--log-file` is optional. Duplicate URLs stay as separate entries. Zero or negative integers, unknown flags, missing flag values, a non-`http`/`https` scheme, and an empty URL list are errors.

**Must not:** Open the log file, check URLs, format transitions, or link libcurl.

```cpp
struct Config {
  int interval_seconds = 30;
  int timeout_seconds = 10;
  int failure_threshold = 3;
  std::optional<std::string> log_file;  // empty optional if unset
  std::vector<std::string> urls;
};

// On failure, error is a single line without a trailing newline.
struct ParseError { std::string message; };

std::variant<Config, ParseError> parse_args(int argc, char* argv[]);
```

### Agent 2 — Checker

**Owns:** `include/checker.hpp`, `src/curl_checker.cpp`, `tests/curl_checker_test.cpp`.

**Does:** One GET. Success is a finished transfer, at most 10 redirects, HTTP status &lt; 400. Failure reasons, last one wins: `timeout`, `HTTP <code>`, `redirect limit`, `DNS error`, `connection error`, `TLS error`. `--timeout` is curl’s total transaction timeout. Body is discarded. Certificate verification stays at curl defaults (set `CURLOPT_SSL_VERIFYPEER` to 1 and `CURLOPT_SSL_VERIFYHOST` to 2 explicitly so nothing turns them off). Redirect protocols are only HTTP and HTTPS; a scheme change fails as `connection error`. Latency is `steady_clock` milliseconds for that attempt. libcurl global init and the easy handle live in an RAII wrapper. No bare `new` / `delete`.

**Must not:** Track UP/DOWN, sleep between URLs, or write the operator log.

`reason_text` is the only place those six strings are spelled. Notifier calls it for DOWN details.

```cpp
enum class FailureReason {
  Timeout, HttpStatus, RedirectLimit, Dns, Connection, Tls
};

struct CheckResult {
  bool ok = false;
  int http_status = 0;   // set on success and on HttpStatus
  int latency_ms = 0;    // set on success
  FailureReason reason = FailureReason::Connection;
};

std::string reason_text(const CheckResult& result);

class Checker {
 public:
  virtual ~Checker() = default;
  virtual CheckResult check(std::string_view url) = 0;
};

class CurlChecker : public Checker {
 public:
  explicit CurlChecker(int timeout_seconds);
  CheckResult check(std::string_view url) override;
};
```

Map `CURLE_OPERATION_TIMEDOUT` to timeout; `CURLE_COULDNT_RESOLVE_HOST` and `CURLE_COULDNT_RESOLVE_PROXY` to DNS; `CURLE_TOO_MANY_REDIRECTS` to redirect limit; `CURLE_SSL_*` (connect error, cert problem, cacert, peer failed verification) to TLS; HTTP status ≥ 400 to `HTTP <code>`; everything else, including a redirect onto a non-http(s) scheme, to connection error.

### Agent 3 — UrlTracker

**Owns:** `include/url_tracker.hpp`, `src/url_tracker.cpp`, `tests/url_tracker_test.cpp`.

**Does:** Pure per-URL state. Each URL starts UP with streak 0. No line exists until `observe` returns a transition, and it does not return one for the initial UP.

- Failure while UP: increment streak. When `streak == failure_threshold`, become DOWN and return one DOWN transition.
- Further failures while DOWN: increment streak, return nothing.
- Success while UP: streak = 0, return nothing.
- Success while DOWN: become UP, streak = 0, return one UP transition.
- A success clears the streak even one check before the threshold.

Duplicate URL strings are independent keys (separate map entries in insertion order is unnecessary; key them by index or by a caller-supplied id). The monitor passes the same string the user typed. Use the URL string as the key only if duplicates were rejected — they are not — so key by the index `main` will pass, or store a vector parallel to `Config::urls`. Prefer index:

```cpp
enum class TransitionKind { Up, Down };

struct Transition {
  TransitionKind kind;
  std::string url;
  CheckResult result;          // the observation that caused the flip
  int consecutive_failures;    // DOWN only: the threshold streak
  std::chrono::system_clock::time_point when;
};

class UrlTracker {
 public:
  explicit UrlTracker(int failure_threshold, std::vector<std::string> urls);
  std::optional<Transition> observe(
      std::size_t index, const CheckResult& result,
      std::chrono::system_clock::time_point now);
};
```

**Must not:** Call curl, parse argv, or format text. Include `checker.hpp` for `CheckResult` only.

### Agent 4 — Notifier

**Owns:** `include/notifier.hpp`, `src/notifier.cpp`, `tests/notifier_test.cpp`.

**Does:** Open `--log-file` at construction (append). If it cannot be opened, throw or return an error the caller prints to stderr and exits 1 — no transition line is written. Format one transition and write the same bytes to stdout and, when configured, to the file. Flush both after every line.

Line shape, UTC, second resolution, `Z` suffix:

```text
[2026-06-11T10:00:00Z] DOWN  https://example.com  (3 consecutive failures, last: HTTP 503)
[2026-06-11T10:02:00Z] UP    https://example.com  (HTTP 200, 142ms)
```

Equivalent layout: `"[" + timestamp + "] " + left_pad(keyword, 4) + "  " + url + "  " + "(" + detail + ")"`.

- DOWN detail: `"<n> consecutive failures, last: " + reason_text(result)`.
- UP detail: `"HTTP " + status + ", " + latency_ms + "ms"` (no space before `ms`).

**Must not:** Decide whether a transition happened, or talk to libcurl. Include `url_tracker.hpp` for `Transition`.

```cpp
class Notifier {
 public:
  // Throws std::runtime_error if log_file is set and cannot be opened.
  Notifier(std::ostream& out, const std::optional<std::string>& log_file);
  void emit(const Transition& transition);
};
```

### Agent 5 — Main

**Owns:** `src/main.cpp`, `include/monitor.hpp`, `src/monitor.cpp`, `tests/monitor_test.cpp`, `CMakeLists.txt`, and the libcurl prerequisite note in the build instructions (a short Build section in `README.md` plus a comment at the top of `CMakeLists.txt`). No other agent edits these files.

**Does:** Wire the four modules. Install `SIGINT`/`SIGTERM` handlers that only set a `std::atomic<bool>` and write one byte to a self-pipe (no allocation, no logging in the handler). Loop:

1. Record `round_start` on `steady_clock`.
2. For each URL in argv order, if the stop flag is set, do not start that check. Otherwise `checker.check`, then `tracker.observe`, then `notifier.emit` when a transition is present. If the flag becomes set during `check`, finish that call (curl returns on its own), emit if needed, then skip the remaining URLs.
3. If stopping, leave the loop and return 0.
4. Otherwise sleep with `poll` on the self-pipe until `round_start + interval`. If the round already overran, do not sleep. A byte on the pipe wakes the sleep early.

Exit `0` after a caught signal. Exit `1` for parse errors and an unopenable log file, reason on stderr, no transition lines. Check failures are state input, not process failure. No `--once`, no extra exit codes.

```cpp
int run_monitor(const Config& config, Checker& checker, Notifier& notifier,
                const std::atomic<bool>& stop);
// Returns 0. Tests set `stop` from another thread or a fake checker.
```

The production `main` creates `CurlChecker`, `UrlTracker`, and `Notifier`, installs the signal handler, and passes the atomic flag. `run_monitor` stays free of curl types so the signal test injects a fake `Checker`.

## Dependencies

| Module | Needs before it can compile | Does not wait for |
| --- | --- | --- |
| Config | nothing | everyone else |
| Checker | nothing (defines `CheckResult`) | tracker, notifier, main |
| UrlTracker | `CheckResult` in `include/checker.hpp` | `CurlChecker` body, notifier, main |
| Notifier | `Transition` in `include/url_tracker.hpp`, `reason_text` declared in `checker.hpp` | tracker body, curl body, main |
| Main | all four headers and their `.cpp` behavior | — |

`CMakeLists.txt` is the other shared contract. Only Main writes it. It lists every file above up front, even while other agents still own the contents.

## Concurrency map

One agent per module. Headers in wave 0 are copied from the snippets above so parallel agents do not invent a second CLI or a second state machine.

```mermaid
graph TD
  wave0["Wave 0: five agents, disjoint files"]
  config["Agent 1 Config"]
  checker["Agent 2 Checker"]
  tracker["Agent 3 UrlTracker"]
  notifier["Agent 4 Notifier"]
  main["Agent 5 Main"]
  wave0 --> config
  wave0 --> checker
  wave0 --> tracker
  wave0 --> notifier
  wave0 --> main
  checker -->|"CheckResult, reason_text"| tracker
  checker -->|"reason_text"| notifier
  tracker -->|"Transition"| notifier
  config -->|"Config"| main
  checker -->|"Checker, CurlChecker"| main
  tracker -->|"UrlTracker"| main
  notifier -->|"Notifier"| main
```

| Wave | Parallel agents | Wait for | Produce | Verify |
| --- | --- | --- | --- | --- |
| 0 | All five, disjoint files | nothing | Headers and empty `.cpp` stubs that compile; `CMakeLists.txt`; Build note | configure and build |
| 1 | Config, Checker, UrlTracker, Notifier | Wave 0 headers | Implementations and their unit tests | `ctest -R 'config\|tracker\|notifier\|curl'` |
| 2 | Main only | Wave 1 | `run_monitor`, signals, `main`, monitor test | `ctest -R monitor` plus full `ctest` |
| 3 | Main only | Wave 2 | Cross-module check against the design’s verify list | full `ctest` and the manual CLI checks |

Wave 1 is real parallelism: Config and the curl fixture do not need the state machine, and the state machine does not need a live curl handle. Notifier tests build `Transition` values directly. Main is the only agent blocked on other agents’ implementations, because it is the integration owner and the only editor of `CMakeLists.txt`.

Shared-file rules:

- `CMakeLists.txt`, `src/main.cpp`, `include/monitor.hpp`, `src/monitor.cpp`, `tests/monitor_test.cpp`, and the README Build section: Main only.
- Each other agent touches only the files listed under its module.
- Nobody adds a config file, thread pool, `--once`, JSON, HEAD, or an UNKNOWN state.
- If a header snippet in this plan is wrong for a compile, Main is the only agent who edits another module’s header, and only to keep the signature identical across call sites. Behavior changes go back to Design, not into a drive-by edit.

## Phases

### Phase 1: Wave 0 — freeze interfaces

#### Changes

Each agent adds its headers and a `.cpp` that defines the declared functions with stub returns (`parse_args` returns a parse error, `check` returns a connection failure, `observe` returns nullopt, `emit` does nothing, `run_monitor` returns 0). Main writes `CMakeLists.txt`:

- `cmake_minimum_required(VERSION 3.20)`, `CMAKE_CXX_STANDARD 17`.
- `find_package(CURL REQUIRED)` on a library target `urlmonitor_lib` that contains every module `.cpp` except `src/main.cpp`.
- Executable `url-monitor` from `src/main.cpp`, linked to `urlmonitor_lib` and `CURL::libcurl`.
- GoogleTest via `FetchContent` at `v1.15.2`, test binary `url-monitor-tests`, linked to `urlmonitor_lib` and GTest, not linked into `url-monitor`.
- `enable_testing()` and `gtest_discover_tests`.
- Comment naming the system libcurl development package (`libcurl4-openssl-dev` on Debian/Ubuntu, the macOS SDK curl or `brew install curl`). Repeat that in a short README Build section: configure, build, test.

```bash
cmake -S . -B build
cmake --build build
ctest --test-dir build --output-on-failure
```

#### Verification

##### Automated

- [x] `cmake -S . -B build` configures
- [x] `cmake --build build` compiles without errors or warnings
- [x] `ctest --test-dir build --output-on-failure` runs (stubs may have zero tests)

##### Manual

- [ ] File ownership matches the module list; no agent has edited another agent’s files

### Phase 2: Wave 1 — module behavior

#### Changes

Four agents fill their `.cpp` files and tests. They do not edit `CMakeLists.txt` if the wave 0 file list is already complete. If a test file was missing from CMake, only Main adds the path.

- Config tests: defaults; flags before positionals; `--flag=value` rejected; missing value; zero and negative integers; unknown flag; no URLs; `ftp://` rejected; two identical URLs both kept.
- UrlTracker tests: N failures emit one DOWN; one success while DOWN emits one UP; unchanged state returns nullopt; start is UP with no transition before the first observation; a success one check before N clears the streak; further failures while DOWN stay silent; two indices with the same URL string do not share streak.
- Notifier tests: exact DOWN and UP bytes including the 4-column keyword; same bytes in the log file; flush (a second reader sees the line before destruction); unopenable path fails at construction and writes nothing.
- CurlChecker tests against a local HTTP fixture (test-owned server, not the system `curl` binary): GET success captures status and a non-negative latency; status ≥ 400 becomes `HTTP <code>`; more than 10 redirects becomes `redirect limit`; a blackholed port and a short timeout becomes `timeout`; a refused port becomes `connection error`; an unresolvable name becomes `DNS error`; a redirect to a non-http(s) scheme becomes `connection error`. TLS: do not disable verification. If an HTTPS fixture is too heavy, assert the failure of `https://127.0.0.1` on the plain HTTP fixture port is `TLS error`, and keep verify options at the defaults above.

#### Verification

##### Automated

- [x] `cmake --build build` compiles without errors or warnings
- [x] `ctest --test-dir build --output-on-failure -R 'config|tracker|notifier|curl'` passes

##### Manual

- [ ] DOWN/UP sample lines in the notifier test match `design.md` byte for byte aside from the URL and numbers under test

### Phase 3: Wave 2 — process loop

#### Changes

Main implements `run_monitor` and `main`. Monitor test uses a fake `Checker`:

- Startup path is covered by a direct `parse_args` / `Notifier` construction test already in wave 1; `main` prints `ParseError::message` and constructor failures to stderr and returns 1.
- Fake checker blocks in `check` until the test sets the atomic flag, then returns a failure. The loop emits at most the transition for that URL and does not call `check` for a later URL. `run_monitor` returns 0.
- Interval: a round that finishes faster than `interval_seconds` waits; a round whose fake checks already exceed the interval starts the next round without an extra sleep. Use a 1-second interval only in a test that would be slow — prefer injecting the clock by passing `interval_seconds` of 1 and a checker that records call time, or keep this assertion manual if a one-second sleep is the only honest check. Do not add a virtual clock unless the test cannot be written otherwise. A one-second test is acceptable.

Signal installation stays in `main`, not in `run_monitor`, so the unit test does not raise `SIGINT`.

#### Verification

##### Automated

- [ ] `cmake --build build` compiles without errors or warnings
- [ ] `ctest --test-dir build --output-on-failure` passes
- [ ] `ctest --test-dir build --output-on-failure -R monitor` passes

##### Manual

- [ ] `./build/url-monitor` with no args exits 1 and the reason is on stderr
- [ ] `./build/url-monitor ftp://example.com` exits 1
- [ ] `./build/url-monitor --log-file /no/such/dir/monitor.log http://127.0.0.1:1` exits 1
- [ ] A running process given SIGINT after a check has started exits 0

### Phase 4: Wave 3 — integration

#### Changes

No new product behavior. Main runs the full suite and the manual checks below. Fix only integration mismatches (a signature drift, a CMake omit, a log line that does not match the sample).

#### Verification

##### Automated

- [ ] `cmake -S . -B build && cmake --build build && ctest --test-dir build --output-on-failure` passes from a clean build directory

##### Manual

- [ ] Two URLs are checked in argv order, one at a time (fake or local servers that record start times)
- [ ] No line is printed while a URL stays UP
- [ ] After `--failure-threshold` consecutive failures, one DOWN line appears; the next failure is silent; the next success is one UP line
- [ ] With `--log-file`, that file receives the same bytes as stdout
- [ ] SIGINT during a slow check lets that check finish, skips the remaining URLs, and exits 0

## Agent handoff

Paste one block per agent.

**Config.** Input: this plan’s Config snippet and `answers.md` item 1. Output: parser plus tests. May touch `include/config.hpp`, `src/config.cpp`, `tests/config_test.cpp`. Must not touch `CMakeLists.txt` or any other module. Done when the config `ctest` filter passes and bad argv never returns a `Config`.

**Checker.** Input: Checker snippet and design decisions 4 and 7. Output: `CurlChecker`, `reason_text`, fixture tests. May touch `include/checker.hpp`, `src/curl_checker.cpp`, `tests/curl_checker_test.cpp`. Must not change `CheckResult` field meanings. Done when the six reason strings are produced by the fixture cases above.

**UrlTracker.** Input: state machine in design decision 5 and the `CheckResult` header. Output: pure tracker plus tests. May touch `include/url_tracker.hpp`, `src/url_tracker.cpp`, `tests/url_tracker_test.cpp`. Must not call curl. Done when threshold, recovery, silence, and per-index isolation tests pass.

**Notifier.** Input: the two sample lines and `reason_text`. Output: formatter, startup file open, tests. May touch `include/notifier.hpp`, `src/notifier.cpp`, `tests/notifier_test.cpp`. Must not decide transitions. Done when the sample DOWN and UP lines match, including keyword padding.

**Main.** Input: every header from wave 0 and design decisions 1 and 8. Output: CMake, Build note, loop, signal self-pipe, monitor test, final `ctest`. May touch only its files. Done when the phase 3 and phase 4 checkboxes are checked.

## Deviations

`structure.md` and `research.md` are absent, so this plan stays at module granularity instead of expanding a structure outline file by file. Research is skipped for this greenfield exercise (`README.md`). The next detailed, slice-by-slice plan should still come from `/qrspi/4_structure` on `thoughts/qrspi/2026-12-16-url-monitor-cli/`, then a full `/plan` once `structure.md` exists. Until that happens, implementers can follow the waves above without adding scope.
