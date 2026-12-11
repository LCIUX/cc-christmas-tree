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


SSL_MODES = ("disable", "allow", "prefer", "require", "verify-ca", "verify-full")
# 默认**不干预**：实测 asyncpg 0.30.0 与 0.31.0 在不给 ssl 参数时都会自己先发 SSLRequest
# （等价 libpq 的 prefer），所以我们不该悄悄替驱动改这个决定。
# 留这一项只是为了"协商不上时有个能拧的螺丝"，见下面 sqlalchemy_url 的说明。
DB_SSL_DEFAULT = ""


def sqlalchemy_url(dsn: str, ssl: str | None = None) -> str:
    """把 DATABASE_URL 变成 SQLAlchemy 认的带驱动写法；要拧 TLS 时才补 `ssl=`。

    约定是：**用户/运维写的是最普通的 libpq 串**（`postgresql://user:pw@host/db`），
    驱动由代码决定，不要求对方知道 `+asyncpg` 这种方言前缀。
    已经写了 `+xxx` 的一律尊重——那说明他是刻意选了别的驱动。

    `DB_SSL` 这一项是 2026-12-10 用户机器上连不上库时加的，症状长这样：
    `asyncpg.exceptions.ConnectionDoesNotExistError: connection was closed in the middle of
    operation`，Windows 的 proactor 循环在上面再叠一层 `WinError 64 指定的网络名不再可用`，
    而同一个 DSN 用 psycopg3 是连得上的。
    **我第一个怀疑是"asyncpg 默认不发 SSLRequest"——拿真库验过，不成立**：
    用一个故意"只接受加密连接"的转发器（收到 SSLRequest 回 S 并做 TLS，收到明文启动包直接关掉）
    试了 asyncpg 0.30.0 和 0.31.0：不给 ssl 参数时它**先发的是 SSLRequest**，
    只有显式 `ssl='disable'` 才发明文启动包。所以这里不改驱动的默认行为，只留螺丝，
    免得下一个读代码的人以为"这里以前埋着那个 bug"。
    真要查的是 **SSLRequest 之后**发生了什么，跑 `dev\\dbcheck.py`（双击 `dev\\dbcheck.bat`）：
    它把库对 SSLRequest 的回答、明文启动包收不收、每种 ssl 模式各自的结果一次打全。
    **这台机器上最后的答案根本不是 TLS**：是目标库 `mytree` 不存在，而 PG "发完 FATAL 就关连接"
    在 Windows 上会把那条消息吞掉（`psql` 能看到 `数据库 "mytree" 不存在`）。所以别照着这一项去猜库名/权限
    的问题——建库这件事交给 `main.py`，它先连维护库问 `pg_database`，不读错误文本。
    常见三种落法：库支持 TLS 但握手在 Python 这边失败 -> `DB_SSL=disable`（本机回环走明文，
    自己权衡）；库要求必须加密 -> `DB_SSL=require`；PG 18 开了 direct TLS 协商 ->
    驱动这层拧不动，得回头看服务端的 `ssl_negotiation`。

    两种情形即使配了也不注入：
      * unix socket（`postgresql://user@/db?host=/var/run/postgresql`，pgserver 给的就是这种）：
        本地套接字上 TLS 没有意义，写上去只会让人以为链路是加密的；
      * URL 里已经写了 `ssl=` 或 libpq 拼法的 `sslmode=`：照办（后者会被翻译成 `ssl`，
        因为 asyncpg 只认 `ssl` 这个名字，留着 `sslmode` 它当成未知参数）。

    纯 libpq 关键字串（`dbname=x user=y`，没有 `://`）转不了，直接报错，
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
    driver, _, dialect = scheme.partition("+")
    if driver not in ("postgres", "postgresql"):
        raise RuntimeError(f"DATABASE_URL 的协议不认识：{scheme!r}（要用 postgresql://）")
    dialect = dialect or "asyncpg"
    url = f"postgresql+{dialect}://{rest}"
    if ssl is None:
        # 默认值也认环境变量：`sqlalchemy_url` 是所有入口（Database / alembic env.py /
        # tests/dbprobe / db/migrations.current_revision）唯一共用的那条路，
        # 只在 Database 里读 DB_SSL 会让"应用连得上、alembic 连不上"这种分裂状态再次出现。
        ssl = os.environ.get("DB_SSL", DB_SSL_DEFAULT)
    mode = ssl.strip().lower()
    if dialect == "asyncpg":
        # 即使 mode 为空也要走一趟：`sslmode=`（libpq 拼法）asyncpg 根本不认，
        # 不翻译的话它会被当成未知参数，报错信息里连"ssl"两个字都不出现。
        url = _with_ssl(url, mode)
    return url


def _with_ssl(url: str, mode: str = "") -> str:
    """`sslmode=` 一律翻译成 asyncpg 认的 `ssl=`；`mode` 非空且 URL 里没写时才补上它。

    unix socket（authority 里没 host，或查询参数 `host=` 是个路径）原样返回：
    本地套接字上写 TLS 只会让人误以为链路加密了。
    """
    from urllib.parse import parse_qsl, urlsplit, urlunsplit

    if mode and mode not in SSL_MODES:
        raise RuntimeError(
            f"DB_SSL 只能是 {' / '.join(SSL_MODES)}（或留空表示不干预），现在是 {mode!r}")
    parts = urlsplit(url)
    query = parse_qsl(parts.query, keep_blank_values=True)
    keys = {k.lower() for k, _ in query}
    host = (parts.hostname or "").strip()
    socket_dir = dict((k.lower(), v) for k, v in query).get("host", "")
    if not host or socket_dir.startswith("/"):
        return url                                  # unix socket
    if "sslmode" in keys and "ssl" not in keys:     # libpq 拼法 → asyncpg 的那个名字
        fixed = "&".join(f"ssl={v}" if k.lower() == "sslmode" else f"{k}={v}"
                         for k, v in query)
        return urlunsplit((parts.scheme, parts.netloc, parts.path, fixed, parts.fragment))
    if "ssl" in keys or not mode:                   # 人家写了就以人家为准
        return url
    tail = f"{parts.query}&ssl={mode}" if parts.query else f"ssl={mode}"
    return urlunsplit((parts.scheme, parts.netloc, parts.path, tail, parts.fragment))



@dataclass
class Settings:
    # ---- 数据库 ----
    database_url: str = ""
    db_ssl: str = DB_SSL_DEFAULT           # asyncpg 的 TLS 协商：留空 = 完全不发 SSLRequest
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
    # 0 = 不限长（2026-12-11 用户："不需要设置上限"）。DB 里 body 是 Text，本来就没列宽限制；
    # 最外层还剩 nginx 的 client_max_body_size 14m 兜着，不至于让人拿几 MB 的字符串灌库。
    # 要收回来就在这里或 .env 里填一个正数（TEXT_MAX_LEN=500）。
    text_max_len: int = 0
    nickname_max_len: int = 32

    # ---- 配额 ----
    # 两道闸默认都关（0 = 不限，2026-12-11 用户："不需要设置上限"，他截图里那条
    # "你今天提交得太多了，歇一天再来吧"就是第一道闸）。
    # 关掉的代价写清楚：脚本或别人转发链接后可以不停往墙上灌，只能靠他自己在后台删。
    # 想开回来填正数即可（RATE_IP_DAY=20 / RATE_GLOBAL_DAY=300），代码不用动。
    rate_ip_day: int = 0
    rate_global_day: int = 0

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
        db_ssl=os.environ.get("DB_SSL", DB_SSL_DEFAULT).strip().lower(),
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
        text_max_len=_int("TEXT_MAX_LEN", 0),
        nickname_max_len=_int("NICKNAME_MAX_LEN", 32),
        rate_ip_day=_int("RATE_IP_DAY", 0),
        rate_global_day=_int("RATE_GLOBAL_DAY", 0),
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
    if s.db_ssl and s.db_ssl not in SSL_MODES:
        # 在这里拦而不是等 asyncpg 抛：它报的是 "sslmode parameter must be one of …"，
        # 而人是在 `main.py` 的启动日志里看这行，上下文全丢了
        raise RuntimeError(f"DB_SSL 不认识 {s.db_ssl!r}，可用：{' / '.join(SSL_MODES)}（或留空）")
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
