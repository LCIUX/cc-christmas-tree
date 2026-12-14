"""图片编码、落盘与受事务锁保护的回收。"""
from __future__ import annotations

from pathlib import Path

import anyio.to_thread

from backend.core.config import Settings
from backend.crud import media as media_crud
from backend.models.media import EncodedImage
from backend.utils import images as image_utils
from backend.utils import storage


async def prepare(raw: bytes, s: Settings) -> EncodedImage:
    # 限制每个 worker 同时解码的大图数量，不占满默认线程池。
    return await anyio.to_thread.run_sync(image_utils.process, raw, s, limiter=_encoders)


_encoders = anyio.CapacityLimiter(2)


async def store(s: Settings, image: EncodedImage) -> None:
    await storage.store(s.media_dir, image.sha1, image.main_bytes, image.thumb_bytes)


async def discard_orphan(database, s: Settings, sha1: str) -> int:
    async with database.transaction() as session:
        if not await media_crud.claim_orphan(session, sha1):
            return 0
        return await storage.remove(s.media_dir, sha1)


def locate(s: Settings, sha1: str, kind: str = storage.KIND_MAIN) -> Path:
    """给 FileResponse 用。

    FileNotFoundError 原样抛出去，让调用方决定翻译成一个什么状态码
    （路由层选择 503，因为"库里有、磁盘没有"是故障不是"不存在"）。
    """
    path = storage.path_for(s.media_dir, sha1, kind)
    if not path.is_file():
        raise FileNotFoundError(str(path))
    return path
