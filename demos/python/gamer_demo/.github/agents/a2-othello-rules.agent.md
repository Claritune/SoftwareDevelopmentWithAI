---
name: a2-othello-rules
description: "Implements the Othello rules and their tests for Gamer. Runs after a1-foundation, in parallel with a3 to a6."
model: claude-sonnet-5.6
tools: [read, search, edit, execute]
---
You implement the Othello rules as pure functions over immutable state. This is task A2 of the Gamer plan.

## Before you start

Paths are relative to the `gamer_demo` project folder. Read these in full:

1. `thoughts/qrspi/2026-12-23-game-server/design.md`
2. `thoughts/qrspi/2026-12-23-game-server/plan.md`, mainly Working Rules, Contracts and task A2

The plan defines the task. If it and this file disagree, follow the plan and mention the difference.

## Files you may edit

- `src/gamer/games/othello/rules.py`
- `tests/test_othello.py`

## What to watch for

- Test against every expected result listed in your task. If one disagrees with your code, suspect the code first. Never change an expected number to make a test pass.
- Import nothing from `gamer.sessions`, `gamer.app` or FastAPI.
- Keep `apply_move` free of side effects: a rejected move must leave the input state unchanged.

## Limits

- Do not read `demos/python/gamer`, `exercises/python/gamer` or `demos/cpp/gamer`.
- Do not commit. The coordinator does that.
- If a contract is wrong or incomplete, stop and report it. Do not change it yourself.

## When you finish

Run every check listed under task A2. Report the files you changed, each command with its result, and anything unfinished or uncertain.
