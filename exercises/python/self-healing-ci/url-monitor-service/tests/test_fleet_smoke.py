"""Smoke test against the simulated fleet (scripts/fake_fleet.py)."""

import httpx
import pytest

from app.services.checker import check_url

FLEET_URL = "http://127.0.0.1:8900"



@pytest.mark.anyio
async def test_healthy_fleet_service_is_up():
    async with httpx.AsyncClient() as client:
        result = await check_url(client, f"{FLEET_URL}/payments-api/health", 3.0)
    assert result.success is True
    assert result.http_status == 200
