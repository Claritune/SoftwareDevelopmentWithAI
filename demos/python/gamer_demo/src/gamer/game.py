"""The interface between the server core and the games."""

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
