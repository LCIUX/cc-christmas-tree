"""令牌校验与待审图片的预览签名。

ADMIN_TOKEN 校验放这里，HTTP 依赖（api/deps.py）只负责"从请求里取头"，
具体比不比较怎么比较属于安全逻辑，不该散在路由里。

预览签名解决的问题：pending 内容对外不可见，但后台审核页要用 <img> 看到它，
而 <img> 带不了 Authorization 头 → 给 (sha1, 过期时间) 签一个短令牌。
密钥派生自 ADMIN_TOKEN，所以轮换令牌会顺带作废所有已发出的预览链接。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time

_PREFIX = b"giftwall-preview-v1"


def check_bearer(header: str | None, expected: str) -> bool:
    """定长比较，防时序侧信道；scheme 不区分大小写。"""
    if not header or not expected:
        return False
    scheme, _, supplied = header.partition(" ")
    if scheme.lower() != "bearer":
        return False
    return secrets.compare_digest(supplied.strip(), expected)


def _key(admin_token: str) -> bytes:
    return hashlib.sha256(_PREFIX + b"|" + admin_token.encode("utf-8")).digest()


def _sig(key: bytes, sha1: str, exp: int) -> str:
    digest = hmac.new(key, f"{sha1}.{exp}".encode("utf-8"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest[:16]).decode("ascii").rstrip("=")


def preview_token(sha1: str, admin_token: str, ttl: int = 900) -> str:
    exp = int(time.time()) + max(30, ttl)
    return f"{exp}.{_sig(_key(admin_token), sha1, exp)}"


def verify_preview_token(sha1: str, token: str, admin_token: str) -> bool:
    if not admin_token or not token or "." not in token:
        return False
    raw_exp, _, raw_sig = token.partition(".")
    try:
        exp = int(raw_exp)
    except ValueError:
        return False
    if exp < int(time.time()):
        return False
    return hmac.compare_digest(_sig(_key(admin_token), sha1, exp), raw_sig)
