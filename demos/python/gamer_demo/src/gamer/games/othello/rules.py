"""Othello rules as pure functions over immutable state."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gamer.game import IllegalMove, Outcome

SIZE = 8
DIRECTIONS = ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1))
OPPONENT = {"black": "white", "white": "black"}

Cells = tuple[str | None, ...]  # 64 cells, row by row from the top


@dataclass(frozen=True)
class State:
    cells: Cells
    to_move: str | None  # None when the game is over
    last_move: tuple[int, int] | None = None  # (row, col)
    passed: str | None = None  # the seat whose turn was just skipped


def _flips(cells: Cells, seat: str, row: int, col: int) -> list[int]:
    """The cells that `seat` would flip by playing here; empty if illegal."""
    if cells[row * SIZE + col] is not None:
        return []
    flips: list[int] = []
    for d_row, d_col in DIRECTIONS:
        line: list[int] = []
        r, c = row + d_row, col + d_col
        while 0 <= r < SIZE and 0 <= c < SIZE and cells[r * SIZE + c] == OPPONENT[seat]:
            line.append(r * SIZE + c)
            r, c = r + d_row, c + d_col
        if line and 0 <= r < SIZE and 0 <= c < SIZE and cells[r * SIZE + c] == seat:
            flips.extend(line)
    return flips


def _legal_moves(cells: Cells, seat: str) -> list[tuple[int, int]]:
    """The legal moves for `seat`, ordered by row then column."""
    return [
        (row, col)
        for row in range(SIZE)
        for col in range(SIZE)
        if _flips(cells, seat, row, col)
    ]


def _counts(cells: Cells) -> dict[str, int]:
    return {seat: cells.count(seat) for seat in OPPONENT}


class Othello:
    id: str = "othello"
    name: str = "Othello"
    seats: tuple[str, ...] = ("black", "white")
    static_dir: Path = Path(__file__).parent / "static"

    def initial_state(self) -> State:
        cells: list[str | None] = [None] * (SIZE * SIZE)
        cells[3 * SIZE + 3] = cells[4 * SIZE + 4] = "white"  # d4, e5
        cells[3 * SIZE + 4] = cells[4 * SIZE + 3] = "black"  # e4, d5
        return State(cells=tuple(cells), to_move="black")

    def current_seat(self, state: State) -> str | None:
        return state.to_move

    def apply_move(self, state: State, seat: str, move: dict[str, Any]) -> State:
        if state.to_move is None:
            raise IllegalMove("The game is over.")
        if seat != state.to_move:
            raise IllegalMove(f"It is not {seat}'s turn.")
        row, col = move.get("row"), move.get("col")
        # type() rather than isinstance(): True and False are not coordinates.
        if type(row) is not int or type(col) is not int:
            raise IllegalMove("A move needs an integer row and col.")
        if not (0 <= row < SIZE and 0 <= col < SIZE):
            raise IllegalMove("That cell is off the board.")
        if state.cells[row * SIZE + col] is not None:
            raise IllegalMove("That cell is occupied.")
        flips = _flips(state.cells, seat, row, col)
        if not flips:
            raise IllegalMove("That move flips no discs.")

        cells = list(state.cells)
        for index in (row * SIZE + col, *flips):
            cells[index] = seat
        board = tuple(cells)

        opponent = OPPONENT[seat]
        passed = None
        if _legal_moves(board, opponent):
            to_move = opponent
        elif _legal_moves(board, seat):
            to_move, passed = seat, opponent
        else:
            to_move = None
        return State(cells=board, to_move=to_move, last_move=(row, col), passed=passed)

    def outcome(self, state: State) -> Outcome | None:
        if state.to_move is not None:
            return None
        counts = _counts(state.cells)
        if counts["black"] == counts["white"]:
            return Outcome(winner=None)
        return Outcome(winner=max(counts, key=counts.__getitem__))

    def view(self, state: State) -> dict[str, Any]:
        moves = [] if state.to_move is None else _legal_moves(state.cells, state.to_move)
        last = state.last_move
        return {
            "board": [
                list(state.cells[row * SIZE : (row + 1) * SIZE]) for row in range(SIZE)
            ],
            "counts": _counts(state.cells),
            "legal_moves": [{"row": row, "col": col} for row, col in moves],
            "last_move": None if last is None else {"row": last[0], "col": last[1]},
            "passed": state.passed,
        }
