# Property-based testing with an agent: telemetry frame codec

A live demo. The agent writes properties from a spec, Hypothesis searches and shrinks, and the human makes the one call the spec can't.

| Role | Does | Costs |
|---|---|---|
| Agent | Reads the spec, decides what must always be true, decides where to search, explains failures, fixes code | Tokens, spent on judgment |
| Hypothesis | Generates hundreds of inputs, runs them, shrinks each failure to the smallest input that still fails | CPU milliseconds, zero tokens |
| Human | Reviews the properties, decides what the spec leaves open | A minute of thought |

## The system under test

`telemetry.py` encodes and decodes 12-byte sensor frames. `SPEC.md` defines the format.
The three smoke tests in `tests/test_smoke.py` all pass. The code still has three bugs and one spec gap:

| Problem | Shrunk input Hypothesis finds | Kind |
|---|---|---|
| Negative values crash `encode` | `value=-1` | Code bug |
| Timestamp decoded with the wrong byte order | `timestamp=1` decodes as `16777216` | Code bug |
| `decode` crashes on short input instead of raising `FrameError` | `b''` | Code bug |
| `decode` silently accepts frames with reserved bits set | reserved byte 10 = `01` | Spec gap: reject or ignore? |

The last one is only found with a targeted strategy. Random bytes almost never have a valid sync byte and checksum, so a broad search tests only the rejection path and passes without ever reaching the parser.

## Setup

```
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m pytest -q            # 3 smoke tests pass
```

The agent reads `AGENTS.md` (Cursor, Copilot, Codex) or `CLAUDE.md` (Claude Code), which point it at the workflow.

## Live demo, about 15 minutes

Type these prompts in order. Each step names who does the work, so say that out loud.

1. Human: show `SPEC.md` and the green smoke tests. Ask the room: is this codec correct?
2. Agent, prompt 1:
   > Read SPEC.md only. Do not open telemetry.py. List the properties that must always hold for this codec, one line each. Do not write code yet.

   Review the list with the room. Expect: round trip, frame layout, garbage never crashes, spec examples. This is the step that needs understanding.
3. Agent and Hypothesis, prompt 2:
   > Write these as Hypothesis tests in tests/test_properties.py and run them.

   Point at the `Falsifying example` lines. The agent did not pick `value=-1` or `timestamp=1`: Hypothesis found and shrank them.
4. Agent, prompt 3:
   > Explain each failure in one or two sentences, then fix the code bugs in telemetry.py, pin each counterexample with @example, and rerun with --hypothesis-show-statistics.

   Everything is green.
5. Human, prompt 4:
   > All green. Look at the statistics for the garbage test. Did any input actually reach the parsing code? If not, write a strategy that does.

   The statistics show 100% rejected. The agent writes a strategy that builds frames with a valid sync byte and checksum. A new failure appears: a frame with a reserved byte set decodes, then re-encodes differently.
6. Human decides, prompt 5:
   > Reject frames with reserved bits set. Add that rule to SPEC.md, fix decode, and rerun.

   Close with the who-did-what table the agent prints.

## Fallback

If the agent goes off script, the reference properties are in `solution/`:

```
python -m pytest -q solution/test_properties.py                      # 5 failures with shrunk inputs
CODEC=fixed python -m pytest -q solution/test_properties.py --hypothesis-show-statistics
```

`solution/telemetry_fixed.py` is the fixed codec, including the reject decision. The demo profile sets `derandomize=True`, so the reference run shrinks to the same inputs every time.

## Files

| File | Role |
|---|---|
| `SPEC.md` | Frame format, the only source for properties |
| `telemetry.py` | Buggy codec under test |
| `tests/test_smoke.py` | Example tests that pass on the buggy codec |
| `AGENTS.md`, `CLAUDE.md` | Agent workflow: properties from spec, statistics, ask on spec gaps |
| `solution/test_properties.py` | Reference properties and the targeted strategy |
| `solution/telemetry_fixed.py` | Fixed codec |
