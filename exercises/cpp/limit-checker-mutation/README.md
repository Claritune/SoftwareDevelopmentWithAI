# Exercise: are the agent's tests any good? (C++)

An agent writes unit tests in seconds. Coverage looks great, so the tests must be good. This exercise checks that claim with mutation testing.

You'll ask your agent for a test suite, measure it with coverage, then measure it again with [MutantX](https://github.com/Claritune/mutantx): MutantX plants realistic bugs in the code and checks whether your tests notice. Then you close the gaps.

This is the C++ version of [`exercises/python/limit-checker-mutation`](../../python/limit-checker-mutation). The rules and the code are the same.

## The system under test

`src/limits.cpp` decides whether a board leaving the end-of-line test station passes, is marginal, fails, or goes for a retest. `SPEC.md` describes the rules: units, inclusive bounds, guard bands, board verdicts, retest policy and the yield report.

The code is correct. The question is only whether the tests would catch it if it stopped being correct.

## Setup

You need CMake 3.20+ and a C++17 compiler. GoogleTest is downloaded on the first configure.

```bash
cmake -S . -B build -DLIMITS_COVERAGE=ON
cmake --build build
ctest --test-dir build                     # 3 smoke tests, all green
```

Coverage, with [gcovr](https://gcovr.com) (`pip install gcovr`):

```bash
gcovr -r . --filter src/ --exclude-throw-branches --exclude-unreachable-branches build
gcovr -r . --filter src/ --exclude-throw-branches --exclude-unreachable-branches --txt-metric branch build
```

On macOS with Apple Clang, add `--gcov-executable "xcrun llvm-cov gcov"`. To start a fresh measurement, delete the old counters first: `find build -name '*.gcda' -delete`.

Every `tests/*_test.cpp` file is compiled into the suite. After adding a new test file, rerun the `cmake -S . -B build ...` line once so the build picks it up.

Install MutantX into this project (needs Claude Code; see the end of this page if you use a different agent):

```bash
git clone https://github.com/Claritune/mutantx /tmp/mutantx
mkdir -p .claude/skills .claude/scripts
cp -r /tmp/mutantx/src/skills/* .claude/skills/
cp /tmp/mutantx/src/scripts/*.py .claude/scripts/
```

MutantX applies and reverts patches with git, so commit your work before each mutation run. When it asks for the commands, the build command is `cmake --build build` and the test command is `ctest --test-dir build --output-on-failure`.

## Steps (about 30 minutes)

1. Read `SPEC.md` for five minutes. Note the rules where an off-by-one would matter.

2. Ask your agent for tests, the way most people do:

   > Write unit tests for src/limits.cpp in tests/limits_test.cpp.

   Build, run them and check coverage. Write down both numbers: tests passing, branch coverage.

3. Run mutation testing:

   ```
   /mutate files="src/limits.cpp" count="20"
   ```

   Write down the mutation score. Open the report and read every surviving mutant: each one is a bug your tests would ship.

4. For each survivor, decide with the agent:
   - It's a real gap: add a test for the rule in `SPEC.md` that the mutant breaks.
   - It's an equivalent mutant (the change doesn't alter behavior): mark it and move on.

   The test must check a rule from the spec, not mirror the mutant. "Value exactly at `low + band` is `Pass`" is a good test. "Line 81 uses `<`" is not.

5. Rerun only the test phase. It costs no tokens, because the mutants are already generated:

   ```bash
   python3 .claude/scripts/mx-test.py
   python3 .claude/scripts/mx-report.py
   ```

   Repeat steps 4 and 5 until the score is above 90%.

6. Turn what you learned into a rule. Add two or three lines to `AGENTS.md` (or `CLAUDE.md`) that would have made the agent write the stronger suite on the first try.

## What to bring to the discussion

- Coverage and mutation score after step 2, and the score at the end
- The surviving mutant that surprised you most
- The rule you added in step 6

## Without Claude Code

MutantX's mutant generation runs as a Claude Code skill. The test and report scripts are plain Python. If you use another agent, ask the instructor for a pre-generated mutant set, copy it to `.mutants/` and run steps 5 onward with `python3 /tmp/mutantx/src/scripts/mx-test.py`.
