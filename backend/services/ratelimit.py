"""提交配额。

两道闸，都在写库之前查：
  * 单 IP 每天 RATE_IP_DAY 条——挡脚本；
  * 全站每天 RATE_GLOBAL_DAY 条——挡"墙被灌满"，也给自己一个明确预期。

窗口是滚动 24 小时，不是自然日，这样跨零点不会突然重置一次。
命中给 429 + Retry-After（还要多久滑出窗口），前端能照实倒计时。

这不是安全边界：X-Forwarded-For 能伪造（所以只有 BEHIND_PROXY=1 时才信它）。
真要硬控量得在 nginx limit_req 再压一层。
"""
from __future__ import annotations

from backend.core import errors
from backend.core.config import Settings
from backend.crud import counters

DAY_SECONDS = 86400


async def check(database, s: Settings, ip: str | None) -> None:
    if s.rate_ip_day > 0 and ip:
        n = await counters.count_window(database, ip=ip, seconds=DAY_SECONDS)
        if n >= s.rate_ip_day:
            wait = await counters.retry_after(database, ip=ip, seconds=DAY_SECONDS)
            raise errors.RateLimited(
                "你今天提交得太多了，歇一天再来吧",
                detail={"scope": "ip", "limit": s.rate_ip_day, "count": n},
                headers={"Retry-After": str(max(60, wait))},
            )

    if s.rate_global_day > 0:
        n = await counters.count_window(database, ip=None, seconds=DAY_SECONDS)
        if n >= s.rate_global_day:
            wait = await counters.retry_after(database, ip=None, seconds=DAY_SECONDS)
            raise errors.RateLimited(
                "今天全站的祝福位已经用完了，请明天再来",
                detail={"scope": "global", "limit": s.rate_global_day, "count": n},
                headers={"Retry-After": str(max(60, wait))},
            )
