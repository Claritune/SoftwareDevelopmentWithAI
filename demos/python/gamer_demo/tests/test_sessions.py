"""Session lifecycle, tokens, versions and presence, tested with the stub game."""

import json

import pytest
from stub_game import Countdown

from gamer.game import Outcome
from gamer.sessions import SessionError, SessionStore

TAKE_1 = {"take": 1}
TAKE_2 = {"take": 2}
ILLEGAL = {"take": 3}


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class DrawnCountdown(Countdown):
    """Countdown, but emptying the pile is a draw."""

    def outcome(self, state):
        return None if state.remaining else Outcome(winner=None)


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def store(clock):
    return SessionStore(clock)


@pytest.fixture
def versus(store):
    """An active versus session: Ann is first, Ben is second."""
    ann = store.create(Countdown(), "Ann", "versus")
    ben = store.join(ann.session_id, "Ben")
    return ann, ben


@pytest.fixture
def hotseat(store):
    return store.create(Countdown(), "Ann", "hotseat")


def state_of(store, grant):
    return store.state(grant.session_id, grant.token)


def play(store, grant, move):
    """Play a move based on the current version."""
    version = state_of(store, grant)["version"]
    return store.move(grant.session_id, grant.token, version, move)


def finish(store, ann, ben):
    play(store, ann, TAKE_1)
    return play(store, ben, TAKE_2)


def assert_refused(code, action, *args):
    with pytest.raises(SessionError) as caught:
        action(*args)
    assert caught.value.code == code
    assert caught.value.message


def away_by_name(state):
    return {player["name"]: player["away"] for player in state["players"]}


# Lifecycle


def test_versus_starts_waiting(store):
    ann = store.create(Countdown(), "Ann", "versus")

    state = state_of(store, ann)
    version = state.pop("version")
    assert type(version) is int
    assert ann.seat == "first"
    assert state == {
        "session_id": ann.session_id,
        "game_id": "countdown",
        "mode": "versus",
        "status": "waiting",
        "players": [{"seat": "first", "name": "Ann", "away": False}],
        "your_seats": ["first"],
        "current_seat": None,
        "outcome": None,
        "view": {"remaining": 3},
    }


def test_joining_starts_the_game(store):
    ann = store.create(Countdown(), "Ann", "versus")
    before = state_of(store, ann)["version"]

    ben = store.join(ann.session_id, "Ben")

    assert (ben.session_id, ben.seat) == (ann.session_id, "second")
    assert ben.token != ann.token
    state = state_of(store, ben)
    assert state["status"] == "active"
    assert state["version"] == before + 1
    assert state["current_seat"] == "first"
    assert state["your_seats"] == ["second"]
    assert state["players"] == [
        {"seat": "first", "name": "Ann", "away": False},
        {"seat": "second", "name": "Ben", "away": False},
    ]
    assert state_of(store, ann)["your_seats"] == ["first"]


def test_versus_game_to_a_win(store, versus):
    ann, ben = versus
    before = state_of(store, ann)["version"]

    after_ann = play(store, ann, TAKE_1)
    assert after_ann["version"] == before + 1
    assert after_ann["current_seat"] == "second"
    assert after_ann["view"] == {"remaining": 2}
    assert after_ann["outcome"] is None

    after_ben = play(store, ben, TAKE_2)
    assert after_ben["version"] == before + 2
    assert after_ben["status"] == "finished"
    assert after_ben["current_seat"] is None
    assert after_ben["outcome"] == {"winner": "second"}
    assert state_of(store, ann)["outcome"] == {"winner": "second"}


def test_draw_has_an_outcome_without_a_winner(store):
    ann = store.create(DrawnCountdown(), "Ann", "hotseat")
    play(store, ann, TAKE_1)
    state = play(store, ann, TAKE_2)
    assert state["status"] == "finished"
    assert state["outcome"] == {"winner": None}


def test_hotseat_token_plays_both_seats(store, hotseat):
    state = state_of(store, hotseat)
    assert hotseat.seat == "first"
    assert state["mode"] == "hotseat"
    assert state["status"] == "active"
    assert state["your_seats"] == ["first", "second"]
    assert state["current_seat"] == "first"
    assert [(p["seat"], p["name"]) for p in state["players"]] == [
        ("first", "Ann"),
        ("second", "Player 2"),
    ]

    assert play(store, hotseat, TAKE_1)["current_seat"] == "second"
    assert play(store, hotseat, TAKE_2)["outcome"] == {"winner": "second"}


# Lobby


def test_lobby_lists_only_waiting_sessions_of_the_game(store):
    assert store.waiting("countdown") == []
    ann = store.create(Countdown(), "Ann", "versus")
    cat = store.create(Countdown(), "Cat", "versus")
    store.create(Countdown(), "Dan", "hotseat")

    ann_entry = {"session_id": ann.session_id, "creator": "Ann", "away": False}
    cat_entry = {"session_id": cat.session_id, "creator": "Cat", "away": False}
    assert store.waiting("countdown") == [ann_entry, cat_entry]
    assert store.waiting("other") == []

    store.join(ann.session_id, "Ben")
    assert store.waiting("countdown") == [cat_entry]

    store.leave(cat.session_id, cat.token)
    assert store.waiting("countdown") == []


# Leaving


def test_leaving_a_waiting_session_abandons_it(store):
    ann = store.create(Countdown(), "Ann", "versus")
    before = state_of(store, ann)["version"]
    state = store.leave(ann.session_id, ann.token)
    assert state["status"] == "abandoned"
    assert state["version"] == before + 1
    assert_refused("session_over", store.join, ann.session_id, "Ben")


@pytest.mark.parametrize("leaver", [0, 1])
def test_either_player_leaving_ends_the_game_for_both(store, versus, leaver):
    before = state_of(store, versus[0])["version"]
    left = store.leave(versus[leaver].session_id, versus[leaver].token)
    seen = state_of(store, versus[1 - leaver])
    for state in (left, seen):
        assert state["status"] == "abandoned"
        assert state["version"] == before + 1
        assert state["current_seat"] is None
        assert state["outcome"] is None


def test_leaving_twice_changes_nothing_more(store, versus):
    ann, ben = versus
    first = store.leave(ann.session_id, ann.token)
    assert store.leave(ann.session_id, ann.token) == first
    assert store.leave(ben.session_id, ben.token)["version"] == first["version"]


def test_leaving_a_finished_game_keeps_its_result(store, versus):
    ann, ben = versus
    finished = finish(store, ann, ben)
    assert finished["status"] == "finished"
    assert store.leave(ben.session_id, ben.token) == finished


# Refusals


def test_unknown_session(store, versus):
    ann, _ = versus
    assert_refused("session_not_found", store.join, "nope", "Ben")
    assert_refused("session_not_found", store.state, "nope", ann.token)
    assert_refused("session_not_found", store.move, "nope", ann.token, 1, TAKE_1)
    assert_refused("session_not_found", store.leave, "nope", ann.token)


@pytest.mark.parametrize("token", ["", "wrong", "café", None])
def test_bad_token(store, versus, token):
    ann, _ = versus
    before = state_of(store, ann)
    sid = ann.session_id
    assert_refused("bad_token", store.state, sid, token)
    assert_refused("bad_token", store.move, sid, token, before["version"], TAKE_1)
    assert_refused("bad_token", store.leave, sid, token)
    assert state_of(store, ann) == before


def test_token_of_another_session_is_refused(store, versus, hotseat):
    ann, _ = versus
    assert_refused("bad_token", store.state, ann.session_id, hotseat.token)
    assert_refused("bad_token", store.leave, ann.session_id, hotseat.token)


def test_joining_a_full_session(store, versus, hotseat):
    ann, _ = versus
    for grant in (ann, hotseat):
        before = state_of(store, grant)
        assert_refused("session_full", store.join, grant.session_id, "Eve")
        assert state_of(store, grant) == before


def test_joining_a_finished_session(store, versus):
    ann, ben = versus
    finish(store, ann, ben)
    assert_refused("session_over", store.join, ann.session_id, "Eve")


def test_move_while_waiting(store):
    ann = store.create(Countdown(), "Ann", "versus")
    before = state_of(store, ann)
    assert_refused(
        "session_waiting",
        store.move, ann.session_id, ann.token, before["version"], TAKE_1,
    )
    assert state_of(store, ann) == before


@pytest.mark.parametrize("ending", ["finished", "abandoned"])
def test_move_after_the_end(store, versus, ending):
    ann, ben = versus
    if ending == "finished":
        finish(store, ann, ben)
    else:
        store.leave(ben.session_id, ben.token)
    before = state_of(store, ann)
    assert before["status"] == ending
    assert_refused(
        "session_over",
        store.move, ann.session_id, ann.token, before["version"], TAKE_1,
    )
    assert state_of(store, ann) == before


@pytest.mark.parametrize("offset", [-1, 1])
def test_move_with_another_version(store, versus, offset):
    ann, _ = versus
    before = state_of(store, ann)
    assert_refused(
        "stale_version",
        store.move, ann.session_id, ann.token, before["version"] + offset, TAKE_1,
    )
    assert state_of(store, ann) == before


def test_hotseat_double_click_plays_one_move(store, hotseat):
    version = state_of(store, hotseat)["version"]
    sid, token = hotseat.session_id, hotseat.token
    after_first = store.move(sid, token, version, TAKE_1)
    assert_refused("stale_version", store.move, sid, token, version, TAKE_1)
    assert state_of(store, hotseat) == after_first


def test_move_out_of_turn(store, versus):
    _, ben = versus
    before = state_of(store, ben)
    assert_refused(
        "wrong_turn",
        store.move, ben.session_id, ben.token, before["version"], TAKE_1,
    )
    assert state_of(store, ben) == before


@pytest.mark.parametrize("move", [ILLEGAL, {}])
def test_illegal_move(store, versus, move):
    ann, _ = versus
    before = state_of(store, ann)
    assert_refused(
        "illegal_move",
        store.move, ann.session_id, ann.token, before["version"], move,
    )
    assert state_of(store, ann) == before
    assert play(store, ann, TAKE_1)["view"] == {"remaining": 2}


def test_move_checks_run_in_the_contract_order(store):
    """Start with every fault at once, then fix them one at a time."""
    ann = store.create(Countdown(), "Ann", "versus")
    sid = ann.session_id
    assert_refused("session_not_found", store.move, "nope", "wrong", -1, ILLEGAL)
    assert_refused("bad_token", store.move, sid, "wrong", -1, ILLEGAL)
    assert_refused("session_waiting", store.move, sid, ann.token, -1, ILLEGAL)

    ben = store.join(sid, "Ben")
    version = state_of(store, ben)["version"]
    assert_refused("stale_version", store.move, sid, ben.token, -1, ILLEGAL)
    assert_refused("wrong_turn", store.move, sid, ben.token, version, ILLEGAL)
    assert_refused("illegal_move", store.move, sid, ann.token, version, ILLEGAL)

    store.leave(sid, ann.token)
    assert_refused("bad_token", store.move, sid, "wrong", -1, ILLEGAL)
    assert_refused("session_over", store.move, sid, ben.token, -1, ILLEGAL)


# Presence


def test_away_after_ten_seconds_and_back_after_a_request(store, clock, versus):
    ann, ben = versus
    version = state_of(store, ann)["version"]

    clock.advance(10)
    assert away_by_name(state_of(store, ann)) == {"Ann": False, "Ben": False}
    clock.advance(0.1)
    assert away_by_name(state_of(store, ann)) == {"Ann": False, "Ben": True}

    assert away_by_name(state_of(store, ben)) == {"Ann": False, "Ben": False}
    state = state_of(store, ann)
    assert away_by_name(state) == {"Ann": False, "Ben": False}
    assert (state["version"], state["status"]) == (version, "active")


def test_refused_move_still_counts_as_presence(store, clock, versus):
    ann, ben = versus
    clock.advance(11)
    assert_refused("stale_version", store.move, ben.session_id, ben.token, -1, TAKE_1)
    assert away_by_name(state_of(store, ann))["Ben"] is False


def test_bad_token_does_not_count_as_presence(store, clock, versus):
    ann, _ = versus
    clock.advance(11)
    assert_refused("bad_token", store.state, ann.session_id, "wrong")
    assert away_by_name(state_of(store, ann))["Ben"] is True


def test_hotseat_request_marks_both_seats_as_seen(store, clock, hotseat):
    clock.advance(11)
    assert away_by_name(state_of(store, hotseat)) == {"Ann": False, "Player 2": False}


def test_lobby_marks_an_away_creator(store, clock):
    ann = store.create(Countdown(), "Ann", "versus")
    clock.advance(11)
    assert store.waiting("countdown")[0]["away"] is True
    state_of(store, ann)
    assert store.waiting("countdown")[0]["away"] is False


# Isolation and secrecy


def test_sessions_do_not_affect_each_other(store, versus):
    ann, ben = versus
    cat = store.create(Countdown(), "Cat", "versus")
    dan = store.join(cat.session_id, "Dan")
    assert cat.session_id != ann.session_id
    untouched = state_of(store, cat)

    finish(store, ann, ben)
    assert state_of(store, cat) == untouched

    play(store, cat, TAKE_2)
    assert play(store, dan, TAKE_1)["outcome"] == {"winner": "second"}
    assert state_of(store, ann)["view"] == {"remaining": 0}


def test_tokens_never_appear_in_output(store):
    ann = store.create(Countdown(), "Ann", "versus")
    outputs = [store.waiting("countdown"), state_of(store, ann)]
    ben = store.join(ann.session_id, "Ben")
    solo = store.create(Countdown(), "Cat", "hotseat")
    outputs += [state_of(store, grant) for grant in (ann, ben, solo)]
    outputs.append(play(store, ann, TAKE_1))
    outputs.append(store.leave(ben.session_id, ben.token))
    outputs.append(store.waiting("countdown"))

    text = json.dumps(outputs)
    assert ann.session_id in text
    for grant in (ann, ben, solo):
        assert grant.token not in text
