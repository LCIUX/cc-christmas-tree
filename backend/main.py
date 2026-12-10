"""应用装配（ASGI 入口）。

    uvicorn --app-dir . backend.main:app          # 或 cd 到仓库根跑
    python -m backend.cli serve                    # 带配置自检的本地起法

启动顺序（lifespan）：建连接池 → 跑迁移 → 确认图片目录可写 → 收请求。
关服时只回收自己创建的池；测试注入进来的库不动它，免得互相踩。

/auto_migrate：默认开。生产上迁移跟着发布走，比"上线后手工跑一条命令"少一个失败点。
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend import __version__
from backend.api import handlers
from backend.api.routers import admin, media, public, system
from backend.core.config import Settings, get_settings
from backend.db.base import Database
from backend.utils import images as image_utils
from backend.utils import storage

logger = logging.getLogger("giftwall.main")

API_PREFIX = "/api"

DESCRIPTION = (
    "圣诞礼物站的公开祝福接口。\n\n"
    "**两个上传入口**：`POST /api/uploads`（multipart，一张图）与 "
    "`POST /api/texts`（JSON，一段文字）。\n\n"
    "**默认可见性**：上传即公开，成功是 201 + `Location`；后台的动作是下架"
    "（`reject`），不是放行。把 `REQUIRE_APPROVAL=1` 就翻回「先审后发」："
    "上传先进 `pending`，对外一律不可见，`approve` 才上墙。\n\n"
    "**图片**：服务端重编码成 WebP，不保留原图、不写任何元数据（机型、时间、GPS 都会被剥掉），"
    "文件名是内容的 sha1，所以 URL 不可变、可以放心缓存一年。\n\n"
    "**配额**：单 IP 每天 RATE_IP_DAY 条、全站每天 RATE_GLOBAL_DAY 条，滚动 24 小时窗口。"
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    s: Settings = app.state.settings
    # Pillow 的解压炸弹阈值是进程级全局，只能在这里设一次（详见 utils/images.py 的注释）
    image_utils.configure_limits(s.image_max_pixels)
    owns_db = app.state.db is None
    if owns_db:
        app.state.db = Database.from_settings(s)
        await app.state.db.open()
        if s.auto_migrate:
            applied = await app.state.db.migrate()
            logger.info("迁移：%s", ", ".join(applied) if applied else "无待执行")
    await storage.ensure(s.media_dir)
    logger.info("祝福墙后端 %s 就绪｜data=%s｜admin=%s｜配额 %s/%s 条每天",
                __version__, s.data_dir, "on" if s.admin_token else "OFF",
                s.rate_ip_day, s.rate_global_day)
    try:
        yield
    finally:
        if owns_db and app.state.db is not None:
            await app.state.db.close()
            app.state.db = None


def create_app(settings: Settings | None = None,
               database: Database | None = None) -> FastAPI:
    s = settings or get_settings()
    app = FastAPI(
        title="祝福墙 API",
        version=__version__,
        description=DESCRIPTION,
        docs_url=f"{API_PREFIX}/docs",
        openapi_url=f"{API_PREFIX}/openapi.json",
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.settings = s
    app.state.db = database

    if s.cors_origin_list:
        # 同源部署不该配 CORS；配了就要老实列来源，绝不用 "*"（后台接口带 Bearer）
        app.add_middleware(
            CORSMiddleware,
            allow_origins=s.cors_origin_list,
            allow_credentials=False,
            allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type"],
        )

    app.include_router(system.router, prefix=API_PREFIX)
    app.include_router(public.router, prefix=API_PREFIX)
    app.include_router(media.router, prefix=API_PREFIX)
    app.include_router(admin.router, prefix=f"{API_PREFIX}/admin")
    handlers.register(app)
    return app


app = create_app()
