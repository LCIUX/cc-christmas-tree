"""引擎与会话封装（SQLAlchemy 2.0 + asyncpg）。

`Database` 是 app 生命周期里唯一的引擎；业务层拿到的都是它，不许自己 new 连接——
那样连接数就没法收敛了（这条和换驱动之前一样）。

三个刻意保留的行为：

1. **open() 不真连库**。异步池时代就是"库短暂不可用进程也要起得来"，healthz 老实报
   db=false，比容器反复 crash 重启好查。asyncpg 是首次 execute 才 connect，正好同义。
2. **max_overflow=0**：POOL_MAX_SIZE 就是硬上限。多个 uvicorn worker 时总连接数
   = worker 数 × POOL_MAX_SIZE，必须小于 PG 的 max_connections——这句从 psycopg 池时代
   就写在 README，换驱动不能把它弄丢。
3. **expire_on_commit=False**：crud 在事务里把 ORM 行转成 Submission 视图之前，
   会话可能已经提交过一次（_log、media.touch）。默认的 expire 会让那次转换触发
   "惰性刷新"，而那时可能已经不在事务里 → DetachedInstanceError / MissingGreenlet。
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from backend.core.config import Settings, sqlalchemy_url
from backend.db import migrations


class Database:
    def __init__(self, dsn: str, *, min_size: int = 1, max_size: int = 8,
                 timeout: int = 10, open_immediately: bool = False):
        if not dsn:
            raise RuntimeError("DATABASE_URL 为空，建不了引擎（参照 backend/.env.example）")
        if open_immediately:
            raise RuntimeError("Database 构造里不许连库，用 await db.open()")
        self.dsn = dsn
        self.url = sqlalchemy_url(dsn)
        self.timeout = timeout
        self.engine = create_async_engine(
            self.url,
            pool_size=max_size,
            max_overflow=0,
            pool_timeout=timeout,
            pool_recycle=1800,
            pool_pre_ping=True,        # 网络抖一下不至于把一条死连接交给下一个请求
            connect_args={"timeout": timeout},
            echo=False,
        )
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False,
                                           autoflush=False, class_=AsyncSession)

    @classmethod
    def from_settings(cls, s: Settings) -> "Database":
        return cls(s.database_url, min_size=s.pool_min_size,
                   max_size=s.pool_max_size, timeout=s.pool_timeout)

    @classmethod
    def for_tests(cls, dsn: str) -> "Database":
        """一次性引擎（无池）：跑迁移脚本 / 建库探活用，别拿它当业务连接。"""
        engine = create_async_engine(sqlalchemy_url(dsn), poolclass=NullPool,
                                     connect_args={"timeout": 10})
        return cls.__from_engine__(engine, dsn)

    @classmethod
    def __from_engine__(cls, engine, dsn: str) -> "Database":
        self = cls.__new__(cls)
        self.dsn = dsn
        self.url = sqlalchemy_url(dsn)
        self.timeout = 10
        self.engine = engine
        self.sessions = async_sessionmaker(engine, expire_on_commit=False,
                                           autoflush=False, class_=AsyncSession)
        return self

    async def open(self) -> None:
        """什么都不做，只是把"可以开始用了"这件事显式化（和 lifespan 的读法一致）。"""
        return None

    async def close(self) -> None:
        await self.engine.dispose()

    @asynccontextmanager
    async def transaction(self):
        """写路径：出去时提交，中途任何异常整体回滚。

        crud 里凡是"两条以上写语句必须同生共死"的地方都得用它——
        比如插 submissions 和 media_objects.touch 不在一个事务里，
        插库失败时引用计数已经涨了，磁盘上就留下没人认领又删不掉的对象。
        """
        async with self.sessions() as session:
            async with session.begin():
                yield session

    @asynccontextmanager
    async def read(self):
        """只读路径：不开显式事务，省一次 round trip 的事务标记。"""
        async with self.sessions() as session:
            yield session

    async def migrate(self) -> list[str]:
        return await migrations.upgrade(self)

    async def ping(self) -> bool:
        try:
            async with self.engine.connect() as conn:
                return (await conn.execute(text("select 1"))).scalar_one() == 1
        except Exception:
            return False

    async def server_version(self) -> str | None:
        try:
            async with self.engine.connect() as conn:
                return str((await conn.execute(text("show server_version"))).scalar_one())
        except Exception:
            return None

    async def scalar(self, statement: Any, params: dict | None = None):
        """给 healthz / 统计这类"一句话读一个值"的地方用，免得每处都开 session。"""
        async with self.read() as session:
            return (await session.execute(statement, params or {})).scalar_one()


def engine_of(database: "Database | Any") -> Any:
    """crud 层统一入口：传 Database 或裸 engine 都认（测试里有直接塞 engine 的地方）。"""
    return getattr(database, "engine", database)
