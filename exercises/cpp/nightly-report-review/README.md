# Exercise: review, fix, and make it stick (C++)

`nightly-report` collects last night's regression results from every HIL bench and posts a summary for the release managers. This week it said GREEN while a bench had crashed mid-run. Read `SPEC.md` first: it says what the tool is supposed to do.

This is the C++ version of `exercises/python/nightly-report-review`: same spec, same sample data, same kind of code.

Your job has three parts:

1. Review the code with your agent and find what's wrong.
2. Fix what matters, with tests that prove each fix.
3. Make sure the same kinds of problems don't come back: write rules, skills or tool settings so the next change, made by a person or an agent, gets caught or never gets written.

Part 3 is the point of the exercise. Fixing bugs is the easy part.

## Setup

You need CMake 3.20 or later, a C++20 compiler and the SQLite3 development headers (on macOS the SDK has them; on Debian or Ubuntu, `apt install libsqlite3-dev`). The first configure downloads GoogleTest and tinyxml2, so it needs network access.

```bash
cmake -S . -B build
cmake --build build
ctest --test-dir build --output-on-failure            # the team's tests, all green
./build/nightly-report sample_results --dry-run
```

The sample data in `sample_results/` is last night's real output. Compare what the tool prints with what is actually in those XML files.

## Steps (about 50 minutes)

1. **Review (15 min).** Ask your agent for a review against `SPEC.md`. A plain "review this code" gets you style comments. Give the review a structure: correctness against the spec, failure handling, security, data handling, memory and resource safety, test quality. Ask for each finding with file, line, a one-line failure scenario and a severity.

   Then check the findings yourself. Run the tool on the sample data. Agents report false positives and miss things: you decide what's real.

2. **Sort the findings (5 min).** For each real finding, decide how to stop it coming back:

   | Kind of finding | Best prevention |
   |---|---|
   | A tool can detect it every time | Compiler warning, clang-tidy check or sanitizer, run in CI |
   | A judgment call that applies to every change | A rule in `AGENTS.md` |
   | A procedure with several steps for one kind of task | A skill |
   | A behavior from the spec | A test |

   Prefer the first row whenever it works: a tool check runs every time and costs no tokens.

3. **Fix (20 min).** Fix the critical and high findings first. Every fix comes with a test that fails before it and passes after it. Have the agent write the test first.

4. **Prevent (10 min).** Write the rules, skill and tool settings from step 2. Then test them: in a fresh agent session, ask for a small change, for example "add a `--bench` option to report one bench only", and see whether your rules shape what the agent writes.

## Deliverables

- The fixed code and new tests
- `AGENTS.md` with your new rules
- At least one skill in `.claude/skills/<name>/SKILL.md` (or your agent's equivalent)
- A `.clang-tidy` file, compiler warning flags or a sanitizer build in `CMakeLists.txt`, if you found anything a tool can catch
- Three lines for the discussion: the worst finding, the one the agent missed, and the one prevention you're most confident in
