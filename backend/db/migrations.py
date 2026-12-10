"""迁移：Alembic（异步引擎走 env.py 里的 run_sync 套路）。

2026-12-10 之前这里是我们自己的执行器：整个 .sql 文件一次喂给 psycopg
（simple 协议能吃多语句，包括 `$$ … $$` 的触发器块）。换成 asyncpg 之后这条路**断了**：
asyncpg 用 prepared statement，一条语句一次 prepare，喂两条就报
`cannot insert multiple commands into a prepared statement`。
所以现在的规矩是：**迁移里每个 op.execute() 只能有一条语句**——触发器函数和
`create trigger` 因此是两次 op.execute，不是一个大字符串。

调用方式也有讲究：Alembic 的 async env.py 内部要 `asyncio.run()`，
而 `upgrade()` 常常是在应用自己的事件循环里被调起来的（lifespan 的 AUTO_MIGRATE）——
直接调会撞 "asyncio.run() cannot be called from a running event loop"。
所以这里把它丢进线程：线程里没有事件循环，那次 asyncio.run 就合法了。

老规矩保留：**已经上库的迁移不许改**，要改就加一条编号更大的；
"模型和库长得不一样"由 tests/test_layers.py 用 autogenerate 的空 diff 钉住。
"""
from __future__ import annotations

from pathlib import Path

import anyio
from sqlalchemy import inspect as sa_inspect
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
ALEMBIC_DIR = BACKEND_DIR / "alembic"
INI_FILE = BACKEND_DIR / "alembic.ini"


class MigrationError(RuntimeError):
    pass


def config(dsn: str):
    """造一份 Alembic Config。

    DSN 走 cfg.attributes 而不是 ini 的 sqlalchemy.url：ini 会被 ConfigParser 做
    `%` 插值，密码里出现一个 % 就能把 URL 变成别的东西。
    """
    from alembic.config import Config

    if not ALEMBIC_DIR.is_dir():
        raise MigrationError(f"Alembic 目录不存在：{ALEMBIC_DIR}")
    cfg = Config(str(INI_FILE)) if INI_FILE.exists() else Config()
    cfg.set_main_option("script_location", str(ALEMBIC_DIR))
    cfg.attributes["dsn"] = dsn                    # env.py 优先读它
    return cfg


def script(dsn: str):
    from alembic.script import ScriptDirectory
    return ScriptDirectory.from_config(config(dsn))


def pending(dsn: str, here: str | None, to: str = "head") -> list[str]:
    """还没上的版本号，按执行顺序（旧→新）。只读文件，不碰库。

    先把"库里的版本号在迁移目录里找不到"翻成人话：直接丢给 `iterate_revisions` 会抛
    Alembic 自己的 UnknownRevision，而这里是在 lifespan 里被调的——抛出去等于
    **整个服务起不来，屏幕上只有一行 traceback**，可真实原因往往只是
    "你切了个不带这条迁移的分支"。（`to` 不校验，因为它可以是字面量 "head"。）
    """
    sc = script(dsn)
    if here is not None:
        try:
            sc.get_revision(here)
        except Exception as e:
            raise MigrationError(
                f"库当前版本 {here!r} 在 {ALEMBIC_DIR / 'versions'} 里找不到：{e}。"
                "如果是库里比代码新（回滚过分支），要把那条迁移文件也带回来，"
                "而不是去改已经上过库的历史。") from e
    if to == "head" and here == sc.get_current_head():
        return []
    try:
        revs = list(sc.iterate_revisions(to, here or "base"))
    except Exception as e:
        raise MigrationError(f"算不出要跑哪些迁移：{e}") from e
    return [r.revision for r in reversed(revs)]


async def current_revision(database) -> str | None:
    """库现在在哪一版。alembic_version 表不存在 = 全新库 → None。"""
    from backend.core.config import sqlalchemy_url

    dsn = getattr(database, "dsn", database)
    engine = create_async_engine(sqlalchemy_url(dsn), poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            has = await conn.run_sync(lambda c: sa_inspect(c).has_table("alembic_version"))
            if not has:
                return None
            return (await conn.execute(
                text("select version_num from alembic_version limit 1"))).scalar()
    finally:
        await engine.dispose()


def _upgrade_blocking(dsn: str, revision: str = "head") -> None:
    from alembic import command
    command.upgrade(config(dsn), revision)


async def upgrade(database, revision: str = "head") -> list[str]:
    """把库升到 `revision`（默认 head），返回本次真正会执行的版本号。

    `todo` 按**同一个目标**算，不是永远按 head 算——否则传了具体版本时，
    日志和 `AUTO_MIGRATE` 的返回值会报出一串根本没跑的号。
    """
    dsn = getattr(database, "dsn", database)
    here = await current_revision(dsn)
    todo = pending(dsn, here, revision)
    if not todo:
        return []
    await anyio.to_thread.run_sync(lambda: _upgrade_blocking(dsn, revision))
    return todo


def revisions() -> list[tuple[str, str]]:
    """给 cli / 运维看：(版本号, 标题)，从旧到新。"""
    sc = script("")
    out = [(r.revision, (r.doc or "").strip().splitlines()[0] if r.doc else "")
           for r in sc.walk_revisions()]
    return list(reversed(out))
