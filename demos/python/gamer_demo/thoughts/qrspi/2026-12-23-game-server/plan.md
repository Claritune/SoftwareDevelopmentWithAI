# Implementation Plan (Parallel Agents)

## Overview

Build the game server described in `design.md` using nine agents. One agent first writes the shared contracts. Up to five agents then work at the same time, each on files no other agent touches. The last two connect the pieces and review the result.

All paths are relative to `demos/python/gamer_demo/`. Decision numbers such as "D9" refer to the numbered Design Decisions in `design.md`.

## Parallel Map

```mermaid
flowchart LR
    A1["A1 Foundation<br/>Opus 5.6"]

    subgraph together["Can run at the same time"]
        A2["A2 Othello rules<br/>Sonnet 5.6"]
        A3["A3 Sessions<br/>Opus 5.6"]
        A4["A4 Game page, shared JS<br/>Opus 5.6"]
        A5["A5 Directory, lobby<br/>Haiku 5.5"]
        A6["A6 Othello board<br/>Sonnet 5.6"]
    end

    A7["A7 HTTP API<br/>Sonnet 5.6"]
    A8["A8 Integration<br/>Opus 5.6"]
    A9["A9 Review<br/>Opus 5.6"]

    A1 --> A2 & A3 & A4 & A5 & A6
    A3 --> A7
    A2 & A4 & A5 & A6 & A7 --> A8
    A8 --> A9
```

| Step | Agents running | Starts when |
|---|---|---|
| 1 | A1 | The plan is approved |
| 2 | A2, A3, A4, A5, A6 | A1 is committed |
| 3 | A7, beside any step 2 agents still running | A3 is committed |
| 4 | A8 | A2 and A4 to A7 are committed |
| 5 | A9 | A8 is committed |

The longest chain is A1 → A3 → A7 → A8 → A9, so a delay in A3 delays everything after it. Start A3 first in step 2. With fewer agent slots, A5 and A6 can wait the longest.

## Agents and Models

| Agent | Task | Complexity | Model | Why |
|---|---|---|---|---|
| A1 | Foundation and contracts | Small, high impact | `claude-opus-5.6` | Every other agent builds on it |
| A2 | Othello rules | Medium | `claude-sonnet-5.6` | Well-known rules, exact expected results |
| A3 | Sessions | High | `claude-opus-5.6` | Tokens, versions, presence and two modes interact |
| A4 | Game page and shared JS | High | `claude-opus-5.6` | Polling order and seat storage are subtle and have few automated tests |
| A5 | Directory and lobby pages | Low | `claude-haiku-5.5` | Simple pages over functions defined below |
| A6 | Othello board view | Medium | `claude-sonnet-5.6` | One self-contained drawing function |
| A7 | HTTP API | Medium | `claude-sonnet-5.6` | Thin layer over A3 with a fixed error table |
| A8 | Integration | High | `claude-opus-5.6` | Finds faults that cross module boundaries |
| A9 | Review, read-only | High | `claude-opus-5.6` | Fresh context, did not write the code |

Models are matched to task difficulty by tier: Opus for hard or high-impact work, Sonnet for well-specified work, Haiku for simple work. This is a judgement, not a measurement. If an agent fails its checks twice, rerun the task one tier up.

## Working Rules

1. **One shared tree, exclusive files.** Each agent edits only the files it owns. Separate worktrees are avoided because the existing `.venv` imports from this folder's `src/`, so tests in another worktree would run the wrong code.
2. **Contracts are frozen after A1.** An agent that needs a contract change stops and reports it. The coordinator decides, updates this file, and tells the affected agents.
3. **Agents do not commit.** The coordinator runs the agent's checks, then commits that agent's files by name. Never use `git add .`.
4. **Run only your own tests** until step 4, because other files may be half-written.
5. **Fixes go to the owner.** From step 4 on, A8 may edit any file. A9 reports findings and changes nothing.
6. **Do not read** `demos/python/gamer`, `exercises/python/gamer` or `demos/cpp/gamer`. This is a from-scratch build.

### File ownership

| Agent | Owns |
|---|---|
| A1 | `pyproject.toml`, `src/gamer/__init__.py`, `src/gamer/game.py`, `src/gamer/games/__init__.py`, `src/gamer/games/othello/__init__.py`, `tests/stub_game.py`, `tests/stub_static/view.js` |
| A2 | `src/gamer/games/othello/rules.py` (A1 creates a skeleton), `tests/test_othello.py` |
| A3 | `src/gamer/sessions.py`, `tests/test_sessions.py` |
| A4 | `src/gamer/static/api.js`, `seats.js`, `game.html`, `game.js`, `style.css` |
| A5 | `src/gamer/static/index.html`, `index.js`, `lobby.html`, `lobby.js` |
| A6 | `src/gamer/games/othello/static/view.js`, `style.css` |
| A7 | `src/gamer/app.py`, `src/gamer/__main__.py`, `tests/test_api.py`, `tests/test_extensibility.py` |
| A8 | `tests/test_full_game.py`, `README.md` |

### Agent definitions

Each agent is defined in `.github/agents/`, with its model, tools and file limits:

| Agent | Definition |
|---|---|
| A1 | `a1-foundation` |
| A2 | `a2-othello-rules` |
| A3 | `a3-sessions` |
| A4 | `a4-game-page` |
| A5 | `a5-lobby-pages` |
| A6 | `a6-othello-board` |
| A7 | `a7-http-api` |
| A8 | `a8-integration` |
| A9 | `a9-review` |

The main chat session is the coordinator. To start an agent, name it and give the absolute path of the project folder, for example: "Do task A3 in `<path to gamer_demo>`." Its definition tells it what to read. When rerunning a failed task, include the failing output.

If a model in this plan changes, change it in the definition too.

## Contracts

### Game interface: `src/gamer/game.py`

```python
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol


class IllegalMove(Exception):
    """The move is malformed or breaks the game's rules."""


@dataclass(frozen=True)
class Outcome:
    winner: str | None  # None means a draw


class Game(Protocol):
    id: str
    name: str
    seats: tuple[str, ...]
    static_dir: Path  # contains view.js and style.css

    def initial_state(self) -> Any: ...
    def current_seat(self, state: Any) -> str | None: ...
    def apply_move(self, state: Any, seat: str, move: dict[str, Any]) -> Any: ...
    def outcome(self, state: Any) -> Outcome | None: ...
    def view(self, state: Any) -> dict[str, Any]: ...
```

`gamer/games/__init__.py` exports `GAMES: tuple[Game, ...] = (Othello(),)`.

### Sessions: `src/gamer/sessions.py`

```python
class SessionError(Exception):
    code: str     # one of the codes in the error table
    message: str


@dataclass(frozen=True)
class SeatGrant:
    session_id: str
    seat: str
    token: str


class SessionStore:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None: ...
    def create(self, game: Game, name: str, mode: Literal["versus", "hotseat"]) -> SeatGrant: ...
    def waiting(self, game_id: str) -> list[dict[str, Any]]: ...
    def join(self, session_id: str, name: str) -> SeatGrant: ...
    def state(self, session_id: str, token: str) -> dict[str, Any]: ...
    def move(self, session_id: str, token: str, version: int, move: dict[str, Any]) -> dict[str, Any]: ...
    def leave(self, session_id: str, token: str) -> dict[str, Any]: ...
```

All methods are synchronous. `sessions.py` does not import FastAPI or `gamer.games`.

### App: `src/gamer/app.py`

```python
def create_app(
    games: Sequence[Game] = GAMES,
    clock: Callable[[], float] = time.monotonic,
) -> FastAPI: ...
```

Static files: each game's `static_dir` is served at `/games/<game_id>/`, then `src/gamer/static/` at `/`. Page addresses are `/`, `/lobby.html?game=<game_id>` and `/game.html?session=<session_id>`.

### JSON

The token goes in the `X-Player-Token` header.

| Request | Body | Response |
|---|---|---|
| `GET /api/games` | none | `[{"id": "othello", "name": "Othello"}]` |
| `GET /api/games/{id}/sessions` | none | `[{"session_id": "...", "creator": "Ann", "away": false}]` |
| `POST /api/games/{id}/sessions` | `{"name": "Ann", "mode": "versus"}` | `201`, `{"session_id", "seat", "token"}` |
| `POST /api/sessions/{id}/join` | `{"name": "Ben"}` | `{"session_id", "seat", "token"}` |
| `GET /api/sessions/{id}` | none | state |
| `POST /api/sessions/{id}/moves` | `{"version": 3, "move": {"row": 2, "col": 3}}` | state |
| `POST /api/sessions/{id}/leave` | none | state |

State:

```json
{
  "session_id": "...",
  "game_id": "othello",
  "mode": "versus",
  "status": "active",
  "version": 3,
  "players": [
    {"seat": "black", "name": "Ann", "away": false},
    {"seat": "white", "name": "Ben", "away": true}
  ],
  "your_seats": ["black"],
  "current_seat": "white",
  "outcome": null,
  "view": {}
}
```

- `status` is `waiting`, `active`, `finished` or `abandoned`.
- `current_seat` is `null` unless the status is `active`.
- `outcome` is `null` until finished, then `{"winner": "black"}`, or `{"winner": null}` for a draw.
- `players` lists only players who have joined.

Othello `view`:

```json
{
  "board": [[null, "black", "white", null, null, null, null, null]],
  "counts": {"black": 2, "white": 2},
  "legal_moves": [{"row": 2, "col": 3}],
  "last_move": null,
  "passed": null
}
```

`board` has 8 rows of 8 cells (one row is shown). Row 0 is the top. `last_move` is `null` before the first move, then `{"row": 2, "col": 3}`. `passed` is the seat whose turn was just skipped, or `null`.

### Errors

Every error is `{"error": {"code": "...", "message": "..."}}`.

| Code | HTTP | When |
|---|---|---|
| `game_not_found` | 404 | Unknown game id |
| `session_not_found` | 404 | Unknown session id |
| `bad_token` | 403 | Token missing or not valid for this session |
| `session_waiting` | 409 | A move before the second player joins |
| `session_full` | 409 | Joining a session that is already active |
| `session_over` | 409 | A move or join after the session has ended |
| `stale_version` | 409 | The version does not match |
| `wrong_turn` | 409 | It is the other seat's turn |
| `illegal_move` | 422 | The game raised `IllegalMove` |
| `invalid_request` | 422 | The request body failed validation |
| `invalid_request` | 404, 405 | Unknown `/api/` address, or wrong method for one |

A move is checked in this order: session, token, status, version, turn, rules.

### Client modules

```js
// static/api.js: each function returns parsed JSON or throws ApiError
export class ApiError extends Error {}  // has .status and .code
export function listGames() {}
export function listWaiting(gameId) {}
export function createSession(gameId, name, mode) {}
export function joinSession(sessionId, name) {}
export function getState(sessionId, token) {}
export function sendMove(sessionId, token, version, move) {}
export function leaveSession(sessionId, token) {}

// static/seats.js: a seat is {session_id, game_id, seat, name, token}
export function saveSeat(seat) {}         // this tab and the rejoin list
export function tabSeat(sessionId) {}     // this tab's seat, or null
export function rejoinableSeats() {}      // array of seats
export function adoptSeat(seat) {}        // use a rejoin entry in this tab
export function forgetSeat(token) {}      // remove from the rejoin list

// games/<id>/view.js
export function render(container, view, context) {}
// context: {status, players, yourSeats, currentSeat, canMove, play(move)}
```

`render` runs again on every new version and replaces the contents of `container`. It does not make requests; it calls `context.play(move)`.

## Tasks

### A1: Foundation and contracts

- `pyproject.toml`: package `gamer` 0.1.0, Python 3.11+, `src` layout with setuptools. Dependencies `fastapi` and `uvicorn`; `dev` extra `pytest` and `httpx`. Include `static/*` and `games/*/static/*` as package data. Set pytest `testpaths` to `tests`.
- `game.py` and `games/__init__.py` as in the contracts.
- `games/othello/rules.py` skeleton: class `Othello` with its attributes set and methods that raise `NotImplementedError`, so the registry imports from the start.
- `tests/stub_game.py`: class `Countdown`, id `countdown`, seats `("first", "second")`. It starts at 3. A move is `{"take": 1}` or `{"take": 2}`, and whoever takes the last one wins. Its view is `{"remaining": n}`. It lets A3 and A7 test without Othello.

**Checks**
- [ ] `.venv/bin/pip install -e ".[dev]"` succeeds
- [ ] `.venv/bin/python -c "from gamer.games import GAMES; print(GAMES[0].id)"` prints `othello`
- [ ] From `tests/`, a short script plays `Countdown` to a win for each seat and gets `IllegalMove` for `{"take": 3}`

### A2: Othello rules

- Immutable state: cells, seat to move, last move, passed seat (D4 to D6).
- `apply_move` raises `IllegalMove` for missing or non-integer coordinates, off-board cells, occupied cells, and moves that flip nothing.
- No imports from `gamer.sessions`, `gamer.app` or FastAPI.

**Expected results for the tests** (a cell such as `e6` is column e, row 6, so `row` 5, `col` 4)
- Start: White on d4 and e5, Black on e4 and d5. Black's legal moves are d3, c4, f5 and e6.
- Number of move sequences at depths 1 to 6: 4, 12, 56, 244, 1396, 8200.
- Early finish: `e6 f4 e3 f6 g5 d6 e7 f5 c5` ends the game with Black winning 13 to 0.
- Pass: after `e6 f6 c4 e7 e8 d8 g7 f8`, Black has no move, `passed` is `black`, and White plays again.
- Whole game: always playing the first legal move, by row then column, takes 60 moves and ends Black 19, White 45, with Black passed 4 times.
- Draw: test `outcome` on a hand-built full board with 32 discs each.

**Checks**
- [ ] `.venv/bin/pytest tests/test_othello.py -q` passes

### A3: Sessions

- Implements D7 to D12. Tokens and session ids come from `secrets`.
- In hot-seat mode, White is named "Player 2", the token controls both seats, and the returned seat is the first one.
- Any request with a valid token updates last-seen for the seats it controls. A seat unseen for more than 10 seconds is away.
- The version goes up on join, move and leave. It does not change for presence.
- Leaving a finished game returns the state unchanged. Leaving twice is harmless.

**Tests** use `Countdown` and a fake clock. Cover:
- both modes, and the lobby list before and after a join or leave
- every session error code, and that a rejected move changes nothing
- an outdated version in hot-seat being rejected
- away after 10 seconds, and back after a request
- two sessions not affecting each other
- tokens never appearing in `state` or `waiting`

**Checks**
- [ ] `.venv/bin/pytest tests/test_sessions.py -q` passes

### A4: Game page and shared JavaScript

- `api.js` and `seats.js` as in the contracts. Store each rejoin entry under its own `localStorage` key, `gamer.seat.<token>`, so two windows cannot overwrite each other's list.
- `game.js` follows D18:
  - Wait 750 ms after each response before the next poll, and poll at once when the tab becomes visible.
  - Ignore any state older than the one shown. For the same version, update only the player header.
  - After `stale_version` or `wrong_turn`, poll at once.
  - Keep polling through network errors and show that the connection is lost.
- The page loads `view.js` and `style.css` from `/games/<game_id>/`, using `game_id` from the state.
- Show player names, seats, away status, whose turn it is, the result, and a Leave button with a confirmation.
- Stop polling and call `forgetSeat` when the session is finished, abandoned, or unknown.
- With no seat for this session in the tab, link back to the directory.
- `style.css` styles all shared pages. A5 uses plain semantic HTML and the classes `card`, `button`, `error` and `muted`.
- Names are inserted with `textContent`, never `innerHTML`.

**Checks**
- [ ] `node --check` passes on each `.js` file
- [ ] A temporary Node script with fake storage confirms that two seats in one session are both kept, and that `forgetSeat` removes only one

### A5: Directory and lobby pages

- `index.html`: lists games, each linking to its lobby, and shows "Rejoin" links from `rejoinableSeats()`. Clicking one calls `adoptSeat` and opens the game page. The page never redirects by itself (D19).
- `lobby.html`: a name field (1 to 24 characters), a Versus or Hot-seat choice with Versus preselected, a Create button, and the waiting sessions with Join buttons. Mark creators who are away. Refresh the list every 2 seconds.
- After creating or joining, call `saveSeat` and open the game page.
- Show API errors on the page. Insert names with `textContent`.

**Checks**
- [ ] `node --check` passes on each `.js` file

### A6: Othello board view

- `render` draws an 8×8 grid of buttons, disc counts, the last move, and a message when `passed` is set.
- Legal moves are marked and clickable only when `context.canMove` is true.
- Each cell has a label for screen readers, such as "d3, legal move". The board fits a narrow window.
- All CSS rules sit under one `.othello` class.

**Checks**
- [ ] `node --check` passes on `view.js`

### A7: HTTP API

- `create_app` with the routes, error table and static files from the contracts. Handlers are `async` and contain no `await` around store calls (D10).
- A missing token header gives `bad_token`, not a validation error.
- Validation errors are converted to `invalid_request`. Names are trimmed before their length is checked.
- `__main__.py`: `--host` (default `127.0.0.1`) and `--port` (default `8000`), one worker.
- `test_extensibility.py`: passes `Countdown` to `create_app` and plays a full game over HTTP. It also fetches `/games/countdown/view.js`.

**Checks**
- [ ] `.venv/bin/pytest tests/test_api.py tests/test_extensibility.py -q` passes

### A8: Integration

- `test_full_game.py`: two players finish an Othello game over HTTP, always playing the first entry in `legal_moves` sorted by row then column. Expect Black 19, White 45. Run a second session at the same time and confirm it is unaffected.
- Run the server and work through the browser checks below. Fix what fails, keeping to the contracts.
- Update `README.md`: document `--host` with a warning that there is no login, and mention Rejoin.

**Checks**
- [ ] `.venv/bin/pytest -q` passes
- [ ] Two windows in one browser play several moves, each appearing in the other window within about a second
- [ ] Refreshing either window keeps its own seat
- [ ] Closing a window shows "away" after about 10 seconds, and Rejoin restores the seat
- [ ] Leave ends the game in both windows
- [ ] Hot-seat plays both sides, and a double-click plays only one move
- [ ] A player named `<b>x</b>` appears as plain text
- [ ] The browser console shows no errors

### A9: Review

Read-only. Compare the code with `SPEC.md`, `design.md` and this plan. Report only faults that affect behaviour, each with a file, line and way to reproduce it. Look closely at:
- token leaks and missing token checks
- `await` between checking and changing a session
- game rules or the word "othello" in core or shared client files
- out-of-order poll responses
- tests that would pass even if the feature were broken

**Checks**
- [ ] Every R1 to R6 requirement in `SPEC.md` is marked met or not met, with evidence
- [ ] The coordinator has fixed or explicitly accepted each finding, and `.venv/bin/pytest -q` passes

## Differences From the QRSPI Guides

- **No `structure.md`.** The Contracts section covers its purpose: signatures and boundaries.
- **Layers instead of vertical slices.** Slices would have agents editing the same files. The cost is that the first full playthrough happens only in A8. The stub game and fixed contracts reduce that risk.
