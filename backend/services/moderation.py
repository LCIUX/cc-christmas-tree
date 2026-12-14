"""审核动作。默认策略是"上传即公开、事后下架"，所以这里的动词只有上架和下架。

状态机（REQUIRE_APPROVAL=0，默认）：

    上传 ──直接 approved──▶ approved ⇄ rejected（approve=重新上架 / reject=下架）

REQUIRE_APPROVAL=1 时多一个起点：上传先落 pending，approve 才推上墙。
`pending` 这个状态一直保留在枚举和库里，是为了那十分钟之内能翻过去的策略，
不是为了给每条内容走一遍审核。

三个约定：
  1. approve / reject 幂等——状态已经是目标值时不写审计、不刷时间，
     手抖点两下"下架"不该变成两条记录；
  2. reject 留着记录和磁盘文件（误下架要能原样捞回来，重新上架也不用重传），
     只有 remove 真删；
  3. 自动上架（上传即公开）**不写 approve 审计行**，只有 submit——
     否则每条正常提交都会多出两条意义相同的流水，出事时反而看不清谁动过。
"""
from __future__ import annotations

from backend.core import errors
from backend.core.config import Settings
from backend.crud import counters, media as media_crud
from backend.crud import submissions as crud
from backend.models.submission import Submission, SubmissionStatus
from backend.services import media as media_service

VALID_STATUSES = {s.value: s for s in SubmissionStatus}


def _status(value: str) -> SubmissionStatus:
    try:
        return VALID_STATUSES[value]
    except KeyError:
        raise errors.BadRequest(
            f"状态只能是 {', '.join(VALID_STATUSES)}，你给的是 {value!r}")


async def queue(database, *, status: str, limit: int,
                before_id: int | None) -> list[Submission]:
    """后台列表。默认由 router 传 'approved'（墙上最新的），不是待审队列。"""
    return await crud.list_admin(database, status=_status(status),
                                 limit=limit, before_id=before_id)


async def detail(database, submission_id: int) -> Submission:
    row = await crud.get_any(database, submission_id)
    if row is None:
        raise errors.NotFound(f"没有 id={submission_id} 这条提交")
    return row


async def approve(database, submission_id: int) -> tuple[Submission, bool]:
    """上架 / 重新上架。"""
    return await _transition(database, submission_id, SubmissionStatus.APPROVED)


async def reject(database, submission_id: int, reason: str | None) -> tuple[Submission, bool]:
    """下架。记录和文件都留着，随时能 approve 回来。"""
    return await _transition(database, submission_id, SubmissionStatus.REJECTED, reason)


async def remove(database, s: Settings, submission_id: int) -> tuple[Submission, int]:
    """硬删一条提交，并把没人再引用的图片文件清掉。返回 (行, 删了几个文件)。"""
    row, orphans = await crud.delete(database, submission_id)
    removed = 0
    for sha1 in orphans:
        removed += await media_service.discard_orphan(database, s, sha1)
    return row, removed


async def stats(database) -> dict:
    counts = await counters.stats(database)
    return {"counts": counts, "orphan_media": len(await media_crud.orphan_hashes(database))}


async def _transition(database, submission_id: int, target: SubmissionStatus,
                      reason: str | None = None) -> tuple[Submission, bool]:
    """返回 (结果, changed)。changed=False 表示这次调用什么都没改（已经在那个状态了）。"""
    current = await crud.get_any(database, submission_id)
    if current is None:
        raise errors.NotFound(f"没有 id={submission_id} 这条提交")
    if current.status is target and not reason:
        return current, False
    row = await crud.set_status(database, submission_id, target, reason)
    return row, True
