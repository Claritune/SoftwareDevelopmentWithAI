import logging

import httpx
import pytest

from app.services.checker import process_monitor_check
from tests.test_checker import mock_transport, seed_monitor


@pytest.mark.anyio
async def test_request_is_access_logged_with_request_id(client, test_settings):
    resp = await client.get("/health", headers={"x-request-id": "req-abc123"})
    assert resp.headers["x-request-id"] == "req-abc123"

    for handler in logging.getLogger().handlers:
        handler.flush()
    log_text = open(test_settings.log_file, encoding="utf-8").read()
    assert "service_started" in log_text
    assert "request method=GET path=/health" in log_text
    assert "request_id=req-abc123" in log_text


@pytest.mark.anyio
async def test_check_and_transition_are_logged(db_conn, test_settings, caplog):
    monitor = await seed_monitor(db_conn, test_settings, failure_threshold=1)
    caplog.set_level(logging.INFO, logger="app.services.checker")

    async with httpx.AsyncClient(transport=mock_transport(503)) as client:
        await process_monitor_check(db_conn, client, monitor)

    messages = [r.getMessage() for r in caplog.records]
    assert any(m.startswith("check_completed") and "result=fail" in m for m in messages)
    assert any(
        m.startswith("status_transition") and "from=UNKNOWN to=DOWN" in m for m in messages
    )
