"""探活与自描述。

/api      → 这个后端有哪些接口、当前限额是多少（给人和 curl 看的）
/api/healthz → 给 nginx / 监控用：库连不连得上、图片目录还能不能写
"""
from __future__ import annotations

import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend import __version__
from backend.api import deps
from backend.schemas.common import ApiInfo, ApiInfoResponse, Health, LimitInfo
from backend.utils import storage

router = APIRouter(tags=["系统"])
_STARTED = time.monotonic()


@router.get("", response_model=ApiInfoResponse, summary="接口清单与当前限额")
async def index(request: Request) -> ApiInfoResponse:
    s = deps.get_settings(request)
    return ApiInfoResponse(data=ApiInfo(
        name=s.site_name,
        version=__version__,
        docs="/api/docs",
        endpoints=[
            "POST   /api/uploads                     传一张图（multipart）→ 默认直接公开",
            "POST   /api/texts                       传一段祝福（JSON）→ 默认直接公开",
            "GET    /api/submissions                 墙上的祝福（?kind=image 只要带图的 / text 只要带字的）",
            "GET    /api/submissions/{id}            单条",
            "GET    /api/stats                       数量统计",
            "GET    /api/media/{sha1}.webp           主图（公开中，每次复验）",
            "GET    /api/media/{sha1}-thumb.webp     缩略图",
            "GET    /api/preview/{sha1}.webp?token=  未公开图片的签名预览",
            "GET    /api/admin/submissions?status=   后台列表（Bearer）",
            "POST   /api/admin/submissions/{id}/approve    上架 / 重新上架",
            "POST   /api/admin/submissions/{id}/reject     下架",
            "DELETE /api/admin/submissions/{id}            硬删",
            "GET    /api/admin/stats                 数量 + 孤儿图片",
            "GET    /api/healthz                     探活",
        ],
        limits=LimitInfo(
            max_upload_bytes=s.max_upload_bytes,
            image_max_pixels=s.image_max_pixels,
            image_max_side=s.image_max_side,
            image_min_side=s.image_min_side,
            text_max_len=s.text_max_len,
            nickname_max_len=s.nickname_max_len,
            rate_ip_day=s.rate_ip_day,
            rate_global_day=s.rate_global_day,
        ),
    ))


@router.get("/healthz", response_model=Health, summary="探活：数据库连通 + 图片目录可写")
async def healthz(request: Request) -> JSONResponse:
    s = deps.get_settings(request)
    database = getattr(request.app.state, "db", None)
    db_ok = await database.ping() if database is not None else False
    media_ok = await storage.writable(s.media_dir)
    ok = db_ok and media_ok
    payload = Health(
        ok=ok,
        db=db_ok,
        media_writable=media_ok,
        admin_enabled=bool(s.admin_token),
        version=__version__,
        uptime_s=round(time.monotonic() - _STARTED),
    )
    # 依赖没就绪要给出非 2xx，否则 nginx / uptime 监控永远绿灯
    return JSONResponse(status_code=200 if ok else 503, content=payload.model_dump())
