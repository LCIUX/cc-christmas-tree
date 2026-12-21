"""submissions 表的读写（SQLAlchemy ORM + asyncpg）。

这一层是整个后端**唯一**碰 SQLAlchemy 实体的地方，对外一律返回 `Submission` 视图
（models/submission.py）。两条规矩从手写 SQL 时代就在那儿，换驱动之后更要守住：

* 公开视图的列集合里**永远不要**加 source_ip / user_agent / reject_reason——
  这里没取，schema 层再漏也漏不出去；
* 状态迁移要写的审核动作名必须在 MODERATION_ACTIONS 里，别指望库的 check 约束替你发现
  （'unpublish' 那次就是这么变成 500 的）。
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import Select, case, func, select
# 三个 DML 构造函数一律带 sql_ 前缀：这一层的函数就叫 insert / set_status / delete，
# 同名导入会被模块自己的定义盖掉（delete(SubmissionRow) 调到 delete(database, id) 上，
# 报的是 "TypeError: delete() missing 1 required positional argument: 'submission_id'"，
# 看着像测试的锅）。test_layers 有一条 ast 守卫盯着这种重名。
from sqlalchemy import delete as sql_delete
from sqlalchemy import insert as sql_insert
from sqlalchemy import update as sql_update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core import errors
from backend.crud import media
from backend.db.base import Database
from backend.models.media import EncodedImage
from backend.models.submission import (ADMIN_EXTRA_COLUMNS, MODERATION_ACTIONS,
                                       PUBLIC_COLUMNS, ModerationEventRow, Submission,
                                       SubmissionRow, SubmissionStatus, WallLikeRow)


async def wall_likes(database: Database, submission_id: int, token: str, liked: bool | None) -> dict:
    """未指定 liked 时只读。写入按卡片串行，重复请求不重复计数。"""
    async with database.transaction() as session:
        visible = select(SubmissionRow.id).where(
            SubmissionRow.id == submission_id, SubmissionRow.status == SubmissionStatus.APPROVED.value)
        if liked is not None:
            visible = visible.with_for_update()
        if await session.scalar(visible) is None:
            raise errors.NotFound("这条祝福不在墙上")
        item = WallLikeRow.submission_id == submission_id
        mine = WallLikeRow.token == token
        if liked is True:
            from sqlalchemy.dialects.postgresql import insert as pg_insert
            await session.execute(pg_insert(WallLikeRow).values(
                submission_id=submission_id, token=token).on_conflict_do_nothing())
        elif liked is False:
            await session.execute(sql_delete(WallLikeRow).where(item, mine))
        count, own = (await session.execute(select(
            func.count(), func.count().filter(mine)).where(item))).one()
        return {"count": count, "liked": bool(own)}

# 状态迁移 → 该记哪个动作。放在一张表里而不是 if/else，是为了让取值能逐字对上库里的
# check 约束（test_layers 会去 information_schema 读实际约束来比）。
# 没有 'unpublish'：上传即公开之后，"从墙上撤下来"就是 reject，不该有两个同义动词。
_ACTION_BY_STATUS = {
    SubmissionStatus.APPROVED: "approve",
    SubmissionStatus.REJECTED: "reject",
}


async def _log(session: AsyncSession, submission_id: int, action: str,
               note: str | None = None) -> None:
    """写一行审核日志。动作名先在代码里核一遍，别让库的 check 约束当发现者。"""
    if action not in MODERATION_ACTIONS:
        raise errors.Unprocessable(f"内部错误：未定义的审核动作 {action!r}")
    await session.execute(sql_insert(ModerationEventRow).values(
        submission_id=submission_id, action=action, note=note))


def _public_select() -> Select:
    return select(*PUBLIC_COLUMNS)


def _admin_select() -> Select:
    # source_ip 直接取 inet 列：asyncpg 把它解成 ipaddress 对象，
    # Submission.from_row 里的 ip_to_text 负责收成 "203.0.113.77"（不带 /32）。
    # （手写 SQL 时代要写 host(source_ip)，是因为 inet::text 会带回掩码——那个坑还在注释里。）
    return select(*PUBLIC_COLUMNS, *ADMIN_EXTRA_COLUMNS)


async def insert(session: AsyncSession, *, nickname: str | None, text: str | None,
                            image: EncodedImage | None, ip: str | None,
                            user_agent: str | None,
                            status: SubmissionStatus = SubmissionStatus.APPROVED) -> Submission:
    """插一条新提交，状态由 service 决定（默认直接 approved = 上传即公开）。

    approved_at 用库钟（func.now()）而不是应用进程的时钟——两边时钟会漂，
    而"什么时候上的墙"是要对外显示的事实。
    查重在这里而不只在 service：它是"这条记录能不能存在"的规则，
    和那个部分唯一索引是同一件事的两层表达（索引防并发，这句给人话报错）。
    """
    if image is not None:
        dup = (await session.execute(
            select(SubmissionRow.id)
            .where(SubmissionRow.image_sha1 == image.sha1)
            .where(SubmissionRow.status != SubmissionStatus.REJECTED.value)
            .limit(1)
        )).scalar_one_or_none()
        if dup is not None:
            raise errors.DuplicateImage("这张图已经在墙上了",
                                        detail={"conflicts_with": dup})

    row = (await session.execute(
        sql_insert(SubmissionRow)
        .values(
            nickname=nickname,
            body=text,
            image_sha1=image.sha1 if image else None,
            image_width=image.width if image else 0,
            image_height=image.height if image else 0,
            thumb_width=image.thumb_width if image else 0,
            thumb_height=image.thumb_height if image else 0,
            image_bytes=image.main_size if image else 0,
            status=status.value,
            approved_at=func.now() if status is SubmissionStatus.APPROVED else None,
            source_ip=ip,
            user_agent=user_agent,
        )
        .returning(SubmissionRow)
    )).unique().scalar_one()

    if image is not None:
        await media.touch(session, image.sha1, image.total_size)

    await _log(session, row.id, "submit",
               f"{image.source_format}→webp" if image else "text")
    return Submission.from_row(row)


async def get_public(database, submission_id: int) -> Submission | None:
    async with database.read() as session:
        row = (await session.execute(
            _public_select().where(SubmissionRow.id == submission_id)
            .where(SubmissionRow.status == SubmissionStatus.APPROVED.value)
        )).first()
    return Submission.from_row(row)


async def get_any(database, submission_id: int) -> Submission | None:
    async with database.read() as session:
        row = (await session.execute(
            _admin_select().where(SubmissionRow.id == submission_id)
        )).first()
    return Submission.from_row(row)


async def list_public(database, *, limit: int, before_id: int | None,
                      kind: str = "all") -> list[Submission]:
    """墙上的公开内容，最新在前。keyset 分页（id < before），不用 offset。

    `kind="image"` 只回带图的（`image_sha1 is not null`）——照片轮播要的就是这个：
    列表接口没有"内容类型"这一列（图和文字靠 `image_sha1` / `body` 是否为空区分），
    前端如果自己翻几页去筛，文字一多就凑不满一批图。**默认 `"all"`，老调用方行为不变。**

    `kind="text"` 反过来只要写了字的（`body` 非空）——第三页墙上那些文字卡用它。
    两档都是服务端筛，理由同上：别让前端翻页去凑。
    """
    async with database.read() as session:
        stmt = _public_select().where(SubmissionRow.status == SubmissionStatus.APPROVED.value)
        if kind == "image":
            stmt = stmt.where(SubmissionRow.image_sha1.is_not(None))
        elif kind == "text":
            stmt = stmt.where(SubmissionRow.body.is_not(None), func.length(SubmissionRow.body) > 0)
        if before_id is not None:
            stmt = stmt.where(SubmissionRow.id < before_id)
        rows = (await session.execute(stmt.order_by(SubmissionRow.id.desc()).limit(limit))).all()
    return [Submission.from_row(r) for r in rows]


async def list_admin(database, *, status: SubmissionStatus | str | None,
                     limit: int, before_id: int | None) -> list[Submission]:
    """审核队列。

    status 为空时默认给 **approved**（墙上最新的），不是 pending——
    上传即公开的模型里，后台第一眼要看的是"现在墙上有什么、哪条该摘"，
    待审队列只在你把 REQUIRE_APPROVAL 打开后才真的会有东西。
    """
    value = (status.value if isinstance(status, SubmissionStatus) else status) or \
        SubmissionStatus.APPROVED.value
    async with database.read() as session:
        stmt = _admin_select().where(SubmissionRow.status == value)
        if before_id is not None:
            stmt = stmt.where(SubmissionRow.id < before_id)
        rows = (await session.execute(stmt.order_by(SubmissionRow.id.desc()).limit(limit))).all()
    return [Submission.from_row(r) for r in rows]


async def set_status(database, submission_id: int, status: SubmissionStatus,
                     reason: str | None = None) -> Submission:
    """设成 approved（上架）或 rejected（下架）。幂等语义由 service 层决定要不要提前返回。

    * 只有这两个目标有对应的审核动作（见 _ACTION_BY_STATUS）。设回 pending 不在这个 API 里——
      上传即公开的模型下"撤回到待审"没有业务含义，硬要做会写出一个没有动作名的审计行。
    * reject_reason 只在 rejected 时写，其它状态一律清空——
      不然"驳回后又被通过"的记录上会留着一条旧理由，看着像通过了但有意见。
    * **approved_at 的 else_ 不能省**：CASE 没有 else 就是 NULL，
      少了这一句等于"每次下架都把首次上架时间擦掉"，重新上架后墙上这条的日期会跳到今天
      （手写 SQL 时代真机跑出来才发现，测试里钉着回归）。
    """
    action = _ACTION_BY_STATUS.get(status)
    if action is None:
        raise errors.BadRequest(f"不能把状态设成 {status.value!r}")
    async with database.transaction() as session:
        row = (await session.execute(
            sql_update(SubmissionRow)
            .where(SubmissionRow.id == submission_id)
            .values(
                status=status.value,
                reject_reason=case((status is SubmissionStatus.REJECTED, reason), else_=None),
                approved_at=case(
                    (status is SubmissionStatus.APPROVED,
                     func.coalesce(SubmissionRow.approved_at, func.now())),
                    else_=SubmissionRow.approved_at),
            )
            .returning(SubmissionRow)
        )).unique().scalar_one_or_none()
        if row is None:
            raise errors.NotFound(f"没有 id={submission_id} 这条提交")
        await _log(session, submission_id, action, reason)
    return Submission.from_row(row)


async def delete(database, submission_id: int) -> tuple[Submission, list[str]]:
    """硬删提交，返回待核实的图片。提交后再加锁重查引用并清理。"""
    async with database.transaction() as session:
        row = (await session.execute(
            _admin_select().where(SubmissionRow.id == submission_id).with_for_update()
        )).first()
        if row is None:
            raise errors.NotFound(f"没有 id={submission_id} 这条提交")
        submission = Submission.from_row(row)

        sha1 = submission.image_sha1
        await _log(session, submission_id, "delete",
                   f"id={submission_id} sha1={sha1}" if sha1 else f"id={submission_id}")

        await session.execute(sql_delete(SubmissionRow).where(SubmissionRow.id == submission_id))

        orphans: list[str] = []
        if sha1:
            await media.release(session, sha1)
            orphans.append(sha1)
    return submission, orphans


async def count_images(database, sha1: str) -> int:
    """还有几条提交指着这张图（gc 与排查用）。"""
    async with database.read() as session:
        return int((await session.execute(
            select(func.count()).select_from(SubmissionRow)
            .where(SubmissionRow.image_sha1 == sha1)
        )).scalar_one() or 0)
