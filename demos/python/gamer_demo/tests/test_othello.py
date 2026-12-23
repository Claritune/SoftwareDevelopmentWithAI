"""Othello rules, tested with no server."""

import copy
from dataclasses import FrozenInstanceError

import pytest

from gamer.game import IllegalMove, Outcome
from gamer.games.othello.rules import Othello, State

game = Othello()


def at(cell):
    """Turn a cell such as "e6" (column e, row 6) into a move."""
    return {"row": int(cell[1]) - 1, "col": "abcdefgh".index(cell[0])}


def play(cells):
    state = game.initial_state()
    for cell in cells.split():
        state = game.apply_move(state, game.current_seat(state), at(cell))
    return state


def legal(state):
    return game.view(state)["legal_moves"]


def as_moves(cells):
    """The moves for some cells, ordered by row then column."""
    return sorted((at(c) for c in cells.split()), key=lambda m: (m["row"], m["col"]))


def test_start_position():
    state = game.initial_state()
    view = game.view(state)
    expected = [[None] * 8 for _ in range(8)]
    for cell, seat in (("d4", "white"), ("e5", "white"), ("e4", "black"), ("d5", "black")):
        expected[at(cell)["row"]][at(cell)["col"]] = seat
    assert view == {
        "board": expected,
        "counts": {"black": 2, "white": 2},
        "legal_moves": as_moves("d3 c4 f5 e6"),
        "last_move": None,
        "passed": None,
    }
    assert game.current_seat(state) == "black"
    assert game.outcome(state) is None


def count_sequences(state, depth):
    if depth == 0:
        return 1
    seat = game.current_seat(state)
    return sum(
        count_sequences(game.apply_move(state, seat, move), depth - 1)
        for move in legal(state)
    )


@pytest.mark.parametrize(
    "depth, expected", [(1, 4), (2, 12), (3, 56), (4, 244), (5, 1396), (6, 8200)]
)
def test_move_sequence_counts(depth, expected):
    assert count_sequences(game.initial_state(), depth) == expected


def test_move_flips_and_passes_turn():
    state = play("d3")
    view = game.view(state)
    assert view["counts"] == {"black": 4, "white": 1}
    assert view["board"][3][3] == "black"  # d4 was flipped
    assert view["last_move"] == at("d3")
    assert view["passed"] is None
    assert game.current_seat(state) == "white"


def test_early_finish():
    state = play("e6 f4 e3 f6 g5 d6 e7 f5 c5")
    view = game.view(state)
    assert view["counts"] == {"black": 13, "white": 0}
    assert view["legal_moves"] == []
    assert view["passed"] is None
    assert game.current_seat(state) is None
    assert game.outcome(state) == Outcome(winner="black")


def test_pass():
    state = play("e6 f6 c4 e7 e8 d8 g7 f8")
    assert game.view(state)["passed"] == "black"
    assert game.current_seat(state) == "white"
    assert game.outcome(state) is None
    assert legal(state)

    with pytest.raises(IllegalMove):
        game.apply_move(state, "black", legal(state)[0])

    state = game.apply_move(state, "white", legal(state)[0])
    assert game.view(state)["passed"] is None


def test_whole_game_taking_the_first_legal_move():
    state = game.initial_state()
    moves = 0
    passes = []
    while (seat := game.current_seat(state)) is not None:
        state = game.apply_move(state, seat, legal(state)[0])
        moves += 1
        if game.view(state)["passed"] is not None:
            passes.append(game.view(state)["passed"])
    assert moves == 60
    assert game.view(state)["counts"] == {"black": 19, "white": 45}
    assert passes == ["black"] * 4
    assert game.outcome(state) == Outcome(winner="white")


def test_draw():
    full = State(cells=("black",) * 32 + ("white",) * 32, to_move=None)
    assert game.current_seat(full) is None
    assert game.outcome(full) == Outcome(winner=None)


@pytest.mark.parametrize(
    "move",
    [
        {},
        {"row": 2},
        {"col": 3},
        {"row": "2", "col": 3},
        {"row": 2.0, "col": 3},
        {"row": 2, "col": None},
        {"row": True, "col": 3},
        {"row": -1, "col": 3},
        {"row": 8, "col": 3},
        {"row": 2, "col": -1},
        {"row": 2, "col": 8},
        at("d4"),  # occupied by the opponent
        at("e4"),  # occupied by the mover
        at("a1"),  # flips nothing
    ],
)
def test_illegal_moves_are_rejected_and_change_nothing(move):
    state = game.initial_state()
    before = copy.deepcopy(state)
    with pytest.raises(IllegalMove):
        game.apply_move(state, "black", move)
    assert state == before


def test_wrong_seat_is_rejected():
    with pytest.raises(IllegalMove):
        game.apply_move(game.initial_state(), "white", at("d3"))


def test_no_move_after_the_game_is_over():
    state = play("e6 f4 e3 f6 g5 d6 e7 f5 c5")
    for seat in game.seats:
        with pytest.raises(IllegalMove):
            game.apply_move(state, seat, at("a1"))


def test_state_is_immutable():
    state = game.initial_state()
    before = copy.deepcopy(state)
    game.apply_move(state, "black", at("d3"))
    assert state == before
    with pytest.raises(FrozenInstanceError):
        state.to_move = "white"
    with pytest.raises(TypeError):
        state.cells[0] = "black"


def test_changing_a_view_does_not_change_the_state():
    state = game.initial_state()
    view = game.view(state)
    view["board"][0][0] = "black"
    view["legal_moves"].clear()
    assert game.view(state)["board"][0][0] is None
    assert len(legal(state)) == 4
