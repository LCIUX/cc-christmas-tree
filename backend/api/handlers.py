"""全局异常处理：把各种异常统一成 {"error": {...}} 这个形状。

为什么值得单独一层：错误响应格式是对外契约的一部分。
FastAPI 默认的 422 结构（detail 里塞 loc 数组）不适合直接给手机端用户看，
也不适合让前端写解析——所以在这里一次性翻译成"人话 + 结构化 detail"。

顺带两个安全默认：所有错误响应都带 X-Content-Type-Options: nosniff，
未处理异常只回"服务器内部错误"，堆栈留在日志里。
"""
from __future__ import annotations

import logging

import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend import __version__
from backend.core import errors

logger = logging.getLogger("giftwall.api")

BASE_HEADERS = {"X-Content-Type-Options": "nosniff"}


def register(app: FastAPI) -> None:
    # Starlette 自己发的 404 / 405（路径打错、方法不对）默认体是 {"detail": "Not Found"}，
    # 和文档承诺的 {"error": {...}} 不是一个形状。前端按信封写解析，
    # 就会被这种"只有边角情况不一样"的响应刺到，所以在这里统一翻译过来。
    _CODE_BY_STATUS = {400: "bad_request", 401: "unauthorized", 403: "forbidden",
                       404: "not_found", 405: "method_not_allowed",
                       413: "payload_too_large", 422: "unprocessable",
                       429: "rate_limited", 503: "service_unavailable"}

    @app.exception_handler(StarletteHTTPException)
    async def _starlette_http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _CODE_BY_STATUS.get(exc.status_code, "internal_error")
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": code, "message": str(exc.detail)}},
            headers={**BASE_HEADERS, **(exc.headers or {})},
        )

    @app.exception_handler(errors.ApiError)
    async def _api_error(request: Request, exc: errors.ApiError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content=exc.to_payload(),
                            headers={**BASE_HEADERS, **exc.headers})

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        items = exc.errors() or []
        first = items[0] if items else {}
        field = ".".join(str(p) for p in first.get("loc", ()) if p not in ("body", "form"))
        return JSONResponse(
            status_code=422,
            content=errors.Unprocessable(
                f"请求参数不对：{field or '(未指明)'} — {first.get('msg', '格式错误')}",
                detail={"fields": [
                    {"field": ".".join(str(p) for p in e.get("loc", ())),
                     "msg": e.get("msg")}
                    for e in items[:8]
                ]},
            ).to_payload(),
            headers=BASE_HEADERS,
        )

    @app.exception_handler(psycopg.errors.UniqueViolation)
    async def _unique(request: Request, exc: Exception) -> JSONResponse:
        # 两个人同时传同一张图时，service 里的查重会双双放行，库里的唯一索引才是最后那道闸
        logger.info("撞唯一索引：%s", exc)
        return JSONResponse(status_code=409,
                           content=errors.DuplicateImage("这张图已经在墙上了").to_payload(),
                           headers=BASE_HEADERS)

    @app.exception_handler(psycopg.Error)
    async def _db_error(request: Request, exc: psycopg.Error) -> JSONResponse:
        logger.exception("数据库出错")
        return JSONResponse(status_code=503,
                           content=errors.ServiceUnavailable("服务暂时不可用，请稍后再试").to_payload(),
                           headers=BASE_HEADERS)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("未处理异常 path=%s", request.url.path)
        return JSONResponse(status_code=500,
                           content={"error": {"code": "internal_error",
                                              "message": "服务器内部错误",
                                              "version": __version__}},
                           headers=BASE_HEADERS)
