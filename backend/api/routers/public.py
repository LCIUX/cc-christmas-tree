"""公开接口：两个上传入口 + 看墙。

拆成两个接口是有意的（图片走 multipart、文字走 JSON），共同点只在"都产出一条祝福"：

    POST /api/uploads   multipart：image 必填，nickname 选填
    POST /api/texts     JSON：{"text": "...", "nickname": "..."}

默认策略下两者都 **直接公开**（201 Created + Location），不是 202 待审；
`REQUIRE_APPROVAL=1` 时才落 pending，状态码跟着变成 202。
状态码跟着"东西到底能不能被看见"走，比固定一个数诚实。

报错要给能行动的话。上传者是站在雪地里举着手机的人，
"图片不对"没法行动，"图片太小了，最短边至少要 128px"才有用。
"""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Query, Request, Response, UploadFile
from fastapi.responses import JSONResponse

from backend.api import deps
from backend.core import errors
from backend.core.config import Settings
from backend.models.submission import Submission, SubmissionStatus
from backend.schemas.common import PageMeta, QueueNotice
from backend.schemas.submission import (PublicItem, PublicList, Receipt, ReceiptResponse,
                                        TextIn, WallLikeIn, to_public)
from backend.services import submissions

router = APIRouter(tags=["公开"])

_READ_SLACK = 1        # 最多多读 1 字节就够判断"超了"，不用把整个大文件接进内存

IMAGE_RESPONSES = {
    201: {"description": "图片已上传并公开（REQUIRE_APPROVAL=1 时是 202 pending）"},
    400: {"description": "没带图片"},
    409: {"description": "这张图已经在墙上"},
    413: {"description": "图片超过大小或像素上限"},
    415: {"description": "不是支持的图片格式"},
    422: {"description": "图片太小、解码失败，或署名超长"},
    429: {"description": "超出配额，带 Retry-After"},
}
TEXT_RESPONSES = {
    201: {"description": "文字已上传并公开"},
    400: {"description": "text 是空的或全是空白"},
    422: {"description": "文字超长"},
    429: {"description": "超出配额，带 Retry-After"},
}


@router.post(
    "/uploads",
    response_model=ReceiptResponse,
    summary="上传一张图片",
    description=(
        "`multipart/form-data`：`image` 必填（jpg / png / webp / gif），`nickname` 选填。\n\n"
        "服务端会重编码成 WebP 并**剥掉全部元数据**（机型、软件、拍摄时间、GPS 到不了公网），"
        "原图不落盘；方向会先烘进像素，前端不用猜横竖。\n\n"
        "默认立刻公开，响应里直接带回这一条的完整公开视图，前端可以马上插进墙上。"
    ),
    responses=IMAGE_RESPONSES,
)
async def upload_image(
    request: Request,
    response: Response,
    image: UploadFile | None = File(None, description="一张图"),
    nickname: str | None = Form(None, description="署名，可空"),
):
    s = deps.get_settings(request)
    database = deps.get_db(request)
    image_bytes = await _read_image(image, s)

    submission = await submissions.publish_image(
        database, s,
        image_bytes=image_bytes, nickname=nickname,
        ip=deps.client_ip(request), user_agent=deps.user_agent(request),
    )
    return await _receipt(submission, database, response, s)


@router.post(
    "/texts",
    response_model=ReceiptResponse,
    summary="上传一段祝福文字",
    description=(
        "`application/json`：`{\"text\": \"...\", \"nickname\": \"...\"}`，`text` 必填。\n\n"
        "换行会保留（祝福分段有意义），控制字符和连续空行会被清掉；"
        "长度上限看 `TEXT_MAX_LEN`。默认立刻公开。"
    ),
    responses=TEXT_RESPONSES,
)
async def upload_text(request: Request, response: Response, payload: TextIn):
    s = deps.get_settings(request)
    database = deps.get_db(request)

    submission = await submissions.publish_text(
        database, s,
        text=payload.text, nickname=payload.nickname,
        ip=deps.client_ip(request), user_agent=deps.user_agent(request),
    )
    return await _receipt(submission, database, response, s)


@router.get("/submissions", response_model=PublicList,
            summary="墙上的祝福（只出公开中的，最新在前）")
async def list_submissions(
    request: Request,
    limit: int = Query(24, ge=1, le=100),
    before: int | None = Query(None, ge=1, description="上一页最后一条的 id"),
    kind: str = Query("all", pattern="^(all|image|text)$",
                      description="`image` = 只回带图的（照片轮播用）；`text` = 只回写了字的"
                                  "（墙上的文字卡用）；默认 `all` 不变"),
) -> PublicList:
    s = deps.get_settings(request)
    rows = await submissions.list_public(deps.get_db(request), limit=limit, before_id=before,
                                         kind=kind)
    return PublicList(
        data=[to_public(r, s) for r in rows],
        meta=PageMeta(limit=limit, next_before=rows[-1].id if len(rows) == limit else None),
    )


@router.get("/submissions/{submission_id}", response_model=PublicItem,
            summary="单条祝福（已下架的对外一律 404）")
async def get_submission(request: Request, submission_id: int) -> PublicItem:
    s = deps.get_settings(request)
    return PublicItem(data=to_public(await submissions.get_public(
        deps.get_db(request), submission_id), s))


@router.post("/submissions/{submission_id}/likes", summary="查询或设置本次访问对该条祝福的点赞")
async def wall_likes(request: Request, submission_id: int, payload: WallLikeIn) -> dict:
    from backend.crud import submissions as crud
    if not 0 < submission_id < 2**63:
        raise errors.NotFound("这条祝福不在墙上")
    return {"data": await crud.wall_likes(deps.get_db(request), submission_id, payload.token, payload.liked)}


@router.get("/stats", summary="数量统计（前端角标用）")
async def stats(request: Request) -> dict:
    from backend.crud import counters
    return {"data": await counters.stats(deps.get_db(request))}


async def _receipt(submission: Submission, database, response: Response,
                   s: Settings) -> ReceiptResponse:
    """两个上传口共用的成功响应。

    状态码跟着可见性走：公开中 201 Created，等审核 202 Accepted。
    Location 一律给公开地址——即便还在待审，那个地址也是"将来能看的地方"，
    前端不必为两种状态写两条分支。

    queue 只在真的要等的时候才给（多一次统计查询）。
    上传即公开时它是 null，而不是 pending=0——
    给个 0 会让前端以为"在排队但队首是我"，那是编出来的信息。
    """
    visible = submission.status is SubmissionStatus.APPROVED
    response.status_code = 201 if visible else 202
    location = f"/api/submissions/{submission.id}"
    response.headers["Location"] = location

    if visible:
        pending, queue = 0, None
    else:
        pending = await submissions.pending_count(database)
        queue = QueueNotice(pending=pending, notice=submissions.notice_for(pending))

    return ReceiptResponse(data=Receipt(
        id=submission.id,
        status=submission.status.value,
        created_at=submission.created_at,
        immediately_visible=visible,
        location=location,
        message=submissions.receipt_message(visible, pending),
        queue=queue,
        submission=to_public(submission, s) if visible and submission.has_image else None,
    ))


async def _read_image(image: UploadFile | None, s: Settings) -> bytes | None:
    """读上传体。

    空文件当作"没传"——有些浏览器在用户点了选择又取消之后，
    仍会带一个 0 字节的 file 字段上来，那不是恶意，不该报错。
    """
    if image is None:
        return None
    raw = await image.read(s.max_upload_bytes + _READ_SLACK)
    if not raw:
        return None
    if len(raw) > s.max_upload_bytes:
        raise errors.PayloadTooLarge(
            f"图片太大了，上限 {s.max_upload_bytes // (1024 * 1024)} MB",
            detail={"limit_bytes": s.max_upload_bytes},
        )
    return raw
