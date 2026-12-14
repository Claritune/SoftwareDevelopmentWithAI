import pytest

TOTAL = 7

CASES = [
    (1, 0),
    (2, 0),
    (3, 1),
    (5, 5),
    (7, 0),
    (10, 3),
    (2, 6),
    (3, 3),
    (4, 2),
    (1, 6),
    (50, 0),
    (6, 1),
]


@pytest.fixture
async def seeded_ids(client) -> list[int]:
    ids = []
    for i in range(TOTAL):
        resp = await client.post("/api/v1/monitors", json={"url": f"https://svc-{i}.example.com"})
        assert resp.status_code == 201
        ids.append(resp.json()["id"])
    return ids


@pytest.mark.anyio
@pytest.mark.parametrize(("limit", "offset"), CASES)
async def test_list_monitors_page(client, seeded_ids, limit, offset):
    resp = await client.get("/api/v1/monitors", params={"limit": limit, "offset": offset})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == TOTAL
    assert data["limit"] == limit
    assert data["offset"] == offset
    assert [item["id"] for item in data["items"]] == seeded_ids[offset : offset + limit]


@pytest.mark.anyio
@pytest.mark.parametrize(("limit", "offset"), [(0, 0), (201, 0), (10, -1)])
async def test_list_monitors_rejects_bad_pagination(client, limit, offset):
    resp = await client.get("/api/v1/monitors", params={"limit": limit, "offset": offset})
    assert resp.status_code == 422
    assert resp.json()["error"] == "VALIDATION_ERROR"
