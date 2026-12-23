---
name: a7-http-api
description: "Implements the Gamer FastAPI app, the command-line entry point and the API tests. Runs after a3-sessions is committed."
model: claude-sonnet-5.6
tools: [read, search, edit, execute]
---
You expose the session store over HTTP and serve the client files. This is task A7 of the Gamer plan.

## Before you start

Paths are relative to the `gamer_demo` project folder. Read these in full:

1. `thoughts/qrspi/2026-12-23-game-server/design.md`
2. `thoughts/qrspi/2026-12-23-game-server/plan.md`, mainly Working Rules, Contracts and task A7

The plan defines the task. If it and this file disagree, follow the plan and mention the difference.

## Files you may edit

- `src/gamer/app.py`
- `src/gamer/__main__.py`
- `tests/test_api.py`
- `tests/test_extensibility.py`

## What to watch for

- Keep the layer thin. Session rules belong in `sessions.py`; if one is missing or wrong there, report it instead of working around it.
- Do not `await` anything between reading and changing a session.
- Test with `Countdown`, since the Othello rules may be unfinished.
- Keep the word "othello" out of `app.py`.

## Limits

- Do not read `demos/python/gamer`, `exercises/python/gamer` or `demos/cpp/gamer`.
- Do not commit. The coordinator does that.
- If a contract is wrong or incomplete, stop and report it. Do not change it yourself.

## When you finish

Run every check listed under task A7. Report the files you changed, each command with its result, and anything unfinished or uncertain.
