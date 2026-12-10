"""图片：从字节到落盘对象。

`prepare()` 是"上传一张图"的完整业务动作：
    校验 / 解码 / 重编码（CPU，丢线程池）→ 落盘（IO，也丢线程池）→ 返回 EncodedImage
调用方（services.submissions）负责在写库失败时调 `discard()` 把文件收回去。

为什么先落盘再写库：反过来会留下一条指向不存在文件的记录，
接口一请求就是 503「图片文件缺失」——那种状态比多两个孤儿文件难查得多。
"""
from __future__ import annotations

from pathlib import Path

import anyio.to_thread

from backend.core.config import Settings
from backend.models.media import EncodedImage
from backend.utils import images as image_utils
from backend.utils import storage


async def prepare(raw: bytes, s: Settings) -> tuple[EncodedImage, bool]:
    """返回 (编码结果, 这次是否真的新建了文件)。"""
    encoded = await anyio.to_thread.run_sync(image_utils.process, raw, s)
    wrote = await storage.store(s.media_dir, encoded.sha1,
                                encoded.main_bytes, encoded.thumb_bytes)
    return encoded, bool(wrote["main"])


async def discard(s: Settings, sha1: str) -> int:
    """回滚 / 删除用：把某个哈希的两张图从磁盘拿走，返回真删了几个。"""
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
