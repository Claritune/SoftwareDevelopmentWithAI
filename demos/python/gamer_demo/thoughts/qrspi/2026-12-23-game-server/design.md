# Design Discussion

## Current State

Greenfield: no source, tests, or `pyproject.toml` in this folder. The documents set these constraints:

- Python 3.11+, run with `python -m gamer`, tested with `pytest` (`README.md:7`, `README.md:17`, `README.md:40`)
- One process, one worker, sessions in memory (`README.md:20`)
- The server core knows no game rules (`SPEC.md:27`)
- The server validates every move (`SPEC.md:35`)

## Desired End State

One command starts a server that serves both the API and the client. Two people can play Othello from two windows, or share one window in hot-seat mode. Several matches can run at once.

How to verify it:

- Two browser windows play a full game, and each sees the other's move within about a second.
- An illegal move, or a move out of turn, is rejected and leaves the state unchanged.
- Two matches run side by side without affecting each other.
- Refreshing a window keeps the seat. Closing it shows "away" to the opponent, and the player can rejoin from the directory.
- Othello rule tests pass with no server running.
- A stub game used only in tests is playable through the API with no change to core code.

## Patterns to Follow

| Pattern | Apply? | Source |
|---------|--------|--------|
| Common interface between core and games | **Yes** | `SPEC.md:27-28` |
| Game logic with no server imports | **Yes** | `SPEC.md:29` |
| Client polls about every 750 ms | **Yes** | `README.md:26` |
| Plain HTML client, no build step | **Yes** | `README.md:3` |
| Accounts or login | **No**: a seat token only identifies a seat | `SPEC.md:51` |

## Design Decisions

### Game modules

1. **Interface**: a `Game` protocol of pure functions over immutable state. Pure functions make the rules easy to test and mean a failed move cannot leave a half-changed board.

   ```python
   class Game(Protocol):
       id: str
       name: str
       seats: tuple[str, ...]                          # ("black", "white")
       static_dir: Path                                # view.js, style.css

       def initial_state(self) -> State: ...
       def current_seat(self, state) -> str | None: ...  # None when over
       def apply_move(self, state, seat, move: dict) -> State: ...  # raises IllegalMove
       def outcome(self, state) -> Outcome | None: ...   # winner seat, or draw
       def view(self, state) -> dict: ...                # JSON sent to clients
   ```

   Each game defines its own `move` and `view` contents. The core passes them through unread.

2. **Registration**: an explicit list in `games/__init__.py`. Adding a game means a new package and one line there. Automatic discovery would add complexity for one game.

3. **Client side of a game**: each game package has a `static/` folder, served at `/games/<id>/`. Its `view.js` exports `render(container, view, context)`, and the shared game page loads it by game id. Without this, a new game would need changes to the shared client.

### Othello

4. **State**: 64 cells, the seat to move, the last move, and which seat was just passed, if any. A move is `{"row": 0-7, "col": 0-7}`.

5. **Passing**: automatic. After a move, if the opponent has no legal move, the turn returns to the mover and the view reports the pass so the client can explain it. If neither side can move, the game is over.

6. **View**: board, disc counts, legal moves for the player to move, last move, and last pass.

### Sessions

7. **Lifecycle**: `waiting` → `active` → `finished`, or `abandoned` when someone leaves.
   - Versus starts as `waiting`, and becomes `active` when the second player joins.
   - Hot-seat starts as `active`.
   - The creator plays Black (`README.md:35` for hot-seat; applied to versus too).

8. **Leave**: ends the session for everyone, with no winner recorded. Leaving a waiting session removes it from the lobby. Leaving a finished game keeps its result.

9. **Seat tokens**: creating or joining returns a random token, sent back in an `X-Player-Token` header. In versus mode it controls one seat. In hot-seat mode it controls both, and the server plays the move for whichever seat is to move. Tokens never appear in responses to other players.

10. **Concurrency**: request handlers are `async` and never `await` between checking and changing a session. With one worker, that makes each change atomic without locks. If two people join at once, the second gets a `409`.

11. **Version number**: each session has a `version` that goes up on every join, move, and leave. A move must include the version it was based on, and an outdated one gets a `409`. This stops a double-click in hot-seat from playing a move for the other side.

12. **Presence**: each authenticated request updates the seat's last-seen time. A seat unseen for 10 seconds is shown as `away`. This is display only and never ends a game. The lobby also marks waiting sessions whose creator is away.

### API

13. **Endpoints**:

    | Method and path | Purpose |
    |---|---|
    | `GET /api/games` | Game directory |
    | `GET /api/games/{game_id}/sessions` | Sessions waiting for a player |
    | `POST /api/games/{game_id}/sessions` | Create: `{name, mode}` returns session id, seat, token |
    | `POST /api/sessions/{id}/join` | Join: `{name}` returns seat, token |
    | `GET /api/sessions/{id}` | Current state; this is what clients poll |
    | `POST /api/sessions/{id}/moves` | Play: `{version, move}` returns the new state |
    | `POST /api/sessions/{id}/leave` | End the session |

    The last three require a seat token, which also keeps spectators out (`SPEC.md:69`).

14. **State response**: the generic part is `session_id`, `game_id`, `mode`, `status`, `version`, `players` (seat, name, away), `your_seats`, `current_seat`, and `outcome`. The game-specific part is a single `view` field.

15. **Errors**: always `{"error": {"code", "message"}}`. `403` for a bad token, `404` for an unknown game or session, `409` for a conflict (wrong turn, outdated version, session full or over), `422` for bad input or an illegal move. FastAPI's built-in validation errors are converted to this shape.

16. **Names**: trimmed, 1 to 24 characters, duplicates allowed. The client inserts them as text, never as HTML.

### Client

17. **Pages**: a directory page, a lobby page per game, and a game page. All are static files served by FastAPI.

18. **Polling**: the next poll is scheduled 750 ms after the previous one finishes, so slow responses never pile up. Responses with an older version than the one on screen are ignored. Returning to a hidden tab polls at once.

19. **Remembering a seat**: two windows in one browser share `localStorage`, so using it alone would let the second player overwrite the first.
    - `sessionStorage` holds the seat for this tab, which covers refresh.
    - `localStorage` holds a list of seats, which the directory page shows as "Rejoin" links. This covers a closed window.
    - The directory never redirects into a game by itself (`README.md:30`).
    - If the server no longer knows the session, the client removes the entry.

### Network

20. **Address**: `127.0.0.1:8000` by default, matching `README.md:20`. `SPEC.md:49` also allows the local network, so a `--host` option turns that on. It is off by default because there is no login.

## Project Structure

```
gamer_demo/
├── pyproject.toml            # fastapi, uvicorn; dev: pytest, httpx
├── src/gamer/
│   ├── __main__.py           # arguments, starts uvicorn
│   ├── app.py                # routes, static files, error format
│   ├── sessions.py           # sessions, tokens, presence; no FastAPI imports
│   ├── game.py               # Game protocol, Outcome, IllegalMove
│   ├── games/
│   │   ├── __init__.py       # registry
│   │   └── othello/          # rules.py, static/view.js, static/style.css
│   └── static/               # directory, lobby and game pages, shared JS
└── tests/
    ├── test_othello.py       # rules only, no server
    ├── test_sessions.py      # lifecycle, tokens, versions, presence
    ├── test_api.py           # endpoints, errors, a full game over HTTP
    └── test_extensibility.py # stub game through the unchanged core
```

`sessions.py` takes the clock as a parameter, so presence tests do not need to sleep.

The Othello tests compare the number of possible move sequences from the start with the known values for depths 1 to 6: 4, 12, 56, 244, 1396, 8200. This checks move generation and flipping. Passing and game end need their own hand-built positions, since neither occurs that early.

## Module Diagram

Solid arrows are Python imports; dotted arrows are HTTP requests and browser loading. `sessions.py` depends only on the `Game` protocol. `app.py` looks up a game in the registry and passes it in, so only the registry names Othello.

```mermaid
flowchart TB
    subgraph browser["Browser"]
        pages["static/<br/>directory, lobby, game pages"]
        view["games/othello/static/view.js<br/>draws the board"]
    end

    subgraph core["Server core: no game rules"]
        main["__main__.py<br/>arguments, uvicorn"]
        app["app.py<br/>routes, static files, errors"]
        sessions["sessions.py<br/>lifecycle, tokens, presence"]
        game["game.py<br/>Game protocol, Outcome, IllegalMove"]
    end

    subgraph games["Games"]
        registry["games/__init__.py<br/>registry"]
        othello["games/othello/rules.py<br/>Othello rules"]
    end

    pages -.->|"JSON over HTTP"| app
    pages -.->|"loads by game id"| view
    main --> app
    app --> sessions
    app --> registry
    app --> game
    sessions --> game
    registry --> othello
    othello --> game
```

## Sequence Diagrams

### Versus match

```mermaid
sequenceDiagram
    actor A as Ann (Black)
    actor B as Ben (White)
    participant API as app.py
    participant S as sessions.py
    participant G as Othello rules

    A->>API: POST /api/games/othello/sessions {name, mode: versus}
    API->>S: create session
    S->>G: initial_state()
    S-->>A: session id, seat black, token A (status waiting)

    B->>API: GET /api/games/othello/sessions
    API-->>B: Ann's waiting session
    B->>API: POST /api/sessions/{id}/join {name}
    API->>S: join
    S-->>B: seat white, token B (status active, version + 1)

    par Each client, 750 ms after its last response
        A->>API: GET /api/sessions/{id}
        API-->>A: state, version, view
    and
        B->>API: GET /api/sessions/{id}
        API-->>B: state, version, view
    end

    A->>API: POST /api/sessions/{id}/moves {version, move}
    API->>S: play move with token A
    S->>S: check token, status, version, turn
    alt Wrong turn or outdated version
        S-->>A: 409, state unchanged
    else Checks pass
        S->>G: apply_move(state, black, move)
        alt Illegal move
            G-->>S: IllegalMove
            S-->>A: 422, state unchanged
        else Legal move
            G-->>S: new state, passes already applied
            S->>G: outcome(state)
            S-->>A: new state, version + 1
            B->>API: GET /api/sessions/{id} (next poll)
            API-->>B: new state including Ann's move
        end
    end
```

Hot-seat uses the same move flow, but skips the join: one token controls both seats, and the server plays for `current_seat`.

### Closed window, rejoin, and leave

```mermaid
sequenceDiagram
    actor A as Ann
    actor B as Ben
    participant API as Server

    Note over B: Ben closes his window and polling stops
    A->>API: GET /api/sessions/{id}
    API-->>A: Ben away (unseen for 10 seconds)
    Note over A,API: The seat is held with no time limit

    Note over B: Ben opens the directory and clicks Rejoin
    B->>B: copy seat from localStorage to sessionStorage
    B->>API: GET /api/sessions/{id} with token B
    API-->>B: current state, Ben no longer away

    A->>API: POST /api/sessions/{id}/leave
    API-->>A: status abandoned, no winner
    B->>API: GET /api/sessions/{id} (next poll)
    API-->>B: status abandoned
```

## What We're NOT Doing

- WebSockets, server-sent events, or long polling
- Saving games across restarts (`SPEC.md:67`)
- Accounts, spectators, chat, rankings, or computer opponents (`SPEC.md:65-69`)
- Private sessions or join codes; every waiting session is listed
- Move clocks, forfeits, undo, or rematch
- Games with hidden information. Every player gets the same `view`; a card game would need `view` to take a seat.
- More than one worker process

## Open Risks

1. **Hidden tabs**: browsers slow timers in background tabs, in some cases to one per minute. A player whose window is hidden for several minutes may show as "away" while still there. Nothing is lost, and the tab catches up when shown.

2. **Memory**: seats are held indefinitely, so abandoned and finished sessions stay in memory until the server restarts. Acceptable for local use.

3. **Abandoned lobby entries**: a waiting session whose creator never returns stays listed, marked away. Joining it means waiting for someone who may not come back.

4. **Duplicated tabs**: duplicating a browser tab copies its `sessionStorage`, so both tabs control the same seat. The version check prevents conflicting moves.

5. **Local network use**: with `--host` set, traffic including seat tokens is unencrypted. Acceptable on a trusted network only.
