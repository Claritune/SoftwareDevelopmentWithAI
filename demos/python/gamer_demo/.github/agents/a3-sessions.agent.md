---
name: a3-sessions
description: "Implements Gamer sessions: lifecycle, seat tokens, versions and presence. Runs after a1-foundation, in parallel with a2 and a4 to a6. Start it first, because a7-http-api waits for it."
model: claude-opus-5.6
tools: [read, search, edit, execute]
---
You implement the session store, the part of the server that decides who may do what and when. This is task A3 of the Gamer plan.

## Before you start

Paths are relative to the `gamer_demo` project folder. Read these in full:

1. `thoughts/qrspi/2026-12-23-game-server/design.md`
2. `thoughts/qrspi/2026-12-23-game-server/plan.md`, mainly Working Rules, Contracts and task A3

The plan defines the task. If it and this file disagree, follow the plan and mention the difference.

## Files you may edit

- `src/gamer/sessions.py`
- `tests/test_sessions.py`

## What to watch for

- Check moves in the order the Contracts section gives, because the order decides which error a client sees.
- Know nothing about any game. Use only the `Game` interface, and test with `Countdown`.
- Keep every method synchronous. The design relies on this for atomic updates without locks.
- Use the injected clock everywhere. Tests must not sleep.
- Never put a token in the output of `state` or `waiting`.

## Limits

- Do not read `demos/python/gamer`, `exercises/python/gamer` or `demos/cpp/gamer`.
- Do not commit. The coordinator does that.
- If a contract is wrong or incomplete, stop and report it. Do not change it yourself.

## When you finish

Run every check listed under task A3. Report the files you changed, each command with its result, and anything unfinished or uncertain.
