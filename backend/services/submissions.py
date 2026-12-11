"""提交与公开查询的业务编排。

两个上传入口（图片 / 文字）各自独立，共用一条 _publish 流水线：
清洗 → 配额 → 图片处理与落盘 → 写库 → 决定初始状态。

**初始状态由配置决定，不在这里写死**：
  * REQUIRE_APPROVAL=0（默认）→ 直接 approved，上传即公开，出问题靠事后 reject 下架；
  * REQUIRE_APPROVAL=1 → 落 pending，对外不可见，等后台 approve。
之所以留这个开关而不是把"先审后发"删干净：等墙上真的进来过脏东西，
你会想在十分钟内把策略翻过去，而不是改代码重新发布。
"""
from __future__ import annotations

from backend.core import errors
from backend.core.config import Settings
from backend.crud import counters, submissions as crud
from backend.models.submission import Submission, SubmissionStatus
from backend.services import media as media_service
from backend.services import ratelimit
from backend.utils import text as text_utils

# 待审队列超过这个数，回执里就多说一句"今天人有点多"（只有开了先审后发才用得上）
BACKLOG_NOTICE_THRESHOLD = 30


def receipt_message(visible: bool, pending: int = 0) -> str:
    """回执里那句话。分开写是因为这两种情况的下一步完全不同：
    一种"已经挂上去了"，一种"还得有人点一下"。含糊成一句"提交成功"最没用。
    """
    if visible:
        return "已经挂到墙上啦"
    if pending >= BACKLOG_NOTICE_THRESHOLD:
        return f"已经收到，前面还有 {pending} 条在等，可能要稍等一下下"
    return "已经收到，等点一下就上墙"


def _clean(value: str | None, cap: int, label: str, *, required: bool) -> str | None:
    """清洗 + 限长。**cap <= 0 = 不限长**（2026-12-11 用户"不需要设置上限"，
    于是 TEXT_MAX_LEN 默认 0；这里必须判 `cap > 0` 再比长度——写成 `len > cap` 的话
    0 会变成"一个字都不许有"，整条祝福接口当场全 422）。"""
    cleaned = text_utils.clean(value)
    if not cleaned:
        if required:
            raise errors.BadRequest(
                f"{label}不能为空",
                detail={"limit": cap},
            )
        return None
    if cap > 0 and len(cleaned) > cap:
        raise errors.Unprocessable(
            f"{label}太长了：{len(cleaned)} 个字，上限 {cap} 个",
            detail={"limit": cap, "actual": len(cleaned)},
        )
    return cleaned


async def publish_image(database, s: Settings, *, image_bytes: bytes | None,
                        nickname: str | None, ip: str | None,
                        user_agent: str | None) -> Submission:
    """一张图 = 一条祝福。图片是必填的，缺了就 400，不跟文字混成"至少给一个"。"""
    if not image_bytes:
        raise errors.BadRequest(
            "请带上一张图片（form 字段名 image）",
            detail={"field": "image", "received_bytes": bool(image_bytes)},
        )
    # 配额要在校验/解码之前查：反过来等于让刷图的人白拿我们的 CPU
    await ratelimit.check(database, s, ip)
    nick = _clean(nickname, s.nickname_max_len, "署名", required=False)

    encoded, wrote_files = await media_service.prepare(image_bytes, s)
    return await _publish(database, s, nickname=nick, text=None, encoded=encoded,
                          wrote_files=wrote_files, ip=ip, user_agent=user_agent,
                          checked=True)


async def publish_text(database, s: Settings, *, text: str | None, nickname: str | None,
                       ip: str | None, user_agent: str | None) -> Submission:
    """一段祝福文字。走 JSON，不走 multipart——纯文字的提交不该付一个 multipart 的成本。"""
    body = _clean(text, s.text_max_len, "祝福文字", required=True)
    nick = _clean(nickname, s.nickname_max_len, "署名", required=False)
    return await _publish(database, s, nickname=nick, text=body, encoded=None,
                          wrote_files=False, ip=ip, user_agent=user_agent)


async def _publish(database, s: Settings, *, nickname: str | None, text: str | None,
                   encoded, wrote_files: bool, ip: str | None,
                   user_agent: str | None, checked: bool = False) -> Submission:
    if not checked:
        await ratelimit.check(database, s, ip)

    status = SubmissionStatus.PENDING if s.require_approval else SubmissionStatus.APPROVED
    # 先落盘再写库：插库失败（撞唯一索引）就把刚写的文件收回来，别攒孤儿。
    # 反过来（先写库后落盘）会留下一条指向不存在文件的记录，那个更难查。
    try:
        return await crud.insert(database, nickname=nickname, text=text, image=encoded,
                                 ip=ip, user_agent=user_agent, status=status)
    except Exception:
        if encoded is not None and wrote_files:
            await media_service.discard(s, encoded.sha1)
        raise


async def pending_count(database) -> int:
    """待审队列长度。

    这里返回一个 int 而不是 schemas 里的 QueueNotice：service 不该依赖对外契约层，
    否则"契约改动"会反过来波及业务逻辑。包装由 router 做。
    """
    counts = await counters.stats(database)
    return int(counts.get("pending", 0))


def notice_for(pending: int) -> str | None:
    """人多到一定程度才多说一句。阈值放这儿，路由层不该自己决定说什么。"""
    if pending >= BACKLOG_NOTICE_THRESHOLD:
        return "今天的人有点多，可能要等一会儿才看得到"
    return None


async def list_public(database, *, limit: int, before_id: int | None,
                      kind: str = "all") -> list[Submission]:
    return await crud.list_public(database, limit=limit, before_id=before_id, kind=kind)


async def get_public(database, submission_id: int) -> Submission:
    row = await crud.get_public(database, submission_id)
    if row is None:
        raise errors.NotFound("这条祝福不存在，或者已经被下架")
    return row
