"""FastAPI 依赖：设置、库、管理鉴权、客户端 IP。

依赖层是 api 层唯一允许"伸手进 request"的地方；service 层只收普通参数。
"""
from __future__ import annotations

import ipaddress

from fastapi import Request

from backend.core import errors
from backend.core.config import Settings
from backend.core.security import check_bearer
from backend.db.base import Database

DB_UNAVAILABLE = "数据库不可用（healthz 看 db 字段）"
# 认不出来源时用的哨兵地址：所有"匿名"提交共享一份额度，不是各给一份
UNKNOWN_IP = "0.0.0.0"


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Database:
    database = getattr(request.app.state, "db", None)
    if database is None:
        raise errors.ServiceUnavailable(DB_UNAVAILABLE)
    return database


def require_admin(request: Request) -> None:
    """后台鉴权：Authorization: Bearer <ADMIN_TOKEN>。

    ADMIN_TOKEN 没配时返回 503 而不是放行——配置漏了要 loudly fail。
    """
    s = get_settings(request)
    if not s.admin_token:
        raise errors.ServiceUnavailable("ADMIN_TOKEN 未配置，管理接口已关闭")
    if not check_bearer(request.headers.get("authorization"), s.admin_token):
        raise errors.Unauthorized(
            "需要 Authorization: Bearer <admin token>，且令牌要正确",
            headers={"WWW-Authenticate": "Bearer"},
        )


def client_ip(request: Request) -> str:
    """限流与留档用的来源 IP，永远返回一个能写进 inet 列的字符串。

    三条都要顾到：
      1. 只有 BEHIND_PROXY=1（nginx 在前面）才信 X-Forwarded-For，
         否则本地直连时客户端自己塞一个头就能无限换 IP 绕限流；
      2. 只取第一个跳，不做"挑一个看起来合法的"——
         攻击者只要在 XFF 里塞 "garbage, 1.2.3.4" 就能让请求被记成别人的 IP；
      3. 值必须过 ipaddress 校验。库里 source_ip 是 inet，
         TestClient 的对端叫 "testclient"、代理后面也可能冒出乱码，
         直接写进去就是 InvalidTextRepresentation → 整个提交接口 500。
    """
    s = get_settings(request)
    if s.behind_proxy:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            first = forwarded.split(",")[0].strip()
            return _normalize_ip(first)
    peer = request.client.host if request.client else ""
    return _normalize_ip(peer)


def _normalize_ip(value: str) -> str:
    """合法就原样（截 64 字符），不合法归到 UNKNOWN_IP 这个桶里。

    归到同一个已知桶是 fail-closed：认不出来源的人共享一份额度，
    而不是每人一份"匿名额度"。
    """
    try:
        return str(ipaddress.ip_address(value.strip()))[:64]
    except ValueError:
        return UNKNOWN_IP


def user_agent(request: Request) -> str | None:
    raw = request.headers.get("user-agent", "")
    return raw[:256] or None
