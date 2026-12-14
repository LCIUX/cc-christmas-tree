"""media_objects 的表操作（SQLAlchemy）。

`touch` / `release` 收的是 **session**，因为它们必须和 submissions 的写语句在同一个事务里；
`status_of_sha1` / `orphan_hashes` 收的是 db（独立只读往返）。
这个区分不是洁癖：把 upsert 单独开一条连接，插库失败时引用计数已经涨了，
磁盘上就会出现"没人认领但也删不掉"的对象。
"""
from __future__ import annotations

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.media import MediaObjectRow
from backend.models.submission import SubmissionRow


async def touch(session: AsyncSession, sha1: str, total_bytes: int) -> None:
    """一条新记录引用了这个哈希 → 计数 +1（首次出现则建对象行）。"""
    stmt = pg_insert(MediaObjectRow).values(sha1=sha1, bytes=total_bytes, refcount=1)
    await session.execute(stmt.on_conflict_do_update(
        index_elements=[MediaObjectRow.sha1],
        set_={"refcount": MediaObjectRow.refcount + 1,
              "bytes": stmt.excluded.bytes}))


async def lock_hash(session: AsyncSession, sha1: str) -> None:
    """同图的落盘、提交和清理共用事务锁。跨进程有效，提交或回滚自动释放。"""
    key = int.from_bytes(bytes.fromhex(sha1[:16]), "big", signed=True)
    await session.execute(select(func.pg_advisory_xact_lock(key)))


async def release(session: AsyncSession, sha1: str) -> None:
    # 留下零引用行直到文件清理成功。删除中断时，gc 仍能发现它。
    await session.execute(
        update(MediaObjectRow)
        .where(MediaObjectRow.sha1 == sha1)
        .values(refcount=func.greatest(0, MediaObjectRow.refcount - 1)))


def _has_references():
    return (select(SubmissionRow.id)
            .where(SubmissionRow.image_sha1 == MediaObjectRow.sha1)
            .correlate(MediaObjectRow)
            .exists())


async def claim_orphan(session: AsyncSession, sha1: str) -> bool:
    """取得锁后重查所有状态的提交，包括已下架但可恢复的图片。"""
    await lock_hash(session, sha1)
    result = await session.execute(
        delete(MediaObjectRow)
        .where(MediaObjectRow.sha1 == sha1, ~_has_references())
        .returning(MediaObjectRow.sha1))
    return result.first() is not None


async def status_of_sha1(database, sha1: str) -> str | None:
    """这张图对外可见吗：'approved' / 'pending' / 'rejected' / None（库里没有）。

    同一个哈希理论上只该有一条活跃记录（库里有个部分唯一索引兜着）；
    万一历史数据里 approved 和 pending 并存，按 approved 优先。
    """
    async with database.read() as session:
        return (await session.execute(
            select(SubmissionRow.status)
            .where(SubmissionRow.image_sha1 == sha1)
            .order_by(desc_approved(), SubmissionRow.id.desc())
            .limit(1)
        )).scalar_one_or_none()


def desc_approved():
    """ORDER BY (status='approved') DESC —— PG 能直接按布尔排序，false < true。"""
    return (SubmissionRow.status == "approved").desc()


async def orphan_hashes(database, limit: int = 500) -> list[str]:
    """media_objects 里挂着、但已经没有任何提交在用的哈希。

    引用计数只用于统计，是否能清理由真实引用决定。
    """
    async with database.read() as session:
        rows = (await session.execute(
            select(MediaObjectRow.sha1)
            .where(~_has_references())
            .order_by(MediaObjectRow.created_at)
            .limit(limit)
        )).all()
    return [r[0] for r in rows]
