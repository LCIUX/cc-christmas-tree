"""配置：全部走环境变量，不用 pydantic-settings。

这层只做"读 env → 校验 → 给默认值"。判断标准是：
服务器上改一个 .env 就能把行为调对，不需要动代码。
"""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        raise RuntimeError(f"环境变量 {name} 必须是整数，现在是 {raw!r}")


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


def sqlalchemy_url(dsn: str) -> str:
    """把 DATABASE_URL 变成 SQLAlchemy 认的带驱动写法。

    约定是：**用户/运维写的是最普通的 libpq 串**（`postgresql://user:pw@host/db`），
    驱动由代码决定，不要求对方知道 `+asyncpg` 这种方言前缀。
    已经写了 `+xxx` 的一律尊重——那说明他是刻意选了别的驱动。

    两种特殊情形要说清：
      * `postgresql://user@/db?host=/var/run/postgresql`（unix socket，pgserver 就给这个）
        改个前缀就能用，SQLAlchemy 会把 host 查询参数转给 asyncpg，实测可连；
      * 纯 libpq 关键字串（`dbname=x user=y`，没有 ://）转不了，直接报错，
        比让 asyncpg 抛一个"找不到主机"的谜之异常好懂得多。
    """
    dsn = (dsn or "").strip()
    if not dsn:
        return ""
    if "://" not in dsn:
        raise RuntimeError(
            "DATABASE_URL 要用 URI 形式（postgresql://user:密码@主机:端口/库名），"
            f"现在是 {dsn[:60]!r}"
        )
    scheme, rest = dsn.split("://", 1)
    if "+" in scheme:                                   # 已经指定了方言，照办
        return dsn
    if scheme not in ("postgres", "postgresql"):
        raise RuntimeError(f"DATABASE_URL 的协议不认识：{scheme!r}（要用 postgresql://）")
    return f"postgresql+asyncpg://{rest}"



@dataclass
class Settings:
    # ---- 数据库 ----
    database_url: str = ""
    pool_min_size: int = 1
    pool_max_size: int = 8
    pool_timeout: int = 10                 # 从池里等连接的超时（秒）
    auto_migrate: bool = True

    # ---- 存储 ----
    data_dir: str = "backend/data"

    # ---- 审核策略 ----
    # 默认 0：上传即公开，事后靠 reject 下架。要改回"先审后发"就设 REQUIRE_APPROVAL=1，
    # 两种模式共用同一套状态机（pending / approved / rejected），不用改代码。
    require_approval: bool = False

    # ---- 鉴权 ----
    admin_token: str = ""                  # 空 = 管理接口整体 503（fail-safe，不是放开）

    # ---- 上传约束 ----
    max_upload_bytes: int = 12 * 1024 * 1024
    image_max_side: int = 1600
    image_min_side: int = 128
    image_max_pixels: int = 40_000_000
    webp_quality: int = 78
    thumb_max_side: int = 480
    text_max_len: int = 500
    nickname_max_len: int = 32

    # ---- 配额 ----
    rate_ip_day: int = 20
    rate_global_day: int = 300

    # ---- 网络与其它 ----
    behind_proxy: bool = True
    cors_origins: str = ""
    public_base_url: str = ""
    preview_ttl: int = 900
    site_name: str = "tingting-giftwall"

    def __post_init__(self) -> None:
        self.media_dir = os.path.join(self.data_dir, "media")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


def load_settings() -> Settings:
    """从环境变量构造 Settings。

    缺 DATABASE_URL 不在这里报错——导入 app 对象（跑 lint、看 --help、跑单测的收集阶段）
    都不该因为没配库而炸；真正要连库的时候再由 db 层明确拒绝。
    """
    s = Settings(
        database_url=os.environ.get("DATABASE_URL", "").strip(),
        pool_min_size=_int("POOL_MIN_SIZE", 1),
        pool_max_size=_int("POOL_MAX_SIZE", 8),
        pool_timeout=_int("POOL_TIMEOUT", 10),
        auto_migrate=_bool("AUTO_MIGRATE", True),
        data_dir=os.environ.get("DATA_DIR", "backend/data").strip() or "backend/data",
        require_approval=_bool("REQUIRE_APPROVAL", False),
        admin_token=os.environ.get("ADMIN_TOKEN", "").strip(),
        max_upload_bytes=_int("MAX_UPLOAD_BYTES", 12 * 1024 * 1024),
        image_max_side=_int("IMAGE_MAX_SIDE", 1600),
        image_min_side=_int("IMAGE_MIN_SIDE", 128),
        image_max_pixels=_int("IMAGE_MAX_PIXELS", 40_000_000),
        webp_quality=_int("WEBP_QUALITY", 78),
        thumb_max_side=_int("THUMB_MAX_SIDE", 480),
        text_max_len=_int("TEXT_MAX_LEN", 500),
        nickname_max_len=_int("NICKNAME_MAX_LEN", 32),
        rate_ip_day=_int("RATE_IP_DAY", 20),
        rate_global_day=_int("RATE_GLOBAL_DAY", 300),
        behind_proxy=_bool("BEHIND_PROXY", True),
        cors_origins=os.environ.get("CORS_ORIGINS", "").strip(),
        public_base_url=os.environ.get("PUBLIC_BASE_URL", "").strip(),
        preview_ttl=_int("PREVIEW_TTL", 900),
        site_name=os.environ.get("SITE_NAME", "tingting-giftwall").strip(),
    )
    if s.pool_max_size < s.pool_min_size:
        raise RuntimeError("POOL_MAX_SIZE 不能小于 POOL_MIN_SIZE")
    if s.image_min_side >= s.image_max_side:
        raise RuntimeError("IMAGE_MIN_SIDE 必须小于 IMAGE_MAX_SIDE")
    return s


_cache: Settings | None = None


def get_settings() -> Settings:
    global _cache
    if _cache is None:
        _cache = load_settings()
    return _cache


def reset_cache() -> None:
    """测试里改完环境变量要调一下，否则拿到的还是旧 Settings。"""
    global _cache
    _cache = None


def public_snapshot() -> dict:
    """给 healthz / 文档用的配置快照，绝不含令牌与数据库口令。"""
    s = asdict(get_settings())
    s["database_url"] = _mask_dsn(s["database_url"])
    s["admin_token"] = "***set***" if s["admin_token"] else ""
    s.pop("media_dir", None)
    return s


def _mask_dsn(dsn: str) -> str:
    if "@" not in dsn:
        return dsn
    head, tail = dsn.split("@", 1)
    if ":" in head:
        proto_user, _ = head.rsplit(":", 1)
        head = f"{proto_user}:***"
    return f"{head}@{tail}"
