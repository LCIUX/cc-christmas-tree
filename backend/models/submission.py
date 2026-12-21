"""提交记录：ORM 表映射 + 对外的类型化视图 + 状态机。

2026-12-10 起改用 SQLAlchemy 2.0（asyncpg 驱动）。分两层给不同的人用，是刻意的：

* `SubmissionRow` / `ModerationEventRow` 是**表映射**，只有 crud 层该碰它们；
* `Submission` 是**类型化视图**（`body` 在这里改叫 `text`，inet 收成字符串，
  时间戳都摊平），services / schemas / api 只认它。

这样做的理由不是"多一层好看"：视图层的字段名是对外契约的一部分（JSON 里就是 text），
而列名是库里的实现细节（body）。让 router 直接吃 ORM 对象，早晚有人把 source_ip
顺手序列化出去——那是隐私泄漏，而且是"改一个字段名就泄漏"的那种。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from sqlalchemy import (BIGINT, CHAR, CheckConstraint, DateTime, ForeignKey, Identity,
                        Index, Integer, Text, func, text)
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base, ip_to_text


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


# 审核日志允许的动作。必须和库里的 check 约束逐字对上——
# 'unpublish' 那次就是代码里发了、库里没留位置，结果"撤回"直接 500，
# 而堆栈里只有一条 CheckViolation，根本看不出是字典少了一项。
# 现在的约束由 SubmissionRow/ModerationEventRow 声明，同一处定义；
# tests/test_layers.py 里那条"和库里的约束对一遍"改成直接查 information_schema，
# 因为约束是 Alembic 建出来的，查库比查文件更硬。
MODERATION_ACTIONS = frozenset({"submit", "approve", "reject", "delete"})
STATUS_VALUES = tuple(s.value for s in SubmissionStatus)


class SubmissionRow(Base):
    """submissions 表。"""

    __tablename__ = "submissions"

    id: Mapped[int] = mapped_column(BIGINT, Identity(always=True), primary_key=True)
    nickname: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    image_sha1: Mapped[str | None] = mapped_column(CHAR(40))
    image_width: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    image_height: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    thumb_width: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    thumb_height: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    image_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # 默认 approved：上传即公开是常态，先审后发是代码里显式选的例外（REQUIRE_APPROVAL=1）
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default=SubmissionStatus.APPROVED.value,
        server_default=SubmissionStatus.APPROVED.value)
    reject_reason: Mapped[str | None] = mapped_column(Text)
    source_ip: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=False,
                                                        server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=False,
                                                        server_default=func.now())
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(
            "status in ('{}')".format("', '".join(STATUS_VALUES)),
            name="submissions_status_chk"),
        # 至少要有点东西：只有昵称的空提交没有意义
        CheckConstraint("body is not null or image_sha1 is not null",
                        name="submissions_has_content"),
        # 公开列表主查询：status='approved' order by id desc
        Index("submissions_status_id_idx", "status", text("id desc")),
        # 配额统计按天扫 created_at
        Index("submissions_created_at_idx", text("created_at desc")),
        # 同一张图不允许重复出现在墙上（rejected 的不算，允许对方换一张重新来）
        Index("submissions_active_image_key", "image_sha1", unique=True,
              postgresql_where=text("image_sha1 is not null and status <> 'rejected'")),
    )


class WallLikeRow(Base):
    __tablename__ = "wall_likes"

    submission_id: Mapped[int] = mapped_column(BIGINT, ForeignKey("submissions.id", ondelete="CASCADE"), primary_key=True)
    token: Mapped[str] = mapped_column(CHAR(32), primary_key=True)


class ModerationEventRow(Base):
    """审核留痕：上传、上架、下架、删除各记一行。

    submission_id 是 on delete set null：硬删一条提交之后审计链要还在，
    只是指向"这个 id 已经不存在了"——所以删的时候要把 id 和 sha1 抄进 note。
    """

    __tablename__ = "moderation_events"

    id: Mapped[int] = mapped_column(BIGINT, Identity(always=True), primary_key=True)
    submission_id: Mapped[int | None] = mapped_column(
        BIGINT, ForeignKey("submissions.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=False,
                                                server_default=func.now())

    __table_args__ = (
        CheckConstraint(
            "action in ('{}')".format("', '".join(sorted(MODERATION_ACTIONS))),
            name="moderation_action_chk"),
        Index("moderation_events_sub_idx", "submission_id", text("id desc")),
    )


@dataclass
class Submission:
    """对外/对内共用的类型化视图。字段名就是 JSON 契约里的名字。"""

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
    raw: dict = field(default_factory=dict, repr=False)   # 排查用，不参与序列化

    @classmethod
    def from_row(cls, row: object | None) -> "Submission | None":
        """吃 ORM 对象或 Row mapping，出不含隐私假设的统一视图。

        两种来源都要认：ORM 查询给的是 SubmissionRow，
        而带 func.host(...) 之类表达式的查询给的是 Row（映射式访问）。
        """
        if row is None:
            return None
        if hasattr(row, "_mapping"):                 # 查询里混了表达式 → 拿到的是 Row
            data = row._mapping
            get = lambda k, d=None: data.get(k, d)   # noqa: E731
        elif hasattr(row, "get"):                    # 旧的 dict 行（脚本/排查用）
            get = row.get                            # noqa: E731
        else:                                        # ORM 实体
            get = lambda k, d=None: getattr(row, k, d)   # noqa: E731
        return cls(
            id=int(get("id")),
            status=SubmissionStatus.parse(str(get("status"))),
            created_at=get("created_at"),
            nickname=get("nickname"),
            text=get("body"),
            image_sha1=get("image_sha1"),
            image_width=int(get("image_width") or 0),
            image_height=int(get("image_height") or 0),
            thumb_width=int(get("thumb_width") or 0),
            thumb_height=int(get("thumb_height") or 0),
            image_bytes=int(get("image_bytes") or 0),
            approved_at=get("approved_at"),
            updated_at=get("updated_at"),
            reject_reason=get("reject_reason"),
            source_ip=ip_to_text(get("source_ip")),
            user_agent=get("user_agent"),
            raw={k: get(k) for k in ("id", "status", "body", "image_sha1")},
        )

    @property
    def has_image(self) -> bool:
        return bool(self.image_sha1)

    @property
    def is_public(self) -> bool:
        return self.status.is_public


# crud 层要 select 的列集合。用实体而不是字符串列表，
# 是为了让"公开视图绝不含 source_ip/user_agent/reject_reason"这件事由类型系统兜着：
# COLUMNS_PUBLIC 只给 ORM 实体，隐私列要单独在 admin 查询里显式取。
PUBLIC_COLUMNS = (SubmissionRow.id, SubmissionRow.nickname, SubmissionRow.body,
                  SubmissionRow.image_sha1, SubmissionRow.image_width,
                  SubmissionRow.image_height, SubmissionRow.thumb_width,
                  SubmissionRow.thumb_height, SubmissionRow.image_bytes,
                  SubmissionRow.status, SubmissionRow.created_at,
                  SubmissionRow.approved_at)
ADMIN_EXTRA_COLUMNS = (SubmissionRow.reject_reason, SubmissionRow.source_ip,
                       SubmissionRow.user_agent, SubmissionRow.updated_at)
