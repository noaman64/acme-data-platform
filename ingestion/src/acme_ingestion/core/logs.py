"""Logs as JSON, one line per event, so they can be searched by field."""

import json
import logging
import sys
from datetime import UTC, datetime
from typing import TextIO

# Everything Python puts on a log record itself. Anything else was added by us.
_BUILT_IN = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, object] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "message": record.getMessage(),
        }
        entry.update({k: v for k, v in vars(record).items() if k not in _BUILT_IN})
        if record.exc_info:
            entry["error"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


def set_up_logging(level: int = logging.INFO, stream: TextIO | None = None) -> None:
    """Send our logs to one place. Add fields with: log.info("...", extra={"rows": 5})."""
    handler = logging.StreamHandler(stream or sys.stderr)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("acme_ingestion")
    logger.handlers = [handler]
    logger.setLevel(level)
    logger.propagate = False
