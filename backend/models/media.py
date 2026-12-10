"""图片相关的领域对象与表映射。"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import CHAR, DateTime, Integer, func
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base

SHA1_RE = re.compile(r"^[0-9a-f]{40}$")


class MediaObjectRow(Base):
    """media_objects：磁盘对象的引用计数。

    主键就是内容的 sha1——文件名 = 内容哈希，所以 URL 天然不可变。
    只有 refcount 归零**且**没有任何提交还指着它，文件才允许被删（见 crud/media.py）。
    """

    __tablename__ = "media_objects"

    sha1: Mapped[str] = mapped_column(CHAR(40), primary_key=True)
    bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    refcount: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=False,
                                                        server_default=func.now())



def is_sha1(value: object) -> bool:
    """路径/库里出现的哈希都要过这一关——它同时是目录穿越的闸门。"""
    return isinstance(value, str) and bool(SHA1_RE.match(value))


@dataclass
class EncodedImage:
    """重编码之后的图：主图 + 缩略图，都是 WebP，都不带任何元数据。"""
    sha1: str
    main_bytes: bytes
    thumb_bytes: bytes
    width: int
    height: int
    thumb_width: int
    thumb_height: int
    source_format: str
    source_bytes: int
    had_alpha: bool

    @property
    def main_size(self) -> int:
        return len(self.main_bytes)

    @property
    def thumb_size(self) -> int:
        return len(self.thumb_bytes)

    @property
    def total_size(self) -> int:
        return self.main_size + self.thumb_size

    def __repr__(self) -> str:                      # 别把几 MB 字节打进日志
        return (f"EncodedImage(sha1={self.sha1[:12]}…, {self.width}x{self.height}, "
                f"main={self.main_size}B, thumb={self.thumb_size}B, "
                f"from={self.source_format}/{self.source_bytes}B)")
