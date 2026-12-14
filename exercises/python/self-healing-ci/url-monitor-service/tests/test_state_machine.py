import httpx
import pytest

from app.repositories.monitors import get_monitor
from app.schemas.monitors import MonitorStatus
from app.services.checker import process_monitor_check
from tests.test_checker import mock_transport, seed_monitor


async def run_checks(db_conn, monitor_id: int, status_code: int, times: int) -> None:
    async with httpx.AsyncClient(transport=mock_transport(status_code)) as client:
        for _ in range(times):
            monitor = await get_monitor(db_conn, monitor_id)
            assert monitor is not None
            await process_monitor_check(db_conn, client, monitor)


async def transition_pairs(db_conn, monitor_id: int) -> list[tuple[str, str]]:
    cursor = await db_conn.execute(
        "SELECT from_status, to_status FROM transitions WHERE monitor_id = ? ORDER BY id",
        (monitor_id,),
    )
    return [(row[0], row[1]) for row in await cursor.fetchall()]


@pytest.mark.anyio
@pytest.mark.parametrize("threshold", [1, 2, 3, 4, 5])
async def test_down_after_exactly_threshold_failures(db_conn, test_settings, threshold):
    monitor = await seed_monitor(
        db_conn, test_settings, status=MonitorStatus.UP.value, failure_threshold=threshold
    )
    await run_checks(db_conn, monitor["id"], 500, threshold)

    updated = await get_monitor(db_conn, monitor["id"])
    assert updated is not None
    assert updated["status"] == MonitorStatus.DOWN.value
    assert updated["consecutive_failures"] == threshold
    assert await transition_pairs(db_conn, monitor["id"]) == [("UP", "DOWN")]


@pytest.mark.anyio
@pytest.mark.parametrize("threshold", [2, 3, 4, 5])
async def test_not_down_one_failure_before_threshold(db_conn, test_settings, threshold):
    monitor = await seed_monitor(
        db_conn, test_settings, status=MonitorStatus.UP.value, failure_threshold=threshold
    )
    await run_checks(db_conn, monitor["id"], 500, threshold - 1)

    updated = await get_monitor(db_conn, monitor["id"])
    assert updated is not None
    assert updated["status"] == MonitorStatus.UP.value
    assert await transition_pairs(db_conn, monitor["id"]) == []


@pytest.mark.anyio
async def test_success_resets_failure_counter(db_conn, test_settings):
    monitor = await seed_monitor(
        db_conn, test_settings, status=MonitorStatus.UP.value, failure_threshold=3
    )
    await run_checks(db_conn, monitor["id"], 500, 2)
    await run_checks(db_conn, monitor["id"], 200, 1)
    await run_checks(db_conn, monitor["id"], 500, 2)

    updated = await get_monitor(db_conn, monitor["id"])
    assert updated is not None
    assert updated["status"] == MonitorStatus.UP.value
    assert updated["consecutive_failures"] == 2


@pytest.mark.anyio
async def test_down_monitor_failing_again_records_no_new_transition(db_conn, test_settings):
    monitor = await seed_monitor(
        db_conn, test_settings, status=MonitorStatus.UP.value, failure_threshold=2
    )
    await run_checks(db_conn, monitor["id"], 503, 6)

    assert await transition_pairs(db_conn, monitor["id"]) == [("UP", "DOWN")]


@pytest.mark.anyio
async def test_full_outage_cycle(db_conn, test_settings):
    monitor = await seed_monitor(db_conn, test_settings, failure_threshold=3)
    await run_checks(db_conn, monitor["id"], 200, 2)
    await run_checks(db_conn, monitor["id"], 503, 4)
    await run_checks(db_conn, monitor["id"], 200, 1)

    assert await transition_pairs(db_conn, monitor["id"]) == [
        ("UNKNOWN", "UP"),
        ("UP", "DOWN"),
        ("DOWN", "UP"),
    ]


@pytest.mark.anyio
async def test_recovery_requires_two_consecutive_successes(db_conn, test_settings):
    monitor = await seed_monitor(
        db_conn,
        test_settings,
        status=MonitorStatus.DOWN.value,
        consecutive_failures=3,
        failure_threshold=3,
    )
    await run_checks(db_conn, monitor["id"], 200, 1)

    updated = await get_monitor(db_conn, monitor["id"])
    assert updated is not None
    assert updated["status"] == MonitorStatus.DOWN.value

    await run_checks(db_conn, monitor["id"], 200, 1)
    updated = await get_monitor(db_conn, monitor["id"])
    assert updated is not None
    assert updated["status"] == MonitorStatus.UP.value
