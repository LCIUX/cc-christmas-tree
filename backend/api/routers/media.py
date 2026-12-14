"""图片出口。

三条路由，可见性规则各不相同——这是整个后端最容易写错的地方：

    /api/media/{sha1}-thumb.webp   公开，仅 approved，每次复验
    /api/media/{sha1}.webp         公开，仅 approved，每次复验
    /api/preview/{sha1}.webp       带签名令牌，任何状态，no-store

两个坑：
  * 注册顺序：thumb 必须在主图前面。Starlette 按注册顺序匹配，而 `{name}.webp`
    编译出的正则是贪婪的 `[^/]+`，会把 "…-thumb" 整个吞进 name，
    于是缩略图走进主图分支、再因为哈希校验失败 404（症状像"缩略图全坏了"）。
  * pending / rejected 一律 404，不给 403：
    403/404 的差别能让人枚举出"哪些图已存在但还没审"，那是审核进度泄漏。

库里有记录但磁盘上文件不见了 → 503 而不是 404。
那是故障（磁盘被清过、或落盘与写库之间崩了），得能在日志里看出来。
"""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse, Response

from backend.api import deps
from backend.core import errors
from backend.core.security import verify_preview_token
from backend.crud import media as media_crud
from backend.models.media import is_sha1
from backend.services import media as media_service
from backend.utils import storage

router = APIRouter(tags=["图片"])

REVALIDATE = "private, no-cache, must-revalidate"
NO_STORE = "no-store"


@router.get("/media/{name}-thumb.webp", summary="缩略图（公开中的才给）")
async def get_thumb(name: str, request: Request) -> Response:
    return await _serve_public(request, name, storage.KIND_THUMB)


@router.get("/media/{name}.webp", summary="主图（公开中的才给）")
async def get_main(name: str, request: Request) -> Response:
    return await _serve_public(request, name, storage.KIND_MAIN)


@router.get(
    "/preview/{name}.webp",
    summary="未公开图片的预览（需签名令牌，<img> 可直接用）",
    description=(
        "`token` 来自后台列表的 `preview_url` 字段，派生自 ADMIN_TOKEN，"
        "有效期看 PREVIEW_TTL（默认 900 秒）。响应 no-store，绝不让 CDN 缓存待审内容。"
    ),
)
async def get_preview(request: Request, name: str,
                      token: str = Query(..., description="签名令牌")) -> FileResponse:
    s = deps.get_settings(request)
    sha1 = _require_sha1(name)
    if not verify_preview_token(sha1, token, s.admin_token):
        raise errors.Forbidden("预览令牌无效或已过期")
    return _respond(_locate(s, sha1, storage.KIND_MAIN), NO_STORE)


async def _serve_public(request: Request, name: str, kind: str) -> Response:
    s = deps.get_settings(request)
    sha1 = _require_sha1(name)
    if await media_crud.status_of_sha1(deps.get_db(request), sha1) != "approved":
        raise errors.NotFound("图片不存在")
    # 即使浏览器已经有缓存，也先检查公开状态和文件，再决定能否复用。
    response = _respond(_locate(s, sha1, kind), REVALIDATE)
    etag = response.headers["etag"]
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": REVALIDATE})
    return response


def _require_sha1(name: str) -> str:
    if not is_sha1(name):
        raise errors.NotFound("图片不存在")
    return name


def _locate(s, sha1: str, kind: str) -> Path:
    try:
        return media_service.locate(s, sha1, kind)
    except FileNotFoundError:
        raise errors.ServiceUnavailable(
            "图片文件缺失（库里有记录但磁盘上没有），要人工查一下数据目录",
            detail={"kind": kind},
        )


def _respond(path: Path, cache_control: str) -> FileResponse:
    return FileResponse(
        path,
        stat_result=path.stat(), media_type="image/webp",
        headers={
            "Cache-Control": cache_control,
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline",
        },
    )
