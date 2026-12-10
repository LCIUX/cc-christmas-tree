"""连接池封装。

`Database` 是 app 生命周期里唯一的池；
业务层拿到的都是它，不许自己 new 连接——那样连接数就没法收敛了。
"""
from __future__ import annotations

from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from backend.core.config import Settings
from backend.db import migrations


class Database:
    def __init__(self, dsn: str, *, min_size: int = 1, max_size: int = 8,
                 timeout: int = 10, open_immediately: bool = False):
        if not dsn:
            raise RuntimeError("DATABASE_URL 为空，建不了连接池"
                               "（参照 backend/.env.example）")
        self.dsn = dsn
        self.timeout = timeout
        self.pool = AsyncConnectionPool(
            conninfo=dsn,
            min_size=min_size,
            max_size=max_size,
            timeout=timeout,
            max_idle=60,
            open=False,
            check=AsyncConnectionPool.check_connection,
            # 统一 dict_row：crud 层于是可以假设"拿到的行就是 dict"
            kwargs={"row_factory": dict_row},
        )
        if open_immediately:
            raise RuntimeError("请用 await db.open()，别在构造函数里等")

    @classmethod
    def from_settings(cls, s: Settings) -> "Database":
        return cls(s.database_url, min_size=s.pool_min_size,
                   max_size=s.pool_max_size, timeout=s.pool_timeout)

    async def open(self) -> None:
        # wait=False：库短暂不可用时进程也要起得来，healthz 会老实报 db=false，
        # 比容器反复 crash 重启好查。
        await self.pool.open(wait=False)

    async def close(self) -> None:
        # 注意：异步池的 close() 没有 wait 参数（同步池才有），
        # 传了会 TypeError: got an unexpected keyword argument 'wait'。
        # 想给它一点时间收尾就用 timeout（秒）。
        try:
            await self.pool.close(timeout=5.0)
        except TypeError:                      # 老版本 psycopg_pool 不认 timeout
            await self.pool.close()

    def connection(self, timeout: float | None = None):
        return self.pool.connection(timeout=timeout or self.timeout)

    async def migrate(self) -> list[str]:
        return await migrations.apply(self.pool)

    async def ping(self) -> bool:
        try:
            async with self.pool.connection(timeout=2) as conn:
                cur = await conn.execute("select 1 as ok")
                row: dict[str, Any] | None = await cur.fetchone()
            return bool(row and row["ok"] == 1)
        except Exception:
            return False

    async def server_version(self) -> str | None:
        try:
            async with self.pool.connection(timeout=2) as conn:
                cur = await conn.execute("show server_version")
                row = await cur.fetchone()
            return str(list(row.values())[0]) if row else None
        except Exception:
            return None


def pool_of(database: "Database | AsyncConnectionPool") -> AsyncConnectionPool:
    """crud 层统一入口：传 Database 或裸池都认。"""
    return getattr(database, "pool", database)
