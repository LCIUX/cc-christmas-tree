"""图片落盘规则。

    <DATA_DIR>/media/<sha1[:2]>/<sha1>.webp           主图
    <DATA_DIR>/media/<sha1[:2]>/<sha1>-thumb.webp     缩略图

两个讲究：
  * 先写 .tmp 再 os.replace → 同目录内替换是原子的，读侧永远读不到半截文件；
  * 哈希非法直接 ValueError：这里是拼文件名的地方，目录穿越必须挡在这一层，
    不能指望上层"应该已经校验过了"。
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import aiofiles

from backend.models.media import is_sha1

KIND_MAIN = "main"
KIND_THUMB = "thumb"
KINDS = (KIND_MAIN, KIND_THUMB)


def path_for(media_dir: str | os.PathLike, sha1: str, kind: str = KIND_MAIN) -> Path:
    if not is_sha1(sha1):
        raise ValueError(f"非法的媒体哈希: {sha1!r}")
    if kind not in KINDS:
        raise ValueError(f"未知的图片类型: {kind!r}")
    name = sha1 if kind == KIND_MAIN else f"{sha1}-{kind}"
    return Path(media_dir) / sha1[:2] / f"{name}.webp"


def exists(media_dir: str | os.PathLike, sha1: str, kind: str = KIND_MAIN) -> bool:
    try:
        return path_for(media_dir, sha1, kind).is_file()
    except ValueError:
        return False


def _write_one(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _store(media_dir: str, sha1: str, main_bytes: bytes, thumb_bytes: bytes) -> dict:
    """同步实现（放线程里跑）。返回每个文件"这次是否真的写了"。"""
    main_path = path_for(media_dir, sha1, KIND_MAIN)
    thumb_path = path_for(media_dir, sha1, KIND_THUMB)
    wrote_main = not main_path.is_file()
    wrote_thumb = not thumb_path.is_file()
    if wrote_main:
        _write_one(main_path, main_bytes)
    if wrote_thumb:
        _write_one(thumb_path, thumb_bytes)
    return {"main": wrote_main, "thumb": wrote_thumb,
            "main_path": str(main_path), "thumb_path": str(thumb_path)}


async def store(media_dir: str, sha1: str, main_bytes: bytes, thumb_bytes: bytes) -> dict:
    import anyio.to_thread
    return await anyio.to_thread.run_sync(
        _store, media_dir, sha1, main_bytes, thumb_bytes)


def _remove(media_dir: str, sha1: str) -> int:
    gone = 0
    for kind in KINDS:
        try:
            path_for(media_dir, sha1, kind).unlink()
            gone += 1
        except FileNotFoundError:
            pass
        except ValueError:
            return gone
    return gone


async def remove(media_dir: str, sha1: str) -> int:
    """删掉一个哈希对应的两张图，返回真删了几个（并发下可能已被别人删了）。"""
    import anyio.to_thread
    return await anyio.to_thread.run_sync(_remove, media_dir, sha1)


def _ensure(media_dir: str) -> None:
    root = Path(media_dir)
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=root, prefix=".write-probe-") as probe:
        probe.write(b"ok")


async def ensure(media_dir: str) -> None:
    """建目录 + 验可写。可写性必须真写一次，只 mkdir 成功不代表能写。"""
    import anyio.to_thread
    await anyio.to_thread.run_sync(_ensure, media_dir)


async def writable(media_dir: str) -> bool:
    try:
        await ensure(media_dir)
        return True
    except OSError:
        return False


async def read(media_dir: str, sha1: str, kind: str = KIND_MAIN) -> bytes | None:
    path = path_for(media_dir, sha1, kind)
    if not await aiofiles.os.path.exists(path):
        return None
    async with aiofiles.open(path, "rb") as fh:
        return await fh.read()
