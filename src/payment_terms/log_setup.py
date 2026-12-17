"""JSON logs, one object per line, tagged with the request ID.

Never log tokens, request bodies, supplier names, excerpts or connection strings.
Log exception types, not messages: a Postgres message can contain row values.
"""

import json
import logging
import sys
import traceback
from contextvars import ContextVar
from datetime import UTC, datetime

logger = logging.getLogger("payment_terms")
request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "message": record.getMessage(),
            "request_id": request_id_var.get(),
            **getattr(record, "fields", {}),
        }
        return json.dumps(entry)


def setup_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logger.handlers = [handler]
    logger.setLevel(level)
    logger.propagate = False
    # The pool logs failed connections with the server's message, host included.
    logging.getLogger("psycopg.pool").setLevel(logging.CRITICAL)


def log(level: int, message: str, **fields: object) -> None:
    logger.log(level, message, extra={"fields": fields})


def describe_error(exc: BaseException) -> dict[str, object]:
    """Enough to find the bug, without the exception's message."""
    frames = traceback.extract_tb(exc.__traceback__)[-5:]
    return {
        "error_type": type(exc).__name__,
        "sqlstate": getattr(exc, "sqlstate", None),
        "trace": [f"{f.filename}:{f.lineno} {f.name}" for f in frames],
    }
