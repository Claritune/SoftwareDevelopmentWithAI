# Gamer

Local turn-based game server with a plain HTML client. Version 1 hosts Othello.

## Setup

Python 3.11 or newer.

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Run

```bash
.venv/bin/python -m gamer
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The server binds `127.0.0.1:8000` with one worker. Sessions live in memory and disappear when the process stops.

## Play versus (two windows)

1. In the first window, open Othello, enter a display name, leave mode on **Versus**, and create a session.
2. In a second window, open Othello, enter the other player's name, and join the waiting session from the lobby.
3. Black moves first. Each window polls about every 750 ms, so the opponent's move appears shortly after it is played.
4. Refresh restores the same seat from the stored player token. Closing a window leaves the session open; the other player sees **away** until that seat polls again.
5. **Leave** ends the session for both players.

Two windows in the same browser work. A second window stays on the directory so the other player can join, while a refresh of the first window keeps that player's seat.

## Play hot-seat

1. Open Othello, enter a display name, choose **Hot-seat**, and create a session.
2. The same window submits both seats in turn. Black is the creator; White is Player 2.

## Tests

```bash
.venv/bin/pytest -q
```

Othello rules can also be tested with the server stopped:

```bash
.venv/bin/pytest tests/test_othello.py -q
```
