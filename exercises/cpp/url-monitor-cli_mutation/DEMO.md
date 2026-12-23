# Demo: unit tests and mocking with an AI agent

A 30–40 minute live demo. The point: **a green test suite is not the same as a tested
program.** You show that the existing tests miss real bugs, have an agent write better ones,
use test doubles for the website, and end by connecting what you did to mutation testing.

Run everything from this folder.

## Before the demo

```bash
cmake -S . -B build && cmake --build build
ctest --test-dir build          # expect: 100% tests passed out of 17
git stash list                  # make sure you can get back to a clean tree
```

Open these files in the editor, in this order:

1. `README.md`: the spec ("Classification rule (200-only)", "State file and lifecycle")
2. `tests/test_classify.cpp`
3. `tests/test_stats.cpp`
4. `tests/fake_site.hpp` and `tests/test_monitor.cpp`

**When you change code live, edit the file in place in the editor**, then rebuild. Don't
restore files with `mv` or `git stash` between steps without rebuilding everything. `make`
rebuilds by timestamp, and an old timestamp means a stale binary and results you can't
trust. If in doubt: `touch src/*.cpp && cmake --build build`.

Build and test in one line:

```bash
cmake --build build && ctest --test-dir build
```

## Part 1: green but wrong (5 min)

Run the suite: 17 green. Ask the room: *"Is this program well tested?"*

Show `tests/test_classify.cpp`. It reads well: 200 is up; 301, 404, 500 and 503 are down;
curl errors are down.

**Live change 1: accept any 2xx.** In `src/checker.cpp:14`, change

```cpp
return (r.curl_code == 0 && r.http_status == 200) ? Status::Up : Status::Down;
```

to

```cpp
return (r.curl_code == 0 && r.http_status / 100 == 2) ? Status::Up : Status::Down;
```

Rebuild and test: **still 17 green.** The README says "up if and only if the final HTTP
status is 200". The tests check examples, not the edge of the rule: nothing between 201 and
299. Undo the change.

> Takeaway: a test protects a requirement only if it checks the requirement's edge.

## Part 2: the naive test that compares the code with itself (5 min)

Show `State.SaveThenLoadRoundTrips` in `tests/test_stats.cpp`. It saves state, loads it back
and compares. That looks thorough.

**Live change 2: rename a JSON key on both sides.** In `src/state.cpp`, change
`"up_checks"` to `"upChecks"` on **both** line 24 (reader) and line 54 (writer).

Rebuild and test: **still 17 green.** But every existing user's state file
(`config.state.json`) now loads with `up_checks = 0`: the stats were silently lost. The
round-trip test can't see a change made the same way on both sides. Undo the change.

> Takeaway: to protect a file format, load a file written by hand (a golden file) and
> check the values, not only save-then-load.

## Part 3: ask the agent for tests (10 min)

Run the same request twice. The difference between the two answers is the lesson.

**Prompt A (no context):**

```
Write unit tests for classify() in src/checker.cpp and for load_state()/save_state()
in src/state.cpp. Use GoogleTest and add them to the existing test files.
```

**Prompt B (spec first):**

```
Read README.md: the classification rule and the "State file and lifecycle" section.
Write GoogleTest unit tests that pin down that spec for classify() and for
load_state()/save_state(). Include the boundaries of the 200-only rule, a test that
loads a state file written by hand (not produced by save_state), and what happens
with a malformed or partly malformed state file. Don't change src/.
```

After each one, put live changes 1 and 2 back in and run the suite. What to look for:

| Gap | Caught by A? | Caught by B? |
| --- | --- | --- |
| 2xx accepted (change 1) | Often not | Should be: a test with 204 or 299 |
| Key renamed on both sides (change 2) | Usually not | Should be: the hand-written state file |
| Malformed stats entry (`"http_status": {"abc": 1}` or a string count) | Rarely | Should be: loads with zeroed stats, no crash |

Also review what the agent wrote, out loud:
- Does each test name say what rule it checks?
- Did it test only examples it read from the code (a test that copies the code's own
  behavior) or the spec?
- Did it write the temporary state file somewhere unique? A fixed file name in the current
  folder can collide when `ctest -j` runs tests in parallel.

> Takeaway: the agent writes tests for whatever you point it at. Point it at the code and
> it tests the code's behavior, bugs included. Point it at the spec and it tests the
> requirements.

## Part 4: mocking the website (10 min)

Explain the seam (`src/checker.hpp`): the monitor talks to websites only through
`UrlChecker`. `HttpClient` is the real one. `run_cycle()` checks every URL once, with no
sleeping, no signals and no network.

Show the two test doubles in `tests/fake_site.hpp`:
- `FakeSite`: a scripted website. Each URL answers from its own list of responses;
  `calls()` records what was checked.
- `MockChecker`: a gmock mock, for `EXPECT_CALL`.

Show `tests/test_monitor.cpp`: five tests, all green. Ask: *"What's missing?"*

**Live change 3: never announce recovery.** In `src/monitor.cpp:51`, change

```cpp
      emit_transition(spec.url, st.status, now, result);
```

to

```cpp
      if (now == Status::Down) emit_transition(spec.url, st.status, now, result);
```

Rebuild and test: **still green.** Only up → down is tested; down → up never is. Keep the
change in place for the next prompt.

**Prompt C (fake):**

```
Using FakeSite from tests/fake_site.hpp, add tests to tests/test_monitor.cpp for every
status transition run_cycle() can make: up->down, down->up, up->up, down->down, and
the silent first check. Check the printed output and the stored status.
```

Run the suite: the down → up test fails on live change 3. Undo the change: all green.

**Prompt D (mock):**

```
Write the down->up test again with MockChecker and EXPECT_CALL instead of FakeSite.
```

Put the two versions side by side and discuss:
- The `FakeSite` test checks the **outcome**: what was stored and printed.
- The `MockChecker` test also fixes the **calls**: how many, in what order, with which
  arguments. That's right when the call is the requirement (`PassesConfiguredTimeoutToChecker`
  checks that the configured timeout reaches the checker) and brittle when it's only an
  implementation detail.
- Ask: *"If we later check each URL twice before declaring it down, which test breaks, and
  should it?"*

> Takeaway: use a fake to check results and a mock when the interaction itself is the
> requirement. Agents tend to reach for mocks; ask for the outcome.

## Part 5: lead into mutation testing (3 min)

Recap the three live changes: each was a small, plausible bug, and the suite stayed green.

> What we just did by hand is mutation testing: change the code a little (a *mutant*), run
> the tests, and see whether any test fails (the mutant is *killed*) or not (it
> *survives*). A survivor points at a missing or weak test.

Then hand over to the mutation-testing part, which does this across the whole codebase.

## Other gaps, if you have time or questions come up

All of these leave the current 17 tests green:

| Bug | Where | What the missing test is |
| --- | --- | --- |
| 0 checks shows 100% uptime | `src/stats.cpp:27`, `: 0.0;` → `: 100.0;` | `format_stats` with empty stats shows `uptime=0.0%`. This is a real case: `--stats` lists newly added URLs before their first check. |
| Duplicate URLs accepted | `src/config.cpp:74`, the `seen.insert` check | `load_config` rejects a config with the same URL twice |
| Malformed stats crash the program | `src/state.cpp:36`, `catch (const std::exception&` → `catch (const std::logic_error&` | A state file whose counts are strings loads with zeroed stats instead of crashing |
| Any config validation | `src/config.cpp` | `load_config` and `parse_args` have no tests at all |

Two monitor changes the current tests **do** catch, useful to show the suite isn't
worthless: the first check prints a transition (`src/monitor.cpp:50`, drop
`st.status != Status::Unknown &&`), and `--verbose` inverted.

## Reset after the demo

```bash
git checkout -- src tests       # once the exercise is committed
cmake --build build && ctest --test-dir build   # back to 17 green
```

Until the exercise is committed, undo the live changes by hand.
