"""提交记录的对外形状。

`SubmissionPublic` / `SubmissionAdmin` 分开定义是有意的：
公开视图**没有** source_ip、user_agent、reject_reason 这些键，
所以 review 时一眼看得见"这些东西不会从公开接口出去"，
而不是靠"我记得序列化函数里删掉了"。
"""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from backend.core.config import Settings
from backend.core.security import preview_token
from backend.models.submission import Submission
from backend.schemas.common import PageMeta, QueueMeta, QueueNotice


class ImageRef(BaseModel):
    url: str
    thumb_url: str
    width: int
    height: int
    thumb_width: int
    thumb_height: int
    bytes: int = Field(..., description="主图重编码后的字节数（不含缩略图）")


class SubmissionPublic(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    nickname: str | None = None
    text: str | None = None
    image: ImageRef | None = None
    created_at: datetime | None = None


class SubmissionAdmin(SubmissionPublic):
    status: str
    reject_reason: str | None = None
    approved_at: datetime | None = None
    updated_at: datetime | None = None
    source_ip: str | None = Field(None, description="仅后台可见")
    user_agent: str | None = Field(None, description="仅后台可见")
    preview_url: str | None = Field(
        None, description="待审/驳回图片的签名预览链接；已通过的不给（直接用 image.url）")


class PublicItem(BaseModel):
    data: SubmissionPublic


class AdminItem(BaseModel):
    data: SubmissionAdmin


class PublicList(BaseModel):
    data: list[SubmissionPublic]
    meta: PageMeta


class AdminList(BaseModel):
    data: list[SubmissionAdmin]
    meta: QueueMeta


class Receipt(BaseModel):
    """上传成功的回执。

    默认策略下 status 就是 approved（上传即公开），`queue` 直接是 null——
    没有等待就没有"前面还有几条"，不该编一个 0 出来让前端以为在排队。
    只有 REQUIRE_APPROVAL=1 才带 QueueNotice。
    """
    id: int
    status: str
    created_at: datetime | None = None
    immediately_visible: bool = True
    location: str = Field(..., description="这条的公开地址，前端可以直接跳或再取一次")
    message: str
    queue: QueueNotice | None = None


class ReceiptResponse(BaseModel):
    data: Receipt


class RejectIn(BaseModel):
    reason: str | None = Field(None, max_length=200,
                               description="给以后的自己看的备注，不展示给提交者")


class TextIn(BaseModel):
    """POST /api/texts 的请求体。

    长度上限在这里先判一次是故意的：pydantic 报错的字段名比人话提示更准，
    而且能让"空字符串"和"超长"在进业务层之前就被挡掉。
    真正的清洗（去控制字符、压空行、算规范化后的长度）还在 services 里。
    """
    text: str = Field(..., min_length=1, max_length=2000, description="祝福文字，保留换行")
    nickname: str | None = Field(None, max_length=64, description="署名，可空")


def _media_url(sha1: str, s: Settings, kind: str) -> str:
    name = sha1 if kind == "main" else f"{sha1}-{kind}"
    path = f"/api/media/{name}.webp"
    return f"{s.public_base_url}{path}" if s.public_base_url else path


def _image_ref(sub: Submission, s: Settings) -> ImageRef | None:
    if not sub.has_image:
        return None
    return ImageRef(
        url=_media_url(sub.image_sha1, s, "main"),
        thumb_url=_media_url(sub.image_sha1, s, "thumb"),
        width=sub.image_width,
        height=sub.image_height,
        thumb_width=sub.thumb_width,
        thumb_height=sub.thumb_height,
        bytes=sub.image_bytes,
    )


def to_public(sub: Submission, s: Settings) -> SubmissionPublic:
    return SubmissionPublic(
        id=sub.id,
        nickname=sub.nickname,
        text=sub.text,
        image=_image_ref(sub, s),
        created_at=sub.created_at,
    )


def to_admin(sub: Submission, s: Settings) -> SubmissionAdmin:
    preview = None
    if sub.has_image and not sub.is_public and s.admin_token:
        preview = (f"/api/preview/{sub.image_sha1}.webp?token="
                   f"{preview_token(sub.image_sha1, s.admin_token, s.preview_ttl)}")
    return SubmissionAdmin(
        **to_public(sub, s).model_dump(),
        status=sub.status.value,
        reject_reason=sub.reject_reason,
        approved_at=sub.approved_at,
        updated_at=sub.updated_at,
        source_ip=sub.source_ip,
        user_agent=sub.user_agent,
        preview_url=preview,
    )
