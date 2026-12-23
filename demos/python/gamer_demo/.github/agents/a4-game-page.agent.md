---
name: a4-game-page
description: "Implements the Gamer game page and the shared client JavaScript for API calls, seat storage and polling. Runs after a1-foundation, in parallel with a2, a3, a5 and a6."
model: claude-opus-5.6
tools: [read, search, edit, execute]
---
You build the game page and the JavaScript modules that the other pages share. This is task A4 of the Gamer plan.

## Before you start

Paths are relative to the `gamer_demo` project folder. Read these in full:

1. `thoughts/qrspi/2026-12-23-game-server/design.md`
2. `thoughts/qrspi/2026-12-23-game-server/plan.md`, mainly Working Rules, Contracts and task A4

The plan defines the task. If it and this file disagree, follow the plan and mention the difference.

## Files you may edit

- `src/gamer/static/api.js`
- `src/gamer/static/seats.js`
- `src/gamer/static/game.html`
- `src/gamer/static/game.js`
- `src/gamer/static/style.css`

## What to watch for

- The server does not exist yet. Work from the JSON and error tables in the Contracts section.
- Two windows in one browser share `localStorage` but not `sessionStorage`. Keep each window's seat separate.
- A poll response can arrive after a newer move response. Never let it overwrite newer state.
- Keep this code free of Othello knowledge. The board comes from the game's own `view.js`.
- Insert player names with `textContent`.

## Limits

- Do not read `demos/python/gamer`, `exercises/python/gamer` or `demos/cpp/gamer`.
- Do not commit. The coordinator does that.
- If a contract is wrong or incomplete, stop and report it. Do not change it yourself.

## When you finish

Run every check listed under task A4. Report the files you changed, each command with its result, and anything unfinished or uncertain.
