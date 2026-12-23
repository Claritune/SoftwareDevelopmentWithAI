"""Endpoints, errors and static files, tested with the stub game."""

import ast
import inspect

import pytest
from fastapi.testclient import TestClient
from stub_game import Countdown

import gamer.app
from gamer.__main__ import main
from gamer.app import create_app
from gamer.games import GAMES

SESSIONS = "/api/games/countdown/sessions"


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def client(clock):
    with TestClient(create_app([Countdown()], clock)) as client:
        yield client


def auth(grant):
    return {"X-Player-Token": grant["token"]}


def create(client, name="Ann", mode="versus"):
    response = client.post(SESSIONS, json={"name": name, "mode": mode})
    assert response.status_code == 201, response.text
    return response.json()


def join(client, grant, name="Ben"):
    return client.post(f"/api/sessions/{grant['session_id']}/join", json={"name": name})


def get(client, grant):
    return client.get(f"/api/sessions/{grant['session_id']}", headers=auth(grant))


def move(client, grant, version, take=1):
    return client.post(
        f"/api/sessions/{grant['session_id']}/moves",
        json={"version": version, "move": {"take": take}},
        headers=auth(grant),
    )


def leave(client, grant):
    return client.post(
        f"/api/sessions/{grant['session_id']}/leave", headers=auth(grant)
    )


def assert_error(response, status, code):
    assert response.status_code == status, response.text
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message"}
    assert body["error"]["code"] == code
    assert body["error"]["message"]


@pytest.fixture
def versus(client):
    ann = create(client)
    ben = join(client, ann).json()
    return ann, ben


def test_default_app_offers_the_registered_games():
    with TestClient(create_app()) as client:
        assert client.get("/api/games").json() == [
            {"id": game.id, "name": game.name} for game in GAMES
        ]


def test_game_directory(client):
    assert client.get("/api/games").json() == [
        {"id": "countdown", "name": "Countdown"}
    ]


def test_lobby_lists_a_session_until_someone_joins(client, clock):
    ann = create(client)
    assert set(ann) == {"session_id", "seat", "token"}
    assert ann["seat"] == "first"
    entry = {"session_id": ann["session_id"], "creator": "Ann", "away": False}
    assert client.get(SESSIONS).json() == [entry]

    clock.now += 11
    assert client.get(SESSIONS).json() == [entry | {"away": True}]

    response = join(client, ann)
    assert response.status_code == 200
    ben = response.json()
    assert set(ben) == {"session_id", "seat", "token"}
    assert ben["seat"] == "second"
    assert client.get(SESSIONS).json() == []


def test_state(client, versus):
    ann, ben = versus
    response = get(client, ann)
    assert response.status_code == 200
    assert response.json() == {
        "session_id": ann["session_id"],
        "game_id": "countdown",
        "mode": "versus",
        "status": "active",
        "version": 2,
        "players": [
            {"seat": "first", "name": "Ann", "away": False},
            {"seat": "second", "name": "Ben", "away": False},
        ],
        "your_seats": ["first"],
        "current_seat": "first",
        "outcome": None,
        "view": {"remaining": 3},
    }
    assert ann["token"] not in get(client, ben).text
    assert ben["token"] not in response.text


def test_move_returns_the_new_state(client, versus):
    ann, ben = versus
    response = move(client, ann, version=2, take=2)
    assert response.status_code == 200
    state = response.json()
    assert state["version"] == 3
    assert state["current_seat"] == "second"
    assert state["view"] == {"remaining": 1}
    assert get(client, ben).json()["view"] == {"remaining": 1}


def test_leave_abandons_the_session(client, versus):
    ann, ben = versus
    state = leave(client, ann).json()
    assert state["status"] == "abandoned"
    assert state["current_seat"] is None
    assert state["outcome"] is None
    assert leave(client, ann).json() == state
    assert get(client, ben).json()["status"] == "abandoned"


def test_unknown_game(client):
    url = "/api/games/chess/sessions"
    assert_error(client.get(url), 404, "game_not_found")
    body = {"name": "Ann", "mode": "versus"}
    assert_error(client.post(url, json=body), 404, "game_not_found")


def test_unknown_session(client):
    grant = {"session_id": "nope", "token": "nope"}
    assert_error(get(client, grant), 404, "session_not_found")
    assert_error(join(client, grant), 404, "session_not_found")
    assert_error(move(client, grant, version=1), 404, "session_not_found")
    assert_error(leave(client, grant), 404, "session_not_found")


@pytest.mark.parametrize("headers", [{}, {"X-Player-Token": "wrong"}])
def test_missing_or_wrong_token(client, versus, headers):
    url = f"/api/sessions/{versus[0]['session_id']}"
    body = {"version": 2, "move": {"take": 1}}
    assert_error(client.get(url, headers=headers), 403, "bad_token")
    response = client.post(f"{url}/moves", json=body, headers=headers)
    assert_error(response, 403, "bad_token")
    assert_error(client.post(f"{url}/leave", headers=headers), 403, "bad_token")
    assert get(client, versus[0]).json()["version"] == 2


def test_token_of_another_session(client, versus):
    other = create(client, "Cat")
    stolen = {"session_id": versus[0]["session_id"], "token": other["token"]}
    assert_error(get(client, stolen), 403, "bad_token")


def test_move_before_the_second_player(client):
    ann = create(client)
    assert_error(move(client, ann, version=1), 409, "session_waiting")


def test_join_a_full_session(client, versus):
    assert_error(join(client, versus[0], "Cat"), 409, "session_full")


def test_move_or_join_after_the_end(client, versus):
    ann, _ = versus
    leave(client, ann)
    assert_error(move(client, ann, version=3), 409, "session_over")
    assert_error(join(client, ann, "Cat"), 409, "session_over")


@pytest.mark.parametrize(
    ("player", "version", "take", "status", "code"),
    [
        (0, 1, 1, 409, "stale_version"),
        (1, 1, 1, 409, "stale_version"),  # version is checked before turn
        (1, 2, 9, 409, "wrong_turn"),  # turn is checked before the rules
        (0, 2, 9, 422, "illegal_move"),
    ],
)
def test_rejected_move_changes_nothing(
    client, versus, player, version, take, status, code
):
    before = get(client, versus[0]).json()
    assert_error(move(client, versus[player], version, take), status, code)
    assert get(client, versus[0]).json() == before


@pytest.mark.parametrize("name", ["A", "x" * 24, "  " + "x" * 24 + "\t\n"])
def test_name_is_trimmed_then_measured(client, name):
    ann = create(client, name)
    assert get(client, ann).json()["players"][0]["name"] == name.strip()
    assert join(client, ann, name).status_code == 200
    assert get(client, ann).json()["players"][1]["name"] == name.strip()


@pytest.mark.parametrize("name", ["", "   ", "x" * 25, None, 7, True, ["Ann"]])
def test_bad_name(client, name):
    body = {"name": name, "mode": "versus"}
    assert_error(client.post(SESSIONS, json=body), 422, "invalid_request")
    assert client.get(SESSIONS).json() == []

    ann = create(client)
    assert_error(join(client, ann, name), 422, "invalid_request")
    assert get(client, ann).json()["status"] == "waiting"


@pytest.mark.parametrize(
    "body",
    [
        {"name": "Ann"},
        {"mode": "versus"},
        {"name": "Ann", "mode": "solo"},
        {"name": "Ann", "mode": "Hotseat"},
        {"name": "Ann", "mode": None},
        [],
    ],
)
def test_bad_create_body(client, body):
    assert_error(client.post(SESSIONS, json=body), 422, "invalid_request")
    assert client.get(SESSIONS).json() == []


@pytest.mark.parametrize(
    "body",
    [
        {"version": True, "move": {"take": 1}},
        {"version": "2", "move": {"take": 1}},
        {"version": 2.0, "move": {"take": 1}},
        {"version": None, "move": {"take": 1}},
        {"move": {"take": 1}},
        {"version": 2},
        {"version": 2, "move": None},
        {"version": 2, "move": [1]},
        {"version": 2, "move": "take"},
        {"version": 2, "move": 1},
    ],
)
def test_bad_move_body(client, versus, body):
    ann, _ = versus
    response = client.post(
        f"/api/sessions/{ann['session_id']}/moves", json=body, headers=auth(ann)
    )
    assert_error(response, 422, "invalid_request")
    assert get(client, ann).json()["version"] == 2


def test_true_is_not_version_one(client):
    ann = create(client, mode="hotseat")
    assert_error(move(client, ann, version=True), 422, "invalid_request")
    assert move(client, ann, version=1).status_code == 200


def test_move_contents_are_left_to_the_game(client, versus):
    ann, _ = versus
    response = client.post(
        f"/api/sessions/{ann['session_id']}/moves",
        json={"version": 2, "move": {}},
        headers=auth(ann),
    )
    assert_error(response, 422, "illegal_move")


@pytest.mark.parametrize(
    "content",
    [b"", b"{", b"null", b'"Ann"', b"\xff\xfe\xfa", b"[" * 100_000],
    ids=["empty", "truncated", "null", "string", "not-utf8", "deeply-nested"],
)
def test_unreadable_body(client, content):
    response = client.post(
        SESSIONS, content=content, headers={"Content-Type": "application/json"}
    )
    assert_error(response, 422, "invalid_request")


def test_unpaired_surrogate_in_a_name(client):
    response = client.post(
        SESSIONS,
        content=rb'{"name": "\ud800", "mode": "versus"}',
        headers={"Content-Type": "application/json"},
    )
    assert_error(response, 422, "invalid_request")
    assert client.get(SESSIONS).status_code == 200


@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("GET", "/api/"),
        ("GET", "/api/nope"),
        ("POST", "/api/nope"),
        ("GET", "/api/sessions"),
        ("GET", "/api/games/"),
        ("GET", "/api/sessions/abc/nope"),
    ],
)
def test_unknown_api_address(client, method, url):
    assert_error(client.request(method, url), 404, "invalid_request")


@pytest.mark.parametrize(
    ("method", "url", "allow"),
    [
        ("DELETE", "/api/games", "GET"),
        ("POST", "/api/games", "GET"),
        ("PUT", "/api/games/countdown/sessions", "GET, POST"),
        ("GET", "/api/sessions/abc/join", "POST"),
        ("GET", "/api/sessions/abc/moves", "POST"),
        ("POST", "/api/sessions/abc", "GET"),
        ("BREW", "/api/sessions/abc/leave", "POST"),
    ],
)
def test_wrong_method(client, method, url, allow):
    response = client.request(method, url)
    assert_error(response, 405, "invalid_request")
    assert response.headers["Allow"] == allow


def test_handlers_are_async_and_never_await():
    # An await between reading and changing a session would let requests mix.
    tree = ast.parse(inspect.getsource(gamer.app))
    handlers = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and any(
            ast.unparse(decorator).startswith("api.")
            for decorator in node.decorator_list
        )
    ]
    assert len(handlers) == 7
    for handler in handlers:
        assert isinstance(handler, ast.AsyncFunctionDef), handler.name
        assert not any(isinstance(node, ast.Await) for node in ast.walk(handler))


def test_shared_pages_are_served_at_the_root(tmp_path, monkeypatch):
    # A stand-in folder, so this does not depend on the real pages.
    (tmp_path / "index.html").write_text("<p>directory</p>")
    (tmp_path / "game.html").write_text("<p>game</p>")
    monkeypatch.setattr(gamer.app, "STATIC_DIR", tmp_path)
    with TestClient(create_app([Countdown()])) as client:
        assert client.get("/").text == "<p>directory</p>"
        assert client.get("/game.html?session=abc").text == "<p>game</p>"
        assert client.get("/nope.html").status_code == 404
        assert client.get("/api/games").status_code == 200


@pytest.mark.parametrize(
    ("argv", "host", "port"),
    [
        ([], "127.0.0.1", 8000),
        (["--host", "0.0.0.0", "--port", "9000"], "0.0.0.0", 9000),
    ],
)
def test_command_line(monkeypatch, argv, host, port):
    calls = []
    monkeypatch.setattr("uvicorn.run", lambda app, **options: calls.append(options))
    main(argv)
    assert calls == [{"host": host, "port": port, "workers": 1}]
