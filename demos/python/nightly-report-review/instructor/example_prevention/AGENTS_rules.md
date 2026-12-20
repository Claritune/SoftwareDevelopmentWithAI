## Rules

Append to the Rules section of AGENTS.md.

### Failures

- Never drop a failure silently. When a file can't be read or parsed, report it as broken and make the night RED. Never return an empty result instead.
- Catch only the exceptions you expect, by name. No bare `except:` and no `except Exception: pass`.
- A missing input is a failure: a bench listed in `benches.txt` with no results is reported as broken.

### Data

- Order runs by their run number as an integer, through one helper. Never sort run ids as strings.
- Every figure in the report (pass rate, counts, status) has one function that computes it. Never compute it again somewhere else.
- Writes to the history database are idempotent: running the report twice on the same night gives the same database.
- SQL always uses `?` parameters. Never build SQL with f-strings or `+`.

### Outside world

- No secrets in the repo. URLs with tokens, passwords and keys come from environment variables named in `SPEC.md`.
- No `shell=True`. Use library calls (for HTTP, `urllib.request`) or `subprocess.run` with a list of arguments.
- Close what you open: use `with` for files, connections and responses.

### Tests

- Every behavior in `SPEC.md` has a test, including the failure paths: broken file, error element, missing bench, two runs of one bench.
- Never mock the function under test. Mock only the outside world (network, clock).
- A bug fix starts with a test that fails before the fix.
