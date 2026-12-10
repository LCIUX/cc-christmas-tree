"""测试里直接查库用的小工具（不走 HTTP 的那几条断言）。

为什么不让测试直接 import 驱动：驱动从 psycopg 换成了 asyncpg，
`psycopg.connect(dsn)` 那种写法会散落在十几个用例里，下次换驱动又是一轮全局搜索。
这里收一个口子：**只给同步调用**，内部用 asyncio.run 跑一条查询——
TestClient 的循环在别的线程，测试主线程这么用是安全的。

生产代码不许 import 这个模块（test_layers 会拦）。
"""
from __future__ import annotations

import asyncio

# 异步引擎只在 sqlalchemy.ext.asyncio 里，顶层包故意不导出（导了就得强依赖 greenlet）
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from backend.core.config import sqlalchemy_url


async def _fetch_all(dsn: str, sql: str, params: dict) -> list[tuple]:
    engine = create_async_engine(sqlalchemy_url(dsn), poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            return [tuple(r) for r in (await conn.execute(text(sql), params)).fetchall()]
    finally:
        await engine.dispose()


def query(dsn: str, sql: str, **params) -> list[tuple]:
    """`query(dsn, "select a from t where id = :i", i=1)` → [(值, …), …]"""
    return asyncio.run(_fetch_all(dsn, sql, params))


def query_one(dsn: str, sql: str, **params):
    rows = query(dsn, sql, **params)
    return rows[0] if rows else None
