"""Load monitors from a JSON seed file at startup.

The seed file is a JSON array of objects with the same fields as
``POST /api/v1/monitors``. Loading is idempotent: an entry whose URL already
exists in the database is left untouched, so restarting the service never
duplicates monitors or overwrites changes made through the API.
"""

import json
import logging
from pathlib import Path

import aiosqlite
from pydantic import ValidationError

from app.repositories import monitors as monitor_repo
from app.schemas.monitors import MonitorCreate
from app.settings import Settings

logger = logging.getLogger(__name__)


async def load_seed_file(conn: aiosqlite.Connection, path: str, settings: Settings) -> int:
    """Create monitors listed in ``path``; return how many were created."""
    seed_path = Path(path)
    if not seed_path.exists():
        logger.warning("seed_file_missing path=%s", path)
        return 0

    entries = json.loads(seed_path.read_text(encoding="utf-8"))
    logger.info("seed_load_started path=%s entries=%d", path, len(entries))

    created = 0
    existing = 0
    invalid = 0
    for index, entry in enumerate(entries):
        try:
            data = MonitorCreate.model_validate(entry)
        except ValidationError as exc:
            invalid += 1
            logger.warning(
                "seed_entry_invalid index=%d url=%r errors=%d first_error=%r",
                index,
                entry.get("url"),
                exc.error_count(),
                exc.errors()[0]["msg"],
            )
            break
        try:
            row = await monitor_repo.create_monitor(conn, data, settings)
        except aiosqlite.IntegrityError:
            existing += 1
            logger.debug("seed_entry_exists index=%d url=%s", index, data.url)
            continue
        created += 1
        logger.info(
            "seed_monitor_created monitor_id=%d name=%r url=%s interval_s=%d",
            row["id"],
            row["display_name"],
            row["url"],
            row["check_interval_seconds"],
        )

    logger.info(
        "seed_load_finished path=%s entries=%d created=%d existing=%d invalid=%d",
        path,
        len(entries),
        created,
        existing,
        invalid,
    )
    return created
