"""Run the service: ``python -m app``.

uvicorn is started with ``log_config=None`` so its own loggers propagate to the
root logger configured in ``app.logging_config``; server errors therefore land in
the same log file as application events.
"""

import uvicorn

from app.logging_config import configure_logging
from app.settings import get_settings


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_file)
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        log_config=None,
        access_log=False,
    )


if __name__ == "__main__":
    main()
