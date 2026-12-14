import logging
import time

import aiosqlite
import httpx

from app.repositories.checks import insert_check
from app.repositories.transitions import insert_transition
from app.schemas.checks import CheckResult
from app.schemas.monitors import MonitorRow, MonitorStatus
from app.util.time import utc_now

logger = logging.getLogger(__name__)


async def probe_url(client: httpx.AsyncClient, url: str, timeout: float) -> CheckResult:
    start = time.perf_counter()
    try:
        resp = await client.get(url, timeout=timeout)
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        success = 200 <= resp.status_code < 300
        return CheckResult(
            success=success,
            http_status=resp.status_code,
            response_time_ms=elapsed_ms,
            error_message=None if success else f"HTTP {resp.status_code}",
        )
    except httpx.TimeoutException:
        elapsed_ms = (time.perf_counter() - start) * 1000
        return CheckResult(
            success=False,
            http_status=None,
            response_time_ms=elapsed_ms,
            error_message="Request timed out",
        )
    except httpx.RequestError as exc:
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        return CheckResult(
            success=False,
            http_status=None,
            response_time_ms=elapsed_ms,
            error_message=str(exc) or type(exc).__name__,
        )


async def update_monitor_after_check(
    conn: aiosqlite.Connection,
    monitor_id: int,
    status: str,
    consecutive_failures: int,
    checked_at: str,
) -> None:
    await conn.execute(
        """UPDATE monitors SET status = ?, consecutive_failures = ?,
           last_checked_at = ?, updated_at = ? WHERE id = ?""",
        (status, consecutive_failures, checked_at, utc_now(), monitor_id),
    )
    await conn.commit()


async def process_monitor_check(
    conn: aiosqlite.Connection,
    client: httpx.AsyncClient,
    monitor: MonitorRow,
) -> None:
    result = await probe_url(client, monitor["url"], float(monitor["timeout_seconds"]))
    check_id = await insert_check(conn, monitor["id"], result)

    status = monitor["status"]
    consecutive = monitor["consecutive_failures"]
    threshold = monitor["failure_threshold"]
    new_status = status
    checked_at = utc_now()

    if result.success:
        consecutive = 0
        if status != MonitorStatus.UP.value:
            new_status = MonitorStatus.UP.value
            await insert_transition(conn, monitor["id"], status, new_status, check_id)
    else:
        consecutive += 1
        if consecutive > threshold and status in (
            MonitorStatus.UP.value,
            MonitorStatus.UNKNOWN.value,
        ):
            new_status = MonitorStatus.DOWN.value
            await insert_transition(conn, monitor["id"], status, new_status, check_id)

    await update_monitor_after_check(conn, monitor["id"], new_status, consecutive, checked_at)

    logger.log(
        logging.INFO if result.success else logging.WARNING,
        "check_completed monitor_id=%d check_id=%d url=%s result=%s http_status=%s "
        "latency_ms=%d consecutive_failures=%d/%d error=%r",
        monitor["id"],
        check_id,
        monitor["url"],
        "ok" if result.success else "fail",
        result.http_status,
        result.response_time_ms,
        consecutive,
        threshold,
        result.error_message,
    )
    if new_status != status:
        logger.log(
            logging.ERROR if new_status == MonitorStatus.DOWN.value else logging.INFO,
            "status_transition monitor_id=%d name=%r url=%s from=%s to=%s check_id=%d",
            monitor["id"],
            monitor["display_name"],
            monitor["url"],
            status,
            new_status,
            check_id,
        )
