import asyncio
import contextlib
import logging
import time
from datetime import datetime, timezone

import aiosqlite
import httpx

from app.repositories.monitors import get_monitors_due_for_check
from app.schemas.monitors import MonitorRow
from app.services.checker import process_monitor_check
from app.settings import Settings

logger = logging.getLogger(__name__)


async def safe_check(
    conn: aiosqlite.Connection,
    client: httpx.AsyncClient,
    monitor: MonitorRow,
) -> None:
    try:
        await process_monitor_check(conn, client, monitor)
    except Exception:
        logger.exception(
            "check_crashed monitor_id=%s url=%s", monitor["id"], monitor["url"]
        )


async def run_cycle(
    conn: aiosqlite.Connection,
    client: httpx.AsyncClient,
    settings: Settings,
) -> None:
    now = datetime.now(timezone.utc)
    due = await get_monitors_due_for_check(conn, now)
    if not due:
        return
    started = time.perf_counter()
    logger.debug("cycle_started due=%d", len(due))
    async with asyncio.TaskGroup() as tg:
        for monitor in due:
            tg.create_task(safe_check(conn, client, monitor))
    logger.info(
        "cycle_finished checked=%d duration_ms=%d",
        len(due),
        int((time.perf_counter() - started) * 1000),
    )


async def scheduler_loop(
    conn: aiosqlite.Connection,
    client: httpx.AsyncClient,
    settings: Settings,
) -> None:
    while True:
        try:
            await run_cycle(conn, client, settings)
        except Exception:
            logger.exception("cycle_crashed")
        await asyncio.sleep(settings.coordinator_tick_seconds)


async def start_scheduler(
    conn: aiosqlite.Connection,
    client: httpx.AsyncClient,
    settings: Settings,
) -> asyncio.Task:
    logger.info("scheduler_started tick_s=%d", settings.coordinator_tick_seconds)
    return asyncio.create_task(scheduler_loop(conn, client, settings))


async def stop_scheduler(task: asyncio.Task) -> None:
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    logger.info("scheduler_stopped")
