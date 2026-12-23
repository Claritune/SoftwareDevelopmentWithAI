"""Sessions: who may do what, and when.

Every method is synchronous. The server has one worker and its handlers never
await around a call here, so each call is atomic without locks.
"""

import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from gamer.game import Game, IllegalMove, Outcome

AWAY_AFTER_SECONDS = 10
HOTSEAT_SECOND_NAME = "Player 2"

Mode = Literal["versus", "hotseat"]
Status = Literal["waiting", "active", "finished", "abandoned"]


class SessionError(Exception):
    """A refused request. `code` is one of the codes in the API's error table."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class SeatGrant:
    session_id: str
    seat: str
    token: str


@dataclass
class _Player:
    seat: str
    name: str
    last_seen: float


@dataclass
class _Session:
    id: str
    game: Game
    mode: Mode
    status: Status
    game_state: Any
    players: list[_Player]
    version: int = 1
    outcome: Outcome | None = None
    # Each token and the seats it controls.
    tokens: dict[str, tuple[str, ...]] = field(default_factory=dict, repr=False)


class SessionStore:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._sessions: dict[str, _Session] = {}

    def create(self, game: Game, name: str, mode: Mode) -> SeatGrant:
        now = self._clock()
        first, second = game.seats
        players = [_Player(first, name, now)]
        if mode == "hotseat":
            players.append(_Player(second, HOTSEAT_SECOND_NAME, now))
        session = _Session(
            id=secrets.token_urlsafe(16),
            game=game,
            mode=mode,
            status="active" if mode == "hotseat" else "waiting",
            game_state=game.initial_state(),
            players=players,
        )
        self._sessions[session.id] = session
        return self._grant(session, tuple(player.seat for player in players))

    def waiting(self, game_id: str) -> list[dict[str, Any]]:
        """Sessions of this game that need a second player, oldest first."""
        return [
            {
                "session_id": session.id,
                "creator": session.players[0].name,
                "away": self._is_away(session.players[0]),
            }
            for session in self._sessions.values()
            if session.game.id == game_id and session.status == "waiting"
        ]

    def join(self, session_id: str, name: str) -> SeatGrant:
        session = self._find(session_id)
        self._require_not_over(session)
        if session.status == "active":
            raise SessionError("session_full", "This game already has two players.")

        seat = session.game.seats[1]
        session.players.append(_Player(seat, name, self._clock()))
        session.status = "active"
        session.version += 1
        return self._grant(session, (seat,))

    def state(self, session_id: str, token: str) -> dict[str, Any]:
        session = self._find(session_id)
        seats = self._authenticate(session, token)
        return self._describe(session, seats)

    def move(
        self, session_id: str, token: str, version: int, move: dict[str, Any]
    ) -> dict[str, Any]:
        # The order of these checks decides which error the client sees.
        session = self._find(session_id)
        seats = self._authenticate(session, token)
        self._require_not_over(session)
        if session.status == "waiting":
            raise SessionError("session_waiting", "Wait for a second player to join.")
        if version != session.version:
            raise SessionError("stale_version", "The game has changed since this move.")
        game = session.game
        seat = game.current_seat(session.game_state)
        if seat not in seats:
            raise SessionError("wrong_turn", "It is the other player's turn.")
        try:
            game_state = game.apply_move(session.game_state, seat, move)
        except IllegalMove as error:
            raise SessionError("illegal_move", str(error) or "Illegal move.") from error
        outcome = game.outcome(game_state)

        # Nothing is changed until every call into the game has succeeded.
        session.game_state = game_state
        session.outcome = outcome
        if outcome is not None:
            session.status = "finished"
        session.version += 1
        return self._describe(session, seats)

    def leave(self, session_id: str, token: str) -> dict[str, Any]:
        """End the session for everyone. Does nothing if it is already over."""
        session = self._find(session_id)
        seats = self._authenticate(session, token)
        if session.status in ("waiting", "active"):
            session.status = "abandoned"
            session.version += 1
        return self._describe(session, seats)

    def _find(self, session_id: str) -> _Session:
        session = self._sessions.get(session_id)
        if session is None:
            raise SessionError("session_not_found", "This session does not exist.")
        return session

    def _authenticate(self, session: _Session, token: str) -> tuple[str, ...]:
        """Return the seats this token controls, and mark them as seen."""
        seats = session.tokens.get(token)
        if seats is None:
            raise SessionError("bad_token", "You do not have a seat in this session.")
        now = self._clock()
        for player in session.players:
            if player.seat in seats:
                player.last_seen = now
        return seats

    def _require_not_over(self, session: _Session) -> None:
        if session.status in ("finished", "abandoned"):
            raise SessionError("session_over", "This game is over.")

    def _grant(self, session: _Session, seats: tuple[str, ...]) -> SeatGrant:
        token = secrets.token_urlsafe(32)
        session.tokens[token] = seats
        return SeatGrant(session_id=session.id, seat=seats[0], token=token)

    def _is_away(self, player: _Player) -> bool:
        return self._clock() - player.last_seen > AWAY_AFTER_SECONDS

    def _describe(self, session: _Session, seats: tuple[str, ...]) -> dict[str, Any]:
        game = session.game
        active = session.status == "active"
        outcome = session.outcome
        return {
            "session_id": session.id,
            "game_id": game.id,
            "mode": session.mode,
            "status": session.status,
            "version": session.version,
            "players": [
                {
                    "seat": player.seat,
                    "name": player.name,
                    "away": self._is_away(player),
                }
                for player in session.players
            ],
            "your_seats": list(seats),
            "current_seat": game.current_seat(session.game_state) if active else None,
            "outcome": None if outcome is None else {"winner": outcome.winner},
            "view": game.view(session.game_state),
        }
