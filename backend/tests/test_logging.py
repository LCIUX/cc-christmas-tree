import logging
import re

from backend.core.logging_config import AccessFilter, ConsoleFormatter


def test_console_timestamp():
    record = logging.LogRecord("giftwall.dev", logging.WARNING, __file__, 0, "启动", (), None)
    record.created = 1700000000.123
    line = ConsoleFormatter().format(record)
    assert re.fullmatch(
        r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.123 [+-]\d{2}:\d{2} \[WARNING\] 启动",
        line,
    )


def test_access_log_hides_query_and_keeps_failed_checks():
    def access(path, status):
        record = logging.makeLogRecord({
            "name": "uvicorn.access",
            "args": ("127.0.0.1:0", "GET", path, "1.1", status),
        })
        return record.getMessage() if AccessFilter().filter(record) else None

    assert access("/api/healthz", 200) is None
    assert access("/api/healthz", 503) == "[请求] 503 GET /api/healthz (127.0.0.1)"
    assert access("/api/docs?key=secret", 200) == "[请求] 200 GET /api/docs (127.0.0.1)"
