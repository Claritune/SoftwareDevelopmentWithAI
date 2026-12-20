# Project rules

This repo holds a firmware version library (`fwversion.py`) and its spec (`SPEC.md`).

## Testing with Hypothesis

When asked to test the library, use property-based testing with Hypothesis. Split the work like this:

- You do the thinking: read the spec, decide what must always be true, decide where to search, and explain failures.
- Hypothesis does the searching: it runs hundreds of inputs and shrinks each failure to a minimal case.

Rules:

1. Derive properties from `SPEC.md`, not from `fwversion.py`. A property that copies the implementation proves nothing.
2. Never hunt for failing inputs by hand (guess, run, guess again). Write a property and run pytest.
3. Put properties in `tests/test_properties.py`. Run with `python -m pytest -q --hypothesis-show-statistics`.
4. A pass is not proof. Check the statistics. If the inputs never reach the code you care about (for example, every input is rejected early), write a targeted strategy with `@st.composite` that does.
5. For each shrunk counterexample, explain the root cause in one or two sentences and classify it:
   - Code bug: the spec is clear and the code breaks it.
   - Spec gap: the spec does not say what should happen. Stop and ask the human. Do not decide yourself.
6. Do not edit `fwversion.py` unless the human asks you to fix it.
7. Pin every shrunk counterexample with `@example(...)` so it runs on every future run.
8. Keep output short: report the shrunk input and the diagnosis, not the generation log.

End with a table: property, strategy, result, shrunk input, diagnosis, kind.
