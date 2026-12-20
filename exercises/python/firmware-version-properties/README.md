# Exercise: property testing firmware versions

You saw the flow in the telemetry demo. Now run it yourself: your agent reads the spec and writes properties, Hypothesis searches and shrinks, and you decide what the spec leaves open.

| Role | Does |
|---|---|
| Agent | Reads `SPEC.md`, writes the properties and strategies, explains each failure |
| Hypothesis | Generates hundreds of inputs, runs them, shrinks every failure to the smallest one |
| You | Review the properties, check the statistics, decide what the spec doesn't say |

## The system under test

`fwversion.py` parses, prints, orders and bumps firmware version strings like `2.4.0-rc.10+b417`. The release tooling uses it to pick the newest image, and every bench's flashing station uses it before a flash. `SPEC.md` has the rules and a short story of why the team doesn't trust it.

The four smoke tests in `tests/test_smoke.py` all pass.

## Setup

```bash
pip install -e ".[dev]"
python -m pytest -q          # 4 smoke tests, all green
```

`AGENTS.md` (and `CLAUDE.md`, which points to it) tells your agent how to split the work with Hypothesis. Read it before you start.

## Steps (about 25 minutes)

1. Ask for properties, not code:

   > Read SPEC.md only. Do not open fwversion.py. List the properties that must always hold, one line each. Do not write code yet.

   Review the list. Is there a property for every function in the spec? For parse on any string, not just valid ones?

2. Have the agent write them and run them:

   > Write these as Hypothesis tests in tests/test_properties.py and run them with --hypothesis-show-statistics.

3. For every failure, get a one-line diagnosis and decide: code bug or spec gap? If it's a spec gap, you decide what the right behavior is and add it to `SPEC.md`. The agent doesn't decide that.

4. Check the statistics, especially for the test that feeds random strings to `parse`. How many of those strings were valid versions? If a property never reaches the code it's meant to test, ask the agent for a strategy that does.

5. Fix the code bugs, pin every shrunk counterexample with `@example`, and rerun until green.

## What to bring to the discussion

- How many problems you found, and which property found each one
- The spec gap you found and what you decided
- One problem that only showed up after you looked at the statistics
