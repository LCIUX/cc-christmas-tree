"""读 `.env` 文件——只提供函数，不偷偷加载。

规矩是这样的：**进程配置的唯一来源是环境变量**。systemd / docker / `main.py` 注入子进程，
走的都是这条路，`core/config.py` 也只认 `os.environ`。这个模块是给"人坐在终端前"的
那两种入口准备的（`backend.cli` 和 alembic 的 `env.py`）：它们得能把文件里的键并进环境，
否则第一件要做的事就是教人 `set -a; . backend/.env`——那不是开发体验，是仪式。

三条边界，都是被坑教出来的：

* **已存在的环境变量赢**。容器里 `Environment=` 写的东西不能被仓库里一份 .env 悄悄改掉。
* 解析规则刻意极简（`key=value`，`#` 开头跳过，值两侧成对引号剥掉），不做变量插值、
  不支持多行值：这个文件是给运维看的，越像"一眼读得懂"越好。
* 文件不存在不是错误，返回 0；没配库的真正后果留给 `config`/`db` 去明确拒绝。
"""
from __future__ import annotations

import os
from pathlib import Path


def parse(path: Path | str) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return out
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            out[key] = value
    return out


def load_into_environ(path: Path | str) -> int:
    """把文件里的键并进 os.environ，返回实际补上的个数（已有的键不动）。"""
    n = 0
    for key, value in parse(path).items():
        if key not in os.environ:
            os.environ[key] = value
            n += 1
    return n
