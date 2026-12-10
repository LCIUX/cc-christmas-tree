"""统计与配额窗口（SQLAlchemy + asyncpg）。

时间窗口的写法从手写 SQL 时代继承下来，只改了一处必须改的：
参数旁边的类型标注原来是 `%s::double precision`，asyncpg + SQLAlchemy 下 `:name::type`
会被冒号解析绊倒（实测 `syntax error at or near ":"`），所以一律写 `cast(:secs as …)`。
`interval '1 second'` 那个乘法是死写法，比 `make_interval(secs => …)` 稳：
后者在 prepared statement 下更容易挑参数类型的刺。
"""
from __future__ import annotations

from sqlalchemy import func, select, text

from backend.models.submission import SubmissionRow

_WINDOW = text("now() - (cast(:secs as double precision) * interval '1 second')")


async def stats(database) -> dict[str, int]:
    """各状态数量。today_new 按数据库服务器所在时区的"今天"算（date_trunc('day', now())）。"""
    stmt = select(
        func.count().filter(SubmissionRow.status == "approved").label("approved"),
        func.count().filter(SubmissionRow.status == "pending").label("pending"),
        func.count().filter(SubmissionRow.status == "rejected").label("rejected"),
        func.count().filter(SubmissionRow.created_at >= func.date_trunc("day", func.now())
                            ).label("today_new"),
        func.coalesce(func.max(SubmissionRow.id), 0).label("latest_id"),
    ).select_from(SubmissionRow)
    async with database.read() as session:
        row = (await session.execute(stmt)).one()._mapping
    return {k: int(v or 0) for k, v in row.items()}


async def count_window(database, *, ip: str | None, seconds: float) -> int:
    """滚动窗口内的提交数。ip=None 表示全站。"""
    stmt = select(func.count()).select_from(SubmissionRow).where(
        SubmissionRow.created_at > _WINDOW)
    if ip is not None:
        stmt = stmt.where(SubmissionRow.source_ip == ip)
    async with database.read() as session:
        return int((await session.execute(stmt, {"secs": float(seconds)})).scalar_one() or 0)


async def retry_after(database, *, ip: str | None, seconds: float) -> int:
    """还要等多久（秒）窗口里才会腾出一个位置 = 最早那条滑出窗口的时间。

    最坏情况正好等于窗口长度（一天），所以调用方给的 Retry-After 会是"到明天"，
    这是事实，不是吓唬人。查不到就返回窗口长度本身，宁长勿短。
    """
    sql = text("""
        select greatest(
                 0,
                 extract(epoch from (
                     min(created_at)
                     + (cast(:secs as double precision) * interval '1 second')
                     - now()))
               )::bigint as wait
        from submissions
        where created_at > now() - (cast(:secs as double precision) * interval '1 second')
          and (cast(:ip as inet) is null or source_ip = cast(:ip as inet))
    """)
    params = {"secs": float(seconds), "ip": ip}
    async with database.read() as session:
        wait = (await session.execute(sql, params)).scalar_one_or_none()
    wait = int(wait or 0)
    return wait if wait > 0 else int(seconds)
