"""图片对象的表操作。

`touch` / `release` 收的是 **conn**，因为它们必须和 submissions 的写语句在同一个事务里；
`status_of_sha1` / `orphan_hashes` 收的是 db（独立只读往返）。
这个区分不是洁癖：如果把 upsert 单独开一条连接，插库失败时引用计数已经涨了，
磁盘上就会出现"没人认领但也删不掉"的对象。
"""
from __future__ import annotations

from typing import Any

from backend.db.base import pool_of


async def touch(conn, sha1: str, total_bytes: int) -> None:
    """一条新记录引用了这个哈希 → 计数 +1（首次出现则建对象行）。"""
    await conn.execute(
        """insert into media_objects (sha1, bytes, refcount)
           values (%s, %s, 1)
           on conflict (sha1) do update
              set refcount = media_objects.refcount + 1,
                  bytes = excluded.bytes""",
        (sha1, total_bytes),
    )


async def release(conn, sha1: str) -> bool:
    """少一条记录引用它。返回 True = 真的没人用了，可以删磁盘文件。

    除了看 refcount，还要再确认 submissions 里确实没有行还指着它——
    引用计数会因为历史脏数据对不上，宁可多查一次也别把还有人在用的图删掉。
    """
    await conn.execute(
        "update media_objects set refcount = greatest(0, refcount - 1) where sha1 = %s",
        (sha1,),
    )
    cur = await conn.execute(
        """delete from media_objects
           where sha1 = %s
             and refcount <= 0
             and not exists (select 1 from submissions s where s.image_sha1 = %s)
           returning sha1""",
        (sha1, sha1),
    )
    return await cur.fetchone() is not None


async def status_of_sha1(database, sha1: str) -> str | None:
    """这张图对外可见吗：'approved' / 'pending' / 'rejected' / None（库里没有）。

    同一个哈希理论上只该有一条活跃记录（库里有个部分唯一索引兜着）；
    万一历史数据里 approved 和 pending 并存，按 approved 优先。
    """
    async with pool_of(database).connection() as conn:
        cur = await conn.execute(
            """select status from submissions
               where image_sha1 = %s
               order by (status = 'approved') desc, id desc
               limit 1""",
            (sha1,),
        )
        row: dict[str, Any] | None = await cur.fetchone()
    return row["status"] if row else None


async def orphan_hashes(database, limit: int = 500) -> list[str]:
    """media_objects 里挂着、但已经没有任何提交在用的哈希。

    v1 只查询，不自动删磁盘——"删别人上传过的东西"这种事要有一个能先看清单
    再决定下一步的入口（backend.cli gc），不该藏在请求路径里。
    """
    async with pool_of(database).connection() as conn:
        cur = await conn.execute(
            """select m.sha1 from media_objects m
               where m.refcount <= 0
                  or not exists (select 1 from submissions s where s.image_sha1 = m.sha1)
               order by m.created_at
               limit %s""",
            (limit,),
        )
        rows = await cur.fetchall()
    return [r["sha1"] for r in rows]
