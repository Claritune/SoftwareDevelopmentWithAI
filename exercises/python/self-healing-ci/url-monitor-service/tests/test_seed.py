import json

import pytest

from app.repositories.monitors import list_monitors
from app.seed import load_seed_file

ENTRIES = [
    {"url": "https://a.example.com/health", "display_name": "A", "tags": ["prod"]},
    {"url": "https://b.example.com/health", "check_interval_seconds": 15},
    {"url": "https://c.example.com/health", "enabled": False},
]


@pytest.fixture
def seed_path(tmp_path):
    path = tmp_path / "seed.json"
    path.write_text(json.dumps(ENTRIES))
    return path


@pytest.mark.anyio
async def test_seed_creates_monitors(db_conn, test_settings, seed_path):
    created = await load_seed_file(db_conn, str(seed_path), test_settings)
    assert created == 3

    rows, total = await list_monitors(db_conn, 50, 0)
    assert total == 3
    by_url = {row["url"]: row for row in rows}
    assert by_url["https://a.example.com/health"]["display_name"] == "A"
    assert by_url["https://a.example.com/health"]["tags"] == ["prod"]
    assert by_url["https://b.example.com/health"]["check_interval_seconds"] == 15
    assert by_url["https://c.example.com/health"]["enabled"] == 0


@pytest.mark.anyio
async def test_seed_is_idempotent(db_conn, test_settings, seed_path):
    await load_seed_file(db_conn, str(seed_path), test_settings)
    created_again = await load_seed_file(db_conn, str(seed_path), test_settings)
    assert created_again == 0

    _, total = await list_monitors(db_conn, 50, 0)
    assert total == 3


@pytest.mark.anyio
async def test_missing_seed_file_is_not_fatal(db_conn, test_settings, tmp_path):
    created = await load_seed_file(db_conn, str(tmp_path / "nope.json"), test_settings)
    assert created == 0


@pytest.mark.anyio
async def test_app_loads_seed_on_startup(test_settings, seed_path, monkeypatch):
    import httpx
    from httpx import ASGITransport

    from app.main import create_app
    from app.settings import get_settings

    monkeypatch.setenv("DATABASE_PATH", test_settings.database_path)
    monkeypatch.setenv("LOG_FILE", test_settings.log_file)
    monkeypatch.setenv("SEED_FILE", str(seed_path))
    get_settings.cache_clear()
    app = create_app()
    try:
        async with app.router.lifespan_context(app):
            transport = ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
                resp = await c.get("/api/v1/monitors")
    finally:
        get_settings.cache_clear()
    assert resp.json()["total"] == 3
