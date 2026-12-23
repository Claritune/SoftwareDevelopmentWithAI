"""A tiny game for testing the server core without Othello."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gamer.game import IllegalMove, Outcome


@dataclass(frozen=True)
class CountdownState:
    remaining: int
    to_move: str


class Countdown:
    """Take 1 or 2 from a pile of 3. Whoever takes the last one wins."""

    id: str = "countdown"
    name: str = "Countdown"
    seats: tuple[str, ...] = ("first", "second")
    static_dir: Path = Path(__file__).parent / "stub_static"

    def initial_state(self) -> CountdownState:
        return CountdownState(remaining=3, to_move="first")

    def current_seat(self, state: CountdownState) -> str | None:
        return state.to_move if state.remaining else None

    def apply_move(
        self, state: CountdownState, seat: str, move: dict[str, Any]
    ) -> CountdownState:
        if seat != self.current_seat(state):
            raise IllegalMove(f"It is not {seat}'s turn.")
        take = move.get("take")
        if type(take) is not int or take not in (1, 2):
            raise IllegalMove("Take 1 or 2.")
        if take > state.remaining:
            raise IllegalMove(f"Only {state.remaining} left.")
        other = "second" if seat == "first" else "first"
        return CountdownState(remaining=state.remaining - take, to_move=other)

    def outcome(self, state: CountdownState) -> Outcome | None:
        if state.remaining:
            return None
        # The turn has already passed on, so the winner is the other seat.
        return Outcome(winner="second" if state.to_move == "first" else "first")

    def view(self, state: CountdownState) -> dict[str, Any]:
        return {"remaining": state.remaining}
