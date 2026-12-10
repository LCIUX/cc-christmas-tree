"""提交记录的类型化视图 + 状态机。"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class SubmissionStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    @classmethod
    def parse(cls, value: str) -> "SubmissionStatus":
        try:
            return cls(value)
        except ValueError as exc:                       # 库里冒出没见过的状态 = 迁移/手工改动
            raise ValueError(f"未知的提交状态 {value!r}") from exc

    @property
    def is_public(self) -> bool:
        return self is SubmissionStatus.APPROVED


# 审核日志允许的动作。与迁移里 moderation_action_chk 的取值必须一字不差——
# test_layers 会拿这个集合去比对 SQL，少一个就会在运行期撞 CheckViolation
# （'unpublish' 曾经就是这么漏在库外的：代码里发了，库里没留位置，撤回直接 500）。
# 现在"上传即公开、事后下架"，unpublish 这个动作本身已经删掉了。
MODERATION_ACTIONS = frozenset({"submit", "approve", "reject", "delete"})


@dataclass
class Submission:
    id: int
    status: SubmissionStatus
    created_at: datetime | None = None
    nickname: str | None = None
    text: str | None = None
    image_sha1: str | None = None
    image_width: int = 0
    image_height: int = 0
    thumb_width: int = 0
    thumb_height: int = 0
    image_bytes: int = 0
    approved_at: datetime | None = None
    updated_at: datetime | None = None
    reject_reason: str | None = None
    source_ip: str | None = None
    user_agent: str | None = None
    raw: dict = field(default_factory=dict, repr=False)   # 原始行，排查用，不参与序列化

    @classmethod
    def from_row(cls, row: dict | None) -> "Submission | None":
        if row is None:
            return None
        return cls(
            id=int(row["id"]),
            status=SubmissionStatus.parse(row["status"]),
            created_at=row.get("created_at"),
            nickname=row.get("nickname"),
            text=row.get("body"),
            image_sha1=row.get("image_sha1"),
            image_width=int(row.get("image_width") or 0),
            image_height=int(row.get("image_height") or 0),
            thumb_width=int(row.get("thumb_width") or 0),
            thumb_height=int(row.get("thumb_height") or 0),
            image_bytes=int(row.get("image_bytes") or 0),
            approved_at=row.get("approved_at"),
            updated_at=row.get("updated_at"),
            reject_reason=row.get("reject_reason"),
            source_ip=row.get("source_ip"),
            user_agent=row.get("user_agent"),
            raw=dict(row),
        )

    @property
    def has_image(self) -> bool:
        return bool(self.image_sha1)

    @property
    def is_public(self) -> bool:
        return self.status.is_public
