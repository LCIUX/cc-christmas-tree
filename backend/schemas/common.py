"""分页、配额提示、统计这些通用结构。"""
from __future__ import annotations

from pydantic import BaseModel, Field


class PageMeta(BaseModel):
    limit: int
    next_before: int | None = Field(
        None, description="还有下一页时给下一页用的游标（本页最后一条 id）；null = 到底了")


class QueueMeta(PageMeta):
    status: str = Field(..., description="这一页查的是哪个状态")


class QueueNotice(BaseModel):
    """提交回执里的"前面还有多少人"。

    慢的时候用户最怕的不是等，是不知道自己在等——所以宁可给一个粗略的
    "今天人有点多"，也别只回一句冷冰冰的"提交成功"。
    """
    pending: int
    notice: str | None = None


class Stats(BaseModel):
    approved: int = 0
    pending: int = 0
    rejected: int = 0
    today_new: int = 0
    latest_id: int = 0


class StatsResponse(BaseModel):
    data: Stats


class AdminStats(BaseModel):
    counts: Stats
    orphan_media: int = Field(..., description="库里已无记录、但磁盘/对象表还挂着的图片数（python -m backend.cli gc 的输入）")


class AdminStatsResponse(BaseModel):
    data: AdminStats


class Health(BaseModel):
    ok: bool
    db: bool
    media_writable: bool
    admin_enabled: bool = Field(..., description="ADMIN_TOKEN 有没有配；false 时后台接口全是 503")
    version: str
    uptime_s: int


class LimitInfo(BaseModel):
    max_upload_bytes: int
    image_max_pixels: int
    image_max_side: int
    image_min_side: int
    text_max_len: int
    nickname_max_len: int
    rate_ip_day: int
    rate_global_day: int


class ApiInfo(BaseModel):
    name: str
    version: str
    docs: str
    endpoints: list[str]
    limits: LimitInfo


class ApiInfoResponse(BaseModel):
    data: ApiInfo
