"""submissions 表的读写。"""
from __future__ import annotations

from typing import Any

from backend.core import errors
from backend.crud import media
from backend.db.base import pool_of
from backend.models.media import EncodedImage
from backend.models.submission import (MODERATION_ACTIONS, Submission,
                                       SubmissionStatus)

# 公开视图的列：绝不包含 source_ip / user_agent / reject_reason
COLUMNS_PUBLIC = """
    id, nickname, body, image_sha1,
    image_width, image_height, thumb_width, thumb_height, image_bytes,
    status, created_at, approved_at
"""

# 后台视图多出来的列。
# source_ip 用 host() 而不是 ::text：inet cast 成 text 会带 /32 后缀（真机实测），
# 后台列表里显示 "203.0.113.51/32" 既难看又要前端再剥一次。
# 我们只存单个地址（写入前过 ipaddress 校验），host() 的"网络带掩码"这一侧用不上。
COLUMNS_ADMIN = COLUMNS_PUBLIC + """,
    reject_reason, host(source_ip) AS source_ip, user_agent, updated_at
"""

# 状态迁移 → 该记哪个动作。放在一张表里而不是 if/else，
# 是为了让 test_layers 能把取值和库里的 check 约束逐字对上。
# 没有 'unpublish'：上传即公开之后，"从墙上撤下来"就是 reject，不该有两个同义动词。
_ACTION_BY_STATUS = {
    SubmissionStatus.APPROVED: "approve",
    SubmissionStatus.REJECTED: "reject",
}


async def _log(conn, submission_id: int, action: str, note: str | None = None) -> None:
    """写一行审核日志。

    动作名先在代码里核一遍，别让库的 check 约束当发现者——
    'unpublish' 漏在库里那一次，症状只是"撤回按钮 500"，
    而 CheckViolation 堆栈里根本看不出是字典少了一项。
    """
    if action not in MODERATION_ACTIONS:
        raise errors.Unprocessable(f"内部错误：未定义的审核动作 {action!r}")
    await conn.execute(
        "insert into moderation_events (submission_id, action, note) values (%s, %s, %s)",
        (submission_id, action, note),
    )


async def insert(database, *, nickname: str | None, text: str | None,
                 image: EncodedImage | None, ip: str | None,
                 user_agent: str | None,
                 status: SubmissionStatus = SubmissionStatus.APPROVED) -> Submission:
    """插一条新提交，状态由 service 决定（默认直接 approved = 上传即公开）。

    approved_at 在这里就写上：公开时间必须和 created_at 同时定下来，
    否则"什么时候上的墙"这件事只能靠 updated_at 猜。

    查重放在这里而不是 service 里：它是"这条记录能不能存在"的规则，
    和下面那个部分唯一索引是同一件事的两层表达（索引防并发，这句给人话报错）。
    """
    async with pool_of(database).connection() as conn:
        async with conn.transaction():
            if image is not None:
                cur = await conn.execute(
                    """select id from submissions
                       where image_sha1 = %s and status <> 'rejected'
                       limit 1""",
                    (image.sha1,),
                )
                dup = await cur.fetchone()
                if dup:
                    raise errors.DuplicateImage(
                        "这张图已经在墙上了",
                        detail={"conflicts_with": dup["id"]},
                    )

            cur = await conn.execute(
                f"""insert into submissions (
                        nickname, body, image_sha1,
                        image_width, image_height, thumb_width, thumb_height, image_bytes,
                        status, approved_at,
                        source_ip, user_agent
                    )
                    values (%s, %s, %s, %s, %s, %s, %s, %s, %s,
                            case when %s = 'approved' then now() else null end,
                            %s::inet, %s)
                    returning {COLUMNS_PUBLIC}""",
                (
                    nickname,
                    text,
                    image.sha1 if image else None,
                    image.width if image else 0,
                    image.height if image else 0,
                    image.thumb_width if image else 0,
                    image.thumb_height if image else 0,
                    image.main_size if image else 0,
                    status.value,
                    status.value,   # 公开时间用库钟算，不用应用进程的时钟（两边时钟会漂）
                    ip,
                    user_agent,
                ),
            )
            row = await cur.fetchone()

            if image is not None:
                await media.touch(conn, image.sha1, image.total_size)

            await _log(conn, row["id"], "submit",
                       f"{image.source_format}→webp" if image else "text")
        return Submission.from_row(row)


async def get_public(database, submission_id: int) -> Submission | None:
    async with pool_of(database).connection() as conn:
        cur = await conn.execute(
            f"select {COLUMNS_PUBLIC} from submissions where id = %s and status = 'approved'",
            (submission_id,),
        )
        return Submission.from_row(await cur.fetchone())


async def get_any(database, submission_id: int) -> Submission | None:
    async with pool_of(database).connection() as conn:
        cur = await conn.execute(
            f"select {COLUMNS_ADMIN} from submissions where id = %s", (submission_id,),
        )
        return Submission.from_row(await cur.fetchone())


async def list_public(database, *, limit: int, before_id: int | None) -> list[Submission]:
    async with pool_of(database).connection() as conn:
        cur = await conn.execute(
            f"""select {COLUMNS_PUBLIC}
                from submissions
                where status = 'approved'
                  and (%s::bigint is null or id < %s)
                order by id desc
                limit %s""",
            (before_id, before_id, limit),
        )
        rows = await cur.fetchall()
    return [Submission.from_row(r) for r in rows]


async def list_admin(database, *, status: SubmissionStatus | str | None,
                     limit: int, before_id: int | None) -> list[Submission]:
    """审核队列。

    status 为空时默认给 **approved**（墙上最新的），不是 pending——
    上传即公开的模型里，后台第一眼要看的是"现在墙上有什么、哪条该摘"，
    待审队列只在你把 REQUIRE_APPROVAL 打开后才真的会有东西。
    """
    value = (status.value if isinstance(status, SubmissionStatus) else status) or "approved"
    async with pool_of(database).connection() as conn:
        cur = await conn.execute(
            f"""select {COLUMNS_ADMIN}
                from submissions
                where status = %s
                  and (%s::bigint is null or id < %s)
                order by id desc
                limit %s""",
            (value, before_id, before_id, limit),
        )
        rows = await cur.fetchall()
    return [Submission.from_row(r) for r in rows]


async def set_status(database, submission_id: int, status: SubmissionStatus,
                     reason: str | None = None) -> Submission:
    """设成 approved（上架）或 rejected（下架）。幂等语义由 service 层决定要不要提前返回。

    * 只有这两个目标有对应的审核动作（见 _ACTION_BY_STATUS）。设回 pending 不在这个 API 里——
      上传即公开的模型下"撤回到待审"没有业务含义，硬要做会写出一个没有动作名的审计行；
    * reject_reason 只在 rejected 时写，其它状态一律清空——
      不然"驳回后又被通过"的记录上会留着一条旧理由，看着像通过了但有意见；
    * approved_at 用 coalesce 保住**第一次**上架的时间，反复 approve 不会刷新它。
      代价是"最后一次重新上架"只能去 moderation_events 里看，这是有意的取舍。
    """
    action = _ACTION_BY_STATUS.get(status)
    if action is None:
        raise errors.BadRequest(f"不能把状态设成 {status.value!r}")
    async with pool_of(database).connection() as conn:
        async with conn.transaction():
            cur = await conn.execute(
                f"""update submissions
                    set status = %s,
                        reject_reason = case when %s = 'rejected' then %s else null end,
                        -- else approved_at 不能省：CASE 没有 else 就是 NULL，
                        -- 少了这一句等于"每次下架都把首次上架时间擦掉"，
                        -- 重新上架后墙上这条的日期会跳到今天（真机跑出来才发现的）
                        approved_at = case when %s = 'approved'
                                       then coalesce(approved_at, now())
                                       else approved_at end
                    where id = %s
                    returning {COLUMNS_ADMIN}""",
                (status.value, status.value, reason, status.value, submission_id),
            )
            row = await cur.fetchone()
            if row is None:
                raise errors.NotFound(f"没有 id={submission_id} 这条提交")
            await _log(conn, submission_id, action, reason)
        return Submission.from_row(row)


async def delete(database, submission_id: int) -> tuple[Submission, list[str]]:
    """硬删。返回 (被删的行, 可以顺手从磁盘删掉的哈希列表)。

    顺序是"先写审计、再删记录"：moderation_events 的外键是 on delete set null，
    所以删完之后那条审计的 submission_id 会变 NULL——
    这是有意的（证据留着，指向没了），也因此要把 id 和 sha1 一起抄进 note。
    """
    async with pool_of(database).connection() as conn:
        async with conn.transaction():
            cur = await conn.execute(
                f"select {COLUMNS_ADMIN} from submissions where id = %s", (submission_id,),
            )
            row: dict[str, Any] | None = await cur.fetchone()
            if row is None:
                raise errors.NotFound(f"没有 id={submission_id} 这条提交")

            sha1 = row.get("image_sha1")
            await _log(conn, submission_id, "delete",
                       f"id={submission_id} sha1={sha1}" if sha1 else f"id={submission_id}")

            await conn.execute("delete from submissions where id = %s", (submission_id,))

            # release 必须在 delete 之后：media.release 里那句
            # "not exists (select 1 from submissions where image_sha1 = …)"
            # 要是先跑，本行还在表里，孤儿永远判不出来（实测过：删一条只能让计数 -1）。
            orphans: list[str] = []
            if sha1 and await media.release(conn, sha1):
                orphans.append(sha1)
        return Submission.from_row(row), orphans
