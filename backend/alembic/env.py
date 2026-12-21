"""Alembic 运行环境（异步）。

DSN 的来源按优先级：
  1. `config.attributes["dsn"]` —— backend/db/migrations.py 调进来时给的就是这个；
  2. 环境变量 `DATABASE_URL` —— 你在命令行手敲 `python -m alembic -c backend/alembic.ini …` 时走这条；
  3. `backend/.env` —— 命令行手敲时环境里通常什么都没有，那就和 `backend.cli` 同一个规矩：
     读文件，但**已有的环境变量赢**（容器里 Environment= 才是权威）；
  4. ini 里的 `sqlalchemy.url` —— 故意留空，不把带密码的连接串写进会进仓库的文件。

异步这一套是 SQLAlchemy 官方模板的写法：`async_engine` → `connection.run_sync(do_run_migrations)`。
`upgrade()` 那一侧（backend/db/migrations.py）会把整个调用丢进线程执行，
因为这里要 `asyncio.run()`，而应用自己的事件循环已经在跑了——同一条线程里嵌套必炸。
"""
from __future__ import annotations

import asyncio
import os
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

# 让 "backend.xxx" 无论从哪儿被调用都导得到（alembic 的 env 不是包内模块）
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.core.config import sqlalchemy_url          # noqa: E402
from backend.core.envfile import load_into_environ      # noqa: E402
from backend.models import Base                         # noqa: E402  导入即注册所有表映射

BACKEND_DIR = Path(__file__).resolve().parents[1]
ENV_FILE = BACKEND_DIR / ".env"

config = context.config

# 应用内迁移沿用调用方的日志配置，仅独立运行 Alembic 时读取 ini。
if ("dsn" not in config.attributes and config.config_file_name is not None
        and os.environ.get("ALEMBIC_NO_LOGGING") != "1"):
    try:
        # disable_existing_loggers 必须显式给 False：Python 的 fileConfig 默认是 True，
        # 而 AUTO_MIGRATE=1 时这段是在**应用进程里**跑的——不写这一句，启动跑完迁移后
        # uvicorn.access 和 giftwall.api 会被整片禁用，日志看起来"莫名其妙就没了"
        # （实测过：本地 dev 只剩 dev 代理自己打的那几行）。
        fileConfig(config.config_file_name, disable_existing_loggers=False)
    except Exception:
        pass          # 从代码里调用时 ini 可能只是路径，日志配置失败不该拦住迁移

target_metadata = Base.metadata


def dsn() -> str:
    value = config.attributes.get("dsn") or os.environ.get("DATABASE_URL")
    if not value:
        load_into_environ(ENV_FILE)          # 命令行手敲 alembic 时就靠它
        value = os.environ.get("DATABASE_URL")
    value = str(value or config.get_main_option("sqlalchemy.url") or "").strip()
    if not value:
        raise RuntimeError(
            "Alembic 拿不到 DATABASE_URL：设环境变量、写进 backend/.env，"
            "或由 backend.db.migrations 传入")
    return value


def configure(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,             # autogenerate 要能看出 Integer→BigInteger 这类变更
        compare_server_default=True,
        version_table="alembic_version",
        render_as_batch=False,         # PG 的 ALTER 不需要 batch 模式
    )


def do_run_migrations(connection: Connection) -> None:
    configure(connection)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    engine = create_async_engine(sqlalchemy_url(dsn()), poolclass=pool.NullPool)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(do_run_migrations)
    finally:
        await engine.dispose()


def run_migrations_offline() -> None:
    context.configure(url=sqlalchemy_url(dsn()), target_metadata=target_metadata,
                      literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_async_migrations())
