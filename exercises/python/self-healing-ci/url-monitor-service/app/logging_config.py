"""Process-wide logging setup.

Format (one record per line, tracebacks follow on the next lines):

    2026-12-14T09:30:01.123Z INFO  app.services.checker check_completed monitor_id=4 ...

The message part is an event name followed by key=value pairs, so the log can be
filtered with grep/awk as well as read by people.
"""

import logging
import sys
import time
from pathlib import Path

_HANDLER_MARKER = "_url_monitor_handler"

LOG_FORMAT = "%(asctime)s.%(msecs)03dZ %(levelname)-5s %(name)s %(message)s"
DATE_FORMAT = "%Y-%m-%dT%H:%M:%S"


class _UtcFormatter(logging.Formatter):
    converter = time.gmtime


def configure_logging(level: str, log_file: str | None) -> None:
    """Attach stderr (and optional file) handlers to the root logger.

    Safe to call more than once: handlers installed by an earlier call are replaced,
    so tests that create several apps do not duplicate output.
    """
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, _HANDLER_MARKER, False):
            root.removeHandler(handler)
            handler.close()

    formatter = _UtcFormatter(LOG_FORMAT, DATE_FORMAT)
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stderr)]
    if log_file:
        path = Path(log_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(path, encoding="utf-8"))

    for handler in handlers:
        handler.setFormatter(formatter)
        setattr(handler, _HANDLER_MARKER, True)
        root.addHandler(handler)

    root.setLevel(level.upper())
    # httpx logs every outbound request at INFO; the checker already logs each probe.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("aiosqlite").setLevel(logging.WARNING)
