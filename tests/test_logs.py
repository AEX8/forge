import json
import logging

from app.core.logs import JsonFormatter, request_id_var


def _format(record: logging.LogRecord) -> dict:
    return json.loads(JsonFormatter().format(record))


def _record(msg: str = "hello", level: int = logging.INFO, **extra) -> logging.LogRecord:
    record = logging.makeLogRecord(
        {"name": "forge.test", "levelno": level, "levelname": logging.getLevelName(level),
         "msg": msg}
    )
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_log_line_is_json_with_base_fields():
    entry = _format(_record("something happened"))

    assert entry["msg"] == "something happened"
    assert entry["level"] == "info"
    assert entry["logger"] == "forge.test"
    assert "ts" in entry


def test_extra_fields_are_included():
    entry = _format(_record(status=200, route="/health"))

    assert entry["status"] == 200
    assert entry["route"] == "/health"


def test_request_id_is_added_when_set():
    token = request_id_var.set("abc-123")
    try:
        entry = _format(_record())
    finally:
        request_id_var.reset(token)

    assert entry["request_id"] == "abc-123"


def test_request_id_is_left_out_when_not_set():
    entry = _format(_record())

    assert "request_id" not in entry


def test_exception_is_included():
    try:
        raise ValueError("boom")
    except ValueError:
        import sys
        record = _record("failed", level=logging.ERROR)
        record.exc_info = sys.exc_info()

    entry = _format(record)

    assert entry["level"] == "error"
    assert "ValueError: boom" in entry["exc"]
