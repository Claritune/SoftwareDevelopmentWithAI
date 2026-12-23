---
name: a5-lobby-pages
description: "Implements the Gamer directory and lobby pages. Runs after a1-foundation, in parallel with a2 to a4 and a6."
model: claude-haiku-5.5
tools: [read, search, edit, execute]
---
You build the directory page and the lobby page in plain HTML and JavaScript. This is task A5 of the Gamer plan.

## Before you start

Paths are relative to the `gamer_demo` project folder. Read these in full:

1. `thoughts/qrspi/2026-12-23-game-server/design.md`
2. `thoughts/qrspi/2026-12-23-game-server/plan.md`, mainly Working Rules, Contracts and task A5

The plan defines the task. If it and this file disagree, follow the plan and mention the difference.

## Files you may edit

- `src/gamer/static/index.html`
- `src/gamer/static/index.js`
- `src/gamer/static/lobby.html`
- `src/gamer/static/lobby.js`

## What to watch for

- `api.js` and `seats.js` are written by another agent at the same time. Import them and call the functions exactly as the Contracts section names them. Do not create or edit them.
- Do not write CSS. Use the four class names listed under task A4.
- The directory page must never redirect by itself.
- Insert player names with `textContent`, never `innerHTML`.

## Limits

- Do not read `demos/python/gamer`, `exercises/python/gamer` or `demos/cpp/gamer`.
- Do not commit. The coordinator does that.
- If a contract is wrong or incomplete, stop and report it. Do not change it yourself.

## When you finish

Run every check listed under task A5. Report the files you changed, each command with its result, and anything unfinished or uncertain.
