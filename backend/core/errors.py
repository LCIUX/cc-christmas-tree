"""统一错误类型。

`ApiError` 是业务层唯一允许往上抛的异常：带 HTTP 状态、带稳定 code、带能直接序列化的 payload。
业务代码里不许出现 HTTPException——那会让"这个错该返回什么码"散落到各处，
测试也没法断言（断言 message 文案是最脆的测试，断言 code 才是稳的）。

响应体固定：{"error": {"code": "...", "message": "...", "detail": {...}}}
"""
from __future__ import annotations


class ApiError(Exception):
    status = 500
    code = "internal_error"

    def __init__(self, message: str = "", detail: dict | None = None,
                 headers: dict | None = None):
        super().__init__(message or self.code)
        self.message = message or self.code
        self.detail = detail or {}
        self.headers = headers or {}

    def to_payload(self) -> dict:
        err: dict = {"code": self.code, "message": self.message}
        if self.detail:
            err["detail"] = self.detail
        return {"error": err}


class BadRequest(ApiError):
    """调用方式不对：什么都没传、状态值非法。"""
    status, code = 400, "bad_request"


class Unauthorized(ApiError):
    """没带令牌或令牌不对。"""
    status, code = 401, "unauthorized"


class Forbidden(ApiError):
    """令牌对但东西不是你的（预览签名无效）。"""
    status, code = 403, "forbidden"


class NotFound(ApiError):
    """不存在，或存在但对外不可见（pending/rejected 一律走这个，别用 403 泄漏"它在"）。"""
    status, code = 404, "not_found"


class Conflict(ApiError):
    status, code = 409, "conflict"


class DuplicateImage(Conflict):
    code = "duplicate_image"


class PayloadTooLarge(ApiError):
    status, code = 413, "payload_too_large"


class UnsupportedMediaType(ApiError):
    status, code = 415, "unsupported_media_type"


class Unprocessable(ApiError):
    """能收到但不能要：解码失败、太小、超长。"""
    status, code = 422, "unprocessable"


class RateLimited(ApiError):
    status, code = 429, "rate_limited"


class ServiceUnavailable(ApiError):
    """依赖没就绪（没配 ADMIN_TOKEN、连不上库、库里有记录但文件丢了）。"""
    status, code = 503, "service_unavailable"
