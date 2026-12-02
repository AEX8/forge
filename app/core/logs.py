import json
import logging
import sys
from contextvars import ContextVar
from datetime import datetime, timezone

# Set once per request by the request ID middleware. Every log line written
# while handling that request picks it up, without passing it around.
request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

# attributes every LogRecord has, so anything else was passed in with extra={...}
_STANDARD_ATTRS = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    """Formats each log record as one JSON object per line."""

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(
                timespec="milliseconds"
            ),
            "level": record.levelname.lower(),
            "logger": record.name,
            "msg": record.getMessage(),
        }

        request_id = request_id_var.get()
        if request_id:
            entry["request_id"] = request_id

        for key, value in vars(record).items():
            if key not in _STANDARD_ATTRS:
                entry[key] = value

        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)

        # default=str covers UUIDs and datetimes passed in extra
        return json.dumps(entry, default=str)


def configure_logging(level: str = "INFO"):
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())

    # uvicorn sets up its own plain text handlers, send them through ours instead
    for name in ("uvicorn", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers = []
        uvicorn_logger.propagate = True

    # our middleware writes the access log (and skips /metrics), so drop uvicorn's
    logging.getLogger("uvicorn.access").disabled = True
