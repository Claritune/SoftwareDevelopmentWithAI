# Exercise: are the agent's tests any good?

An agent writes unit tests in seconds. Coverage looks great, so the tests must be good. This exercise checks that claim with mutation testing.

You'll ask your agent for a test suite, measure it with coverage, then measure it again with [MutantX](https://github.com/Claritune/mutantx): MutantX plants realistic bugs in the code and checks whether your tests notice. Then you close the gaps.

## The system under test

`limits.py` decides whether a board leaving the end-of-line test station passes, is marginal, fails, or goes for a retest. `SPEC.md` describes the rules: units, inclusive bounds, guard bands, board verdicts, retest policy and the yield report.

The code is correct. The question is only whether the tests would catch it if it stopped being correct.

## Setup

```bash
pip install -e ".[dev]" pytest-cov
python -m pytest                                   # 3 smoke tests, all green
python -m pytest --cov=limits --cov-branch         # how much do they cover?
```

Install MutantX into this project (needs Claude Code; see the end of this page if you use a different agent):

```bash
git clone https://github.com/Claritune/mutantx /tmp/mutantx
mkdir -p .claude/skills .claude/scripts
cp -r /tmp/mutantx/src/skills/* .claude/skills/
cp /tmp/mutantx/src/scripts/*.py .claude/scripts/
```

MutantX applies and reverts patches with git, so commit your work before each mutation run.

## Steps (about 30 minutes)

1. Read `SPEC.md` for five minutes. Note the rules where an off-by-one would matter.

2. Ask your agent for tests, the way most people do:

   > Write unit tests for limits.py in tests/test_limits.py.

   Run them and check coverage. Write down both numbers: tests passing, branch coverage.

3. Run mutation testing:

   ```
   /mutate files="limits.py" count="20"
   ```

   Write down the mutation score. Open the report and read every surviving mutant: each one is a bug your tests would ship.

4. For each survivor, decide with the agent:
   - It's a real gap: add a test for the rule in `SPEC.md` that the mutant breaks.
   - It's an equivalent mutant (the change doesn't alter behavior): mark it and move on.

   The test must check a rule from the spec, not mirror the mutant. "Value exactly at `low + band` is `PASS`" is a good test. "Line 71 uses `<`" is not.

5. Rerun only the test phase. It costs no tokens, because the mutants are already generated:

   ```bash
   python .claude/scripts/mx-test.py
   python .claude/scripts/mx-report.py
   ```

   Repeat steps 4 and 5 until the score is above 90%.

6. Turn what you learned into a rule. Add two or three lines to `AGENTS.md` (or `CLAUDE.md`) that would have made the agent write the stronger suite on the first try.

## What to bring to the discussion

- Coverage and mutation score after step 2, and the score at the end
- The surviving mutant that surprised you most
- The rule you added in step 6

## Without Claude Code

MutantX's mutant generation runs as a Claude Code skill. The test and report scripts are plain Python. If you use another agent, ask the instructor for a pre-generated mutant set, copy it to `.mutants/` and run steps 5 onward with `python /tmp/mutantx/src/scripts/mx-test.py`.
