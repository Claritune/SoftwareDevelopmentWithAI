# Instructor notes: firmware version properties

Remove this folder before handing the exercise to participants.

## Problems in `fwversion.py`

| # | Problem | Kind | Shrunk input (reference properties) | Property that finds it |
|---|---|---|---|---|
| 1 | Numeric prerelease identifiers compared as strings, so `rc.10 < rc.9` | Code bug | `0.0.0-2` vs `0.0.0-100` | Ordering against an oracle key written from the spec, or a spec rule property for numeric identifiers |
| 2 | `parse` crashes with `IndexError` when the prerelease is empty | Code bug | `'-'` | Parse any string: raises only `VersionError` |
| 3 | `bump(v, "minor")` keeps the patch number | Code bug | `0.0.1`, `minor` gives `0.1.1` | Bump matches the spec |
| 4 | Equality includes build metadata, ordering ignores it | Spec gap | `0.0.0` vs `0.0.0+0` | Same precedence means equal |
| 5 | Leading zeros and non-ASCII digits accepted in `MAJOR.MINOR.PATCH` | Code bug, needs a targeted strategy | `'00.0.0'` | Anything accepted prints back unchanged, fed with near-valid strings |

Problem 1 is the bug from the story in `SPEC.md`. Participants who read the spec carefully go straight for it.

Problem 5 is the test of step 4. The random-string property reports 100% of inputs rejected: random text almost never looks like a version, so it never tests what `parse` accepts. Round trip on valid strings passes, because valid strings never have leading zeros. Only a strategy that makes small edits to valid strings (insert a `0`, a `²`, a dot) finds it. `²` is worth a mention: `str.isdigit()` is true for it, `int()` refuses it. That's the second root cause behind the same bug.

Problem 4 is the human's call. Both answers are defensible:

- Builds are different images, so `==` must compare them (the reference fix). Then the spec should say so, and `latest` needs a rule for ties: the reference returns the first one in the list.
- Builds are the same release, so `==` should ignore them. Then `hash` must ignore them too, or sets and dicts break.

What matters is that a person decided and wrote it down in `SPEC.md`.

## Verified runs

```bash
python -m pytest -q instructor/solution/test_properties.py                                         # 5 failed, 4 passed
IMPL=fixed python -m pytest -q instructor/solution/test_properties.py --hypothesis-show-statistics   # 9 passed
```

The demo profile (`derandomize=True`, no example database) gives the same shrunk inputs on every run: checked twice, identical.

The 5 failures on the original are problems 1, 2, 3 and 5 plus the pinned spec examples, which fail on problem 1. The reference file holds the property for problem 4 after the decision. The first version, `(compare(a, b) == 0) == (a == b)`, fails on `0.0.0` vs `0.0.0+0`; its docstring keeps it.

`solution/fwversion_fixed.py` is the reference fix.

## Running it

- 25 minutes. Participants have the demo fresh in mind, so keep the intro to a minute.
- Agents often read `fwversion.py` anyway. If one writes an ordering property that copies `_compare_identifiers`, it passes on the bug: a good example of rule 1 in `AGENTS.md`.
- If a group finishes early, ask them to add a property for `latest` with ties, after they've made the decision on problem 4.

## Discussion points

- Which problems did smoke tests miss? All five. Four smoke tests touch every function.
- Which problem needed a human? Problem 4. Which needed the statistics? Problem 5.
- What would you put in `AGENTS.md` for your own parsers? Usually: test parse on near-valid input, not only random input.
