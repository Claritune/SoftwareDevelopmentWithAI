import asyncio
import random

import httpx
import pytest

from app.services.checker import check_url
from tests.test_checker import mock_transport

SUCCESS_CODES = [200, 201, 202, 204, 301, 302, 303, 304, 307, 308]
FAILURE_CODES = [400, 401, 403, 404, 409, 410, 429, 500, 502, 503, 504]


@pytest.mark.anyio
@pytest.mark.parametrize("status_code", SUCCESS_CODES)
async def test_status_below_400_is_success(status_code):
    async with httpx.AsyncClient(transport=mock_transport(status_code)) as client:
        result = await check_url(client, "https://example.com/health", 5.0)
    assert result.success is True
    assert result.http_status == status_code
    assert result.error_message is None


@pytest.mark.anyio
@pytest.mark.parametrize("status_code", FAILURE_CODES)
async def test_status_400_and_above_is_failure(status_code):
    async with httpx.AsyncClient(transport=mock_transport(status_code)) as client:
        result = await check_url(client, "https://example.com/health", 5.0)
    assert result.success is False
    assert result.http_status == status_code
    assert result.error_message == f"HTTP {status_code}"


@pytest.mark.anyio
async def test_connection_error_is_failure_without_status():
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(refuse)) as client:
        result = await check_url(client, "https://example.com/health", 5.0)
    assert result.success is False
    assert result.http_status is None
    assert "connection refused" in result.error_message


@pytest.mark.anyio
async def test_probe_records_latency():
    async def realistic_backend(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(random.uniform(0.0, 0.02))
        return httpx.Response(200)

    async with httpx.AsyncClient(transport=httpx.MockTransport(realistic_backend)) as client:
        result = await check_url(client, "https://example.com/health", 5.0)
    assert isinstance(result.response_time_ms, int)
    # Health endpoints must answer within the 15 ms latency budget.
    assert result.response_time_ms < 15
