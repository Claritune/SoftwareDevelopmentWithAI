"""A game the core has never heard of, played over HTTP with no core change."""

import pytest
from fastapi.testclient import TestClient
from stub_game import Countdown

from gamer.app import create_app


@pytest.fixture
def client():
    with TestClient(create_app([Countdown()])) as client:
        yield client


class Seat:
    def __init__(self, client, grant):
        self.client = client
        self.url = f"/api/sessions/{grant['session_id']}"
        self.headers = {"X-Player-Token": grant["token"]}

    def state(self):
        response = self.client.get(self.url, headers=self.headers)
        assert response.status_code == 200, response.text
        return response.json()

    def take(self, count):
        response = self.client.post(
            f"{self.url}/moves",
            json={"version": self.state()["version"], "move": {"take": count}},
            headers=self.headers,
        )
        assert response.status_code == 200, response.text
        return response.json()


def create(client, mode):
    response = client.post(
        "/api/games/countdown/sessions", json={"name": "Ann", "mode": mode}
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_full_versus_game(client):
    ann_grant = create(client, "versus")
    [waiting] = client.get("/api/games/countdown/sessions").json()
    joined = client.post(
        f"/api/sessions/{waiting['session_id']}/join", json={"name": "Ben"}
    )
    assert joined.status_code == 200, joined.text
    ann, ben = Seat(client, ann_grant), Seat(client, joined.json())

    assert ann.take(1)["view"] == {"remaining": 2}
    final = ben.take(2)

    assert final["status"] == "finished"
    assert final["outcome"] == {"winner": "second"}
    assert final["current_seat"] is None
    assert final["view"] == {"remaining": 0}
    assert ann.state()["outcome"] == {"winner": "second"}


def test_full_hotseat_game(client):
    both = Seat(client, create(client, "hotseat"))
    assert both.state()["your_seats"] == ["first", "second"]

    for expected_next in ("second", "first"):
        assert both.take(1)["current_seat"] == expected_next
    final = both.take(1)

    assert final["status"] == "finished"
    assert final["outcome"] == {"winner": "first"}


def test_game_files_are_served_under_its_id(client):
    response = client.get("/games/countdown/view.js")
    assert response.status_code == 200
    assert response.content == (Countdown.static_dir / "view.js").read_bytes()
    assert "javascript" in response.headers["Content-Type"]
