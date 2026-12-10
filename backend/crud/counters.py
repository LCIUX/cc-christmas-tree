"""统计与配额窗口。

用 `(%s::double precision * interval '1 second')` 而不是 `make_interval(secs => %s)`：
后者对参数类型的推断在 prepared statement 下更容易挑刺，前者是死写法，
读起来也直白——"这么多秒的间隔"。
"""
from __future__ import annotations

from backend.db.base import pool_of


async def stats(database) -> dict[str, int]:
    """各状态数量。today_new 按数据库服务器所在时区的"今天"算（date_trunc('day', now())）。"""
    async with pool_of(database).connection() as conn:
        cur = await conn.execute(
            """select
                 count(*) filter (where status = 'approved') as approved,
                 count(*) filter (where status = 'pending')   as pending,
                 count(*) filter (where status = 'rejected')  as rejected,
                 count(*) filter (where created_at >= date_trunc('day', now())) as today_new,
                 coalesce(max(id), 0) as latest_id
               from submissions"""
        )
        row = await cur.fetchone()
    return {k: int(v or 0) for k, v in row.items()}


async def count_window(database, *, ip: str | None, seconds: float) -> int:
    """滚动窗口内的提交数。ip=None 表示全站。"""
    async with pool_of(database).connection() as conn:
        cur = await conn.execute(
            """select count(*) as n
               from submissions
               where created_at > now() - (%s::double precision * interval '1 second')
                 and (%s::inet is null or source_ip = %s::inet)""",
            (float(seconds), ip, ip),
        )
        row = await cur.fetchone()
    return int(row["n"] or 0)


async def retry_after(database, *, ip: str | None, seconds: float) -> int:
    """还要等多久（秒）窗口里才会腾出一个位置 = 最早那条滑出窗口的时间。

    最坏情况正好等于窗口长度（一天），所以调用方给的 Retry-After 会是"到明天"，
    这是事实，不是吓唬人。查不到就返回窗口长度本身，宁长勿短。
    """
    async with pool_of(database).connection() as conn:
        cur = await conn.execute(
            """select greatest(
                        0,
                        extract(epoch from (
                            min(created_at)
                            + (%s::double precision * interval '1 second')
                            - now()))
                      )::bigint as wait
               from submissions
               where created_at > now() - (%s::double precision * interval '1 second')
                 and (%s::inet is null or source_ip = %s::inet)""",
            (float(seconds), float(seconds), ip, ip),
        )
        row = await cur.fetchone()
    wait = int(row["wait"] or 0)
    return wait if wait > 0 else int(seconds)
