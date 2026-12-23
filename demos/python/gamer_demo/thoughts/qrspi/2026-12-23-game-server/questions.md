# Clarifying Questions

## Project Type
greenfield

## Goal Summary

Build a local Python game server that runs several two-player, turn-based matches in parallel and serves its own HTML client. Version 1 ships Othello. The server validates every move and knows no game rules; those live in game modules.

## Existing Constraints

- Python 3.11 or newer, started with `python -m gamer` (`README.md:7`, `README.md:17`)
- Binds `127.0.0.1:8000`, one worker, sessions in memory only (`README.md:20`)
- Game rules must be testable with no server running (`SPEC.md:29`)
- No accounts or login (`SPEC.md:51`)
- No application code exists in this folder. `README.md` describes the intended result, not a current one.

## Questions

1. **Starting point**: `demos/python/gamer` already holds a game server with Othello. Should this project start fresh, use it as a reference, or copy it?
   - *Why it matters*: Decides whether there is a design to do at all.
   - *Default if unanswered*: Start fresh from `SPEC.md`.

2. **Transport and server stack**: FastAPI with HTTP polling, FastAPI with WebSockets, or plain `asyncio` with `websockets`?
   - *Why it matters*: Sets the message protocol, how a dropped player is detected, and how the server is tested.
   - *Default if unanswered*: FastAPI with polling, since `README.md:26` describes polling.

3. **Joining and hot-seat**: How do two players reach the same match, and can two people share one window?
   - *Why it matters*: Hot-seat means one client controls both seats, which changes how the server authorizes moves.
   - *Default if unanswered*: Lobby list of open sessions, plus hot-seat.

4. **Disconnects**: Is a dropped player's seat held, forfeited after a timeout, or is the session ended at once?
   - *Why it matters*: Holding a seat needs a stored credential and a presence signal. A timeout needs a server-side clock.
   - *Default if unanswered*: Hold the seat indefinitely. Only Leave ends the session.

5. **Process and next deliverable**: Design first, all phases with reviews, or straight to code?
   - *Why it matters*: Decides where work stops for review.
   - *Default if unanswered*: Questions, then Design, then stop.

## Resolved Without Asking

These open questions from `SPEC.md` were settled from existing documents:

- **Client tech**: plain HTML, CSS and JavaScript with no build step (`README.md:3`)
- **Message protocol**: follows from question 2; specified in `design.md`
