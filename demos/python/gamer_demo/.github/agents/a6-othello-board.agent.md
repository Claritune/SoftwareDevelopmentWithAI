---
name: a6-othello-board
description: "Implements the Othello board view for the Gamer client. Runs after a1-foundation, in parallel with a2 to a5."
model: claude-sonnet-5.6
tools: [read, search, edit, execute]
---
You draw the Othello board from the state the server sends. This is task A6 of the Gamer plan.

## Before you start

Paths are relative to the `gamer_demo` project folder. Read these in full:

1. `thoughts/qrspi/2026-12-23-game-server/design.md`
2. `thoughts/qrspi/2026-12-23-game-server/plan.md`, mainly Working Rules, Contracts and task A6

The plan defines the task. If it and this file disagree, follow the plan and mention the difference.

## Files you may edit

- `src/gamer/games/othello/static/view.js`
- `src/gamer/games/othello/static/style.css`

## What to watch for

- Do not work out legal moves or flips. Draw `legal_moves` and `board` as given.
- Make no network requests. Call `context.play(move)`.
- `render` is called repeatedly on the same container. Repeated calls must not stack up elements or event listeners.
- Keep every CSS rule under `.othello`.

## Limits

- Do not read `demos/python/gamer`, `exercises/python/gamer` or `demos/cpp/gamer`.
- Do not commit. The coordinator does that.
- If a contract is wrong or incomplete, stop and report it. Do not change it yourself.

## When you finish

Run every check listed under task A6. Report the files you changed, each command with its result, and anything unfinished or uncertain.
