"""开发启动器、CLI 和 Uvicorn 共用的控制台格式。"""
from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

SERVER_CONFIG = Path(__file__).with_name("uvicorn.json")


def timestamp(created: float | None = None) -> str:
    local = datetime.now() if created is None else datetime.fromtimestamp(created)
    stamp = local.astimezone().isoformat(sep=" ", timespec="milliseconds")
    return f"{stamp[:-6]} {stamp[-6:]}"


class ConsoleFormatter(logging.Formatter):
    def __init__(self):
        super().__init__("%(asctime)s [%(levelname)s] %(message)s")

    def formatTime(self, record, datefmt=None):
        return timestamp(record.created)


def configure_console() -> None:
    console = logging.StreamHandler()
    console.setFormatter(ConsoleFormatter())
    logging.basicConfig(level=logging.WARNING, handlers=[console])
    logging.getLogger("giftwall").setLevel(logging.INFO)


class AccessFilter(logging.Filter):
    """Uvicorn 的访问记录包含客户端、方法、完整路径、HTTP 版本和状态码。"""

    def filter(self, record):
        if record.name != "uvicorn.access" or not isinstance(record.args, tuple) or len(record.args) != 5:
            return True
        client, method, target, _, status = record.args
        path = target.partition("?")[0]
        if path == "/api/healthz" and 200 <= status < 300:
            return False
        record.msg = "[请求] %s %s %s (%s)"
        record.args = (status, method, path, client.removesuffix(":0"))
        return True
