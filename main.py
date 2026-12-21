#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
跑起来之后一共有三样东西，都在这个进程管下：

  1. PostgreSQL 16      pgserver 内嵌的二进制，数据在 .devdb/（不用装数据库、不用 docker）
                        —— DB_MODE=external 使用自备库，embedded 每次启动内嵌库
  2. FastAPI 接口        python -m uvicorn backend.main:app  ->  http://127.0.0.1:8000
  3. 静态站 + /api 反代   http://127.0.0.1:8765/  ← 打开这个网址看页面

停止：在这个窗口按 Ctrl+C（PyCharm 里点红色 Stop）。三样一起停，数据留在 .devdb/。

为什么 3 要自己搭一层反代，而不是让页面直接打 :8000：
那样前端用的就是它上线后的默认值 apiBase = "/api"（同源），本地跑的路径和将来 nginx
之后的完全一样；否则"跨端口 + CORS"这条分支只在你这台机器上生效，等于没测。

命令行参数全部可选，直接 Run 就用默认值：
    --open              启动完成后自动打开浏览器（dev\\start.bat 会带这个；自己反复重跑时别带，
                        否则每跑一次多开一个标签页）
    --no-site           只起数据库 + 接口（页面用别的方式发）
    --reload            uvicorn 热重载后端代码
    --migrate           启动前显式跑一次迁移并把 SQL 结果打出来（平时由 AUTO_MIGRATE 在进程内做）
    --reset             将默认内嵌库和上传目录移到 .dev-backups，再从空库启动
    --keep-db           退出时不关内嵌 PostgreSQL，方便另一个终端继续用 backend.cli
    --site-port / --api-port / --db-dir / --media-dir  换端口和目录
    --local-only        静态站只听 127.0.0.1（手机就连不上）

控制台打印刻意避开 emoji 和箭头：cmd 默认 cp936，那些字符会乱码甚至抛 UnicodeEncodeError。
中文本身没问题（两个控制台都能显示）。
"""
from __future__ import annotations

import argparse
import asyncio
import atexit
import json
import logging
import mimetypes
import os
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from backend.core.logging_config import SERVER_CONFIG, configure_console

ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"
ENV_FILE = ROOT / "backend" / ".env"
RUN_FILE_NAME = "run.json"
DEV_DB = "mytree"            # 内嵌库和"帮你建库"时用的库名，和 backend/.env 保持一致
DEFAULT_DB_SSL = ""            # 与 backend/core/config.py::DB_SSL_DEFAULT 同值：空 = 不干预驱动的 TLS 默认

# 转发时不该原样带过去的头部（逐跳头部 + 会让我们看不明白的两个）
_STRIP_REQ = {"host", "connection", "keep-alive", "content-length", "accept-encoding",
              "proxy-connection", "te", "trailers", "upgrade"}
_STRIP_RESP = {"connection", "keep-alive", "content-length", "transfer-encoding", "upgrade",
               "proxy-authenticate", "proxy-authorization", "date", "server"}

logger = logging.getLogger("giftwall.dev")
log = logger.info


# --------------------------------------------------------------------------- #
#  数据库
# --------------------------------------------------------------------------- #
def read_env_file(path: Path) -> dict:
    from backend.core.envfile import parse
    return parse(path)


def database_mode(cur: dict) -> str:
    mode = cur.get("DB_MODE", "").lower()
    url = cur.get("DATABASE_URL", "")
    if mode not in ("", "embedded", "external"):
        raise ValueError("DB_MODE 只支持 embedded 或 external")
    if mode == "external" and not url:
        raise ValueError("外部数据库需要设置 DATABASE_URL")
    if mode:
        return mode
    if not url:
        return "embedded"
    # 兼容旧启动器生成的 .env。仅识别带生成标记的本地 pgserver 地址。
    if (ENV_FILE.is_file() and ENV_FILE.read_text(encoding="utf-8").startswith("# 本地开发用的配置。")
            and url.startswith(("postgresql://postgres:@127.0.0.1:", "postgresql://postgres:@localhost:",
                                "postgresql://postgres:@/mytree?host="))
            and db_name(url) == DEV_DB and (ROOT / ".devdb" / "PG_VERSION").is_file()):
        return "embedded"
    return "external"


def reset_local(cur: dict, db_dir: Path, data_dir: Path, ports) -> None:
    """重置只归档默认开发数据。路径、运行状态等检查全部通过才开始移动。"""
    if database_mode(cur) != "embedded":
        raise ValueError("外部数据库模式不能使用 --reset")
    db = ROOT / ".devdb"
    data = ROOT / "backend" / "data"
    media = data / "media"
    backups = ROOT / ".dev-backups"
    configured_data = Path(cur.get("DATA_DIR") or data)
    if not configured_data.is_absolute():
        configured_data = ROOT / configured_data
    if (db_dir.resolve() != db or data_dir.resolve() != data or configured_data.resolve() != data
            or any(p.resolve() != p for p in (db, data, media, backups))):
        raise ValueError("--reset 仅适用于默认开发目录，不能使用自定义目录或链接")
    if (db / "postmaster.pid").exists() or not all(port_free(p) for p in ports):
        raise ValueError("请先停止开发服务和内嵌数据库，再执行 --reset")
    if not db.exists() and not media.exists():
        return
    dest = backups / f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns()}"
    dest.mkdir(parents=True)
    log(f"[reset] backup: {dest}")
    if db.exists():
        db.rename(dest / "db")
    try:
        if media.exists():
            media.rename(dest / "media")
    except OSError:
        if (dest / "db").exists():
            (dest / "db").rename(db)
        raise


def pgserver_hint() -> None:
    """pgserver 装不上时的实话：它只发 CPython 3.9-3.12 的 64 位 wheel，没有 sdist。
    所以 3.13+ 或 32 位 Python 上 pip 会报 "from versions: none"——不是网络问题。"""
    bits = struct.calcsize("P") * 8
    log(f"[db] pgserver is unavailable for this interpreter: "
        f"Python {sys.version.split()[0]} ({bits}-bit) at {sys.executable}")
    log("     pgserver ships wheels only for CPython 3.9-3.12, 64-bit, and no sdist,")
    log("     so on 3.13+ / 32-bit Python pip legitimately finds nothing to install.")
    log("     两条路，任选一条：")
    log("     A) 给这个项目单独用 3.12（推荐，改动最小）：")
    log('         winget install -id Python.Python.3.12')
    log('         py -3.12 -m venv .venv')
    log('         .venv\\Scripts\\python.exe -m pip install -r backend\\requirements.txt pgserver')
    log("         然后 PyCharm 把解释器换成 .venv\\Scripts\\python.exe，再 Run main.py")
    log("     B) 装一个真的 PostgreSQL，main.py 就不碰内嵌库了：")
    log('         winget install -id PostgreSQL.PostgreSQL')
    log('         然后在 backend\\.env 里写一行：')
    log(f'         DATABASE_URL=postgresql://postgres:安装时设的密码@127.0.0.1:5432/{DEV_DB}')
    log("         （库不存在时 main.py 会自己建，不用手动跑 psql）")


async def probe_ssl_modes(dsn: str, make_url, create_async_engine, text) -> list[str]:
    """把 disable / prefer / require 各连一次，打印结果，最后给一句"该写哪个"。

    为什么放在 main.py 里而不是让人去跑 dbcheck：**同一条命令就能出答案**才是真有用的诊断。
    `dbcheck.py` 仍然在那儿，它多测了"服务器对 SSLRequest 怎么回答""psycopg 对照"这些
    这一层问不出来的东西。
    三种全失败时**别硬给结论**——那种情况多半与 TLS 无关，说清这点比编一个原因重要。
    """
    ok = []
    for mode in ("disable", "prefer", "require"):
        try:
            eng = create_async_engine(make_url(dsn, mode), pool_size=1, max_overflow=0,
                                      connect_args={"timeout": 6})
            try:
                async with eng.connect() as conn:
                    await conn.execute(text("select 1"))
            finally:
                await eng.dispose()
            log(f"       DB_SSL={mode:<9} 连上了")
            ok.append(mode)
        except Exception as e:
            m = str(e)
            if "does not exist" in m:               # 连上了，只是库还没有——这正是要的结果
                log(f"       DB_SSL={mode:<9} 连上了（库还不存在，main.py 会替你建）")
                ok.append(mode)
            else:
                log(f"       DB_SSL={mode:<9} 连不上：{type(e).__name__} {m[:60]}")
    if not ok:
        log("       三种 TLS 模式都进不去 -> 大概不是加密的事。")
        log("       跑一次 python dev\\dbcheck.py：它会打印服务器对 SSLRequest 的回答、")
        log("       明文启动包收不收、以及 psycopg3 在同一个 DSN 上的对照结果。")
    elif "disable" in ok and len(ok) == 1:
        log("       只有明文连得上 -> 这台库的 TLS 握手在这边过不去（证书/协议版本/密码套件，")
        log("       或者中间有设备在拦）。本机回环上可以先用明文：在 backend\\.env 写 DB_SSL=disable")
        log("       注意：这只在 127.0.0.1 上可接受；库在别的机器上时别这么长期跑。")
    elif "disable" not in ok:
        log(f"       必须加密才连得上（能用的模式：{', '.join(ok)}）-> "
            f"backend\\.env 写 DB_SSL={ok[0]}")
    else:
        log(f"       明文和加密都连得上（{', '.join(ok)}）-> DB_SSL 保持留空就行；"
            "那这次失败另有原因，跑 python dev\\dbcheck.py 看第一段")
    return ok


def _looks_reset(exc: BaseException, msg: str) -> bool:
    """"连接被半路关掉"的几种形状。别只看消息：**TLS 握手过不去时 asyncio/ssl 抛的异常
    `str()` 可能是空的**（实测 `asyncio.IncompleteReadError` 就是），只按文字匹配会静默走不到
    诊断分支——屏幕上只剩一行 `() —— 交给后端报错`，比原来还难查。所以类型名也要看。"""
    names = {type(exc).__name__}
    node, hops = exc, 0
    while node is not None and hops < 6:          # asyncpg 的错常挂在 __cause__/__context__ 里
        node = node.__cause__ or node.__context__
        if node is not None:
            names.add(type(node).__name__)
            hops += 1
    m = msg.lower()
    hit = bool(names & {"ConnectionResetError", "ConnectionAbortedError",
                        "IncompleteReadError", "ConnectionDoesNotExistError",
                        "ConnectionRejectionError"}) or any(
        n.lower().endswith("sslerror") for n in names)
    return hit or any(k in m for k in (
        "closed in the middle of operation", "winerror 64", "errno 64",
        "winerror 10054", "winerror 10053", "errno 10054", "errno 10053",
        "指定的网络名不再可用", "远程主机强迫关闭",
        "server closed the connection unexpectedly", "connection reset by peer"))


def ensure_database(dsn: str, ssl: str | None = None) -> None:
    """用别人的库时先探一次：库不存在就建一个（只建，绝不动已有的东西）。
    这样 B 路线真的只需要一行 DATABASE_URL，不必再教人用 psql。

    连接用的是数据层同一套 SQLAlchemy 异步引擎（asyncpg 驱动），DSN 规矩也复用
    `backend.core.config.sqlalchemy_url` ——**包括 TLS 协商那一条**：库里只留 `hostssl` 时
    明文启动包会被服务器直接关掉，两处规则不一致就会出现"main.py 说连不上、后端却连得上"
    这种最费时间的分裂。万一 backend 那边导入不了（仓库被改坏 / 依赖没装全），
    才退回本文件里那份只换驱动前缀的最小实现。
    """
    try:
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import create_async_engine
    except ImportError:
        return

    try:
        # 注意 sys.path：用 `python 绝对路径/main.py` 跑时脚本目录就在里面，
        # 但从别的目录把工作目录切过去（或 IDE 配得不一样）时不一定在，
        # 那会误报一句"用不了 backend.core.config"，把人带偏到依赖问题上去。
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from backend.core.config import sqlalchemy_url as make_url
    except Exception as e:
        log(f"[db] 用不了 backend.core.config（{str(e)[:90]}），按最普通的 DSN 试")
        make_url = to_asyncpg_url
    url = make_url(dsn, ssl)
    if not url:
        log("[db] DATABASE_URL 不是 URI 形式，main.py 不猜它想连哪个库，交给后端报错")
        return

    async def run() -> None:
        target = db_name(dsn)

        async def connect(url_: str, sql: str | None = None, params: dict | None = None,
                          fetch: bool = False, autocommit: bool = False):
            """开一条一次性连接跑一句 SQL，回来就 dispose。

            `fetch` 必须显式给：对 `CREATE DATABASE` 这种没有结果集的语句调 `.scalar()`
            会抛 `ResourceClosedError`（语句其实**已经执行了**，只是返回值读不到），
            于是屏幕上报"建库失败"而库其实建好了——这种"报错但事情成了"最坑。
            """
            kw = {"pool_size": 1, "max_overflow": 0, "connect_args": {"timeout": 6}}
            if autocommit:
                kw["isolation_level"] = "AUTOCOMMIT"
            eng = create_async_engine(url_, **kw)
            try:
                async with eng.connect() as conn:
                    if sql is None:
                        await conn.execute(text("select 1"))
                        return None
                    result = await conn.execute(text(sql), params or {})
                    return result.scalar() if fetch else None
            finally:
                await eng.dispose()

        async def explain(exc: Exception, stage: str) -> None:
            """连不上时按能确定地说一句话，别让人对着 traceback 猜。"""
            msg = str(exc)
            low = msg.lower()
            if "no pg_hba.conf entry" in low:
                logger.error(f"[数据库] {stage}：服务器说 pg_hba.conf 没放行这个来源/这种连接方式。")
                log("       改库那边的 pg_hba.conf（改完 reload），代码这边没有开关。")
            elif "password authentication failed" in low or "28p01" in low:
                logger.error(f"[数据库] {stage}：用户名或密码不对，检查 backend\\.env 里的 DATABASE_URL")
            elif "refused" in low or "could not connect" in low or "No such file" in low:
                logger.error(f"[数据库] {stage}：连不上那个地址 —— PostgreSQL 服务大概没在跑，"
                    "services.msc 里找 postgresql-x64-* 启动它")
            elif _looks_reset(exc, msg):
                logger.error(f"[数据库] {stage}：连接被半路关掉了。这种形状有两条常见出路，")
                log("       一条是 TLS 协商，一条是**服务器发完 FATAL 立刻关连接、客户端没读到那条消息**")
                log("       （Windows 上 proactor 会把它报成 WinError 64 / connection was closed）。")
                log("       所以下面先试 TLS 三种模式，再按维护库的结果判断是不是前者：")
                await probe_ssl_modes(dsn, make_url, create_async_engine, text)
            else:
                # 带上异常类名：握手失败那类异常 `str()` 可能是空的，
                # 只印消息就成了一行空白，比原来更难查
                logger.error(f"[数据库] {stage}：{type(exc).__name__}: {msg[:140]}")

        # ---- 顺序是关键 ----
        # 先问**维护库**（`postgres` 一定在），而不是"连目标库、读它报的错"。
        # 用户机器上实测：psql 明明收到了 `致命错误: 数据库 "mytree" 不存在`，
        # asyncpg 看到的却只有 "connection was closed in the middle of operation"——
        # 服务器发完这条 FATAL 就关连接，Windows 的 proactor 竞态把消息吞了。
        # 所以"靠错误文本判断库在不在"在这台机器上根本不成立，改成靠 pg_database 查。
        maint = swap_db(url, "postgres")
        try:
            exists = await connect(maint, "select 1 from pg_database where datname = :d",
                                   {"d": target}, fetch=True)
        except Exception as e:
            await explain(e, "连维护库 postgres 失败")
            log("[db] 这一步失败说明问题在连接层（TLS/密码/端口/pg_hba），与库名无关")
            return

        if not exists:
            try:
                # CREATE DATABASE 不能参数化；库名来自你自己的 DSN，这里只做引号转义
                await connect(maint, 'CREATE DATABASE "{}"'.format(target.replace('"', '""')),
                              autocommit=True)
                log("[数据库] 已创建 %s", target)
            except Exception as e:
                logger.error(f"[数据库] 建库 {target!r} 失败：{type(e).__name__}: {str(e)[:140]}")
                log(f'     手动建一次即可： psql -U postgres -c "CREATE DATABASE {target}"')
                return

        try:
            await connect(url)
        except Exception as e:
            await explain(e, f"维护库连得上、库 {target!r} 也在，但连它失败")
            log("[db] 这种情况一般是**这条库本身的权限**：pg_hba 里 database 那一列没放行，"
                "或者角色对这块库没有 CONNECT。用 psql 复现一次最快："
                f" psql -h 127.0.0.1 -p 5432 -U postgres -d {target}")

    asyncio.run(run())


def to_asyncpg_url(dsn: str, ssl: str | None = None) -> str:
    """postgresql://… → postgresql+asyncpg://…，并按 `backend/core/config.py` 的规矩补 TLS。

    这份只在 `backend.core.config` 导不进来时当备胎用（见 `ensure_database` 的说明），
    所以它必须和那边**行为一致**——`tests/test_config.py` 里有一条拿同一串 DSN
    把两边对着比的用例，改一边不改另一边当场就红。
    返回空串表示"这不是 URI"（纯 libpq 关键字串 main.py 不猜）。
    """
    from urllib.parse import parse_qsl, urlsplit, urlunsplit

    dsn = (dsn or "").strip()
    if "://" not in dsn:
        return ""
    scheme, rest = dsn.split("://", 1)
    driver, _, dialect = scheme.partition("+")
    if driver not in ("postgres", "postgresql"):
        return ""
    dialect = dialect or "asyncpg"
    url = f"postgresql+{dialect}://{rest}"
    if dialect != "asyncpg":
        return url
    mode = (DEFAULT_DB_SSL if ssl is None else ssl).strip().lower()
    parts = urlsplit(url)
    query = parse_qsl(parts.query, keep_blank_values=True)
    keys = {k.lower() for k, _ in query}
    sock = dict((k.lower(), v) for k, v in query).get("host", "")
    if not (parts.hostname or "").strip() or sock.startswith("/"):
        return url                                  # unix socket：TLS 没意义
    if "sslmode" in keys and "ssl" not in keys:     # libpq 拼法翻成 asyncpg 认的名字
        # 就算 mode 是空的也要翻：asyncpg 不认 sslmode，留着它报的是"未知参数"，
        # 一句 ssl 都提不到，最难查
        fixed = "&".join(f"ssl={v}" if k.lower() == "sslmode" else f"{k}={v}"
                         for k, v in query)
        return urlunsplit((parts.scheme, parts.netloc, parts.path, fixed, parts.fragment))
    if "ssl" in keys or not mode:
        return url
    tail = f"{parts.query}&ssl={mode}" if parts.query else f"ssl={mode}"
    return urlunsplit((parts.scheme, parts.netloc, parts.path, tail, parts.fragment))


def db_name(dsn: str) -> str:
    """DSN 里写了哪个库名就用哪个（unix socket 写法 `postgresql://user@/mytree?host=…` 也认）；
    没写就退回默认名。绝不自己发明第三个名字。"""
    from urllib.parse import urlsplit
    return urlsplit(dsn).path.rsplit("/", 1)[-1] or DEV_DB


def swap_db(url: str, name: str) -> str:
    from urllib.parse import urlsplit, urlunsplit
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, f"/{name}", p.query, p.fragment))


def start_pg(args, cur: dict):
    """返回 (dsn, pgserver 对象或 None)。pgserver 起不来时给一条人能执行的退路。"""
    if database_mode(cur) == "external":
        log("[数据库] 连接外部 PostgreSQL")
        # DB_SSL 未设置时交给驱动
        ensure_database(cur["DATABASE_URL"], cur.get("DB_SSL"))
        return cur["DATABASE_URL"], None

    try:
        import pgserver
    except ImportError:
        pgserver_hint()
        sys.exit(2)

    pgdir = Path(args.db_dir).resolve()
    pgdir.mkdir(parents=True, exist_ok=True)
    log("[数据库] 启动内嵌 PostgreSQL 16")
    srv = pgserver.get_server(str(pgdir), cleanup_mode=None if args.keep_db else "stop")
    try:
        ensure_database(srv.get_uri(DEV_DB), cur.get("DB_SSL"))
    except BaseException:
        srv.cleanup()
        raise
    return srv.get_uri(DEV_DB), srv


def ensure_env_file(cur: dict, dsn: str, token: str, data_dir: str) -> None:
    """只更新启动器生成的内嵌库地址，已有外部配置和手写文件保持原样。"""
    if ENV_FILE.exists():
        if database_mode(cur) != "embedded":
            return
        source = ENV_FILE.read_text(encoding="utf-8")
        if not source.startswith("# 本地开发用的配置。"):
            return
        if cur.get("DATABASE_URL") and not cur["DATABASE_URL"].startswith("postgresql://postgres:@"):
            return  # 用户已把生成的地址改成自备库，保留其凭据。
        lines = source.splitlines(keepends=True)
        for i, line in enumerate(lines):
            if line.startswith("DATABASE_URL="):
                lines[i] = f"DATABASE_URL={dsn}\n"
                if not any(entry.startswith("DB_MODE=") for entry in lines):
                    lines.insert(i, "DB_MODE=embedded\n")
                break
        updated = "".join(lines)
        if updated != source:
            tmp = ENV_FILE.with_suffix(".env.tmp")
            tmp.write_text(updated, encoding="utf-8")
            tmp.replace(ENV_FILE)
        return
    head = ("# 本地开发用的配置。这个文件在 .gitignore 里，不会进仓库。\n"
            "# 键的完整列表见 backend/.env.example。\n")
    vals = {"DB_MODE": "embedded", "DATABASE_URL": dsn, "ADMIN_TOKEN": token, "DATA_DIR": data_dir,
            "DB_SSL": DEFAULT_DB_SSL,      # 写出来是为了让人看得见这个开关（内嵌库是
                                           # unix socket，这一项在那条路上不起作用）
            "AUTO_MIGRATE": "1", "SITE_NAME": "christmas-dev", "REQUIRE_APPROVAL": "0"}
    ENV_FILE.write_text(head + "\n" + "".join(f"{k}={v}\n" for k, v in vals.items()),
                        encoding="utf-8")
    log("[配置] 已生成 %s", ENV_FILE.relative_to(ROOT))


def backend_env(cur: dict, dsn: str, token: str, data_dir: str) -> dict:
    """给 uvicorn 子进程的环境：先按 `backend/.env` 铺一层，再用"只有 main.py 知道的事"覆盖。

    这里以前只转六个键，后果是**你在 .env 里写的其它配置对服务不生效**——
    `DB_SSL`、`RATE_IP_DAY`、`REQUIRE_APPROVAL`、`CORS_ORIGINS` 都会被静静吃掉，
    而 `backend.cli` 那条路反而读得到（它自己解析 .env）。这种"配了没反应"最难查，
    所以改成整份透传，只有下面几项由启动器说了算。
    """
    env = dict(os.environ)
    env.update(cur)
    env["DATABASE_URL"] = dsn                  # 可能是内嵌库给的，不是文件里那行
    env["DATA_DIR"] = data_dir                 # 来自 --media-dir
    env["BEHIND_PROXY"] = "1"                  # 本地那个 dev 服务器确实是反代
    env["ADMIN_TOKEN"] = token                 # 文件里有就是文件里那个
    env.setdefault("AUTO_MIGRATE", "1")        # 文件里写了 0 就尊重 0
    env.setdefault("SITE_NAME", os.environ.get("SITE_NAME", "christmas-dev"))
    return env


# --------------------------------------------------------------------------- #
#  子进程别变成孤儿
# --------------------------------------------------------------------------- #
class ChildKeeper:
    """两件保险，专门对付"主进程被硬杀，uvicorn 和 postgres 还活着占着端口"：

    A. Windows 的 Job Object：把子进程挂进一个带 KILL_ON_JOB_CLOSE 的作业里，
       主进程一死（PyCharm 的红色 Stop 就是硬杀，不走 atexit）系统连带杀掉子进程。
    B. .devdb/run.json 记下子进程 pid：万一 A 在这台机器上不生效，下一次启动时
       发现端口被占、而占端口的正是我们自己记过的 pid，就先收掉它再继续。

    A 只在 Windows 生效，失败就安静退到 B——没有 pywin32 也能跑。
    """

    def __init__(self, run_file: Path):
        self.run_file = run_file
        self.children: dict[str, int] = {}
        self._job = None
        self._basic = None
        self.load_stale()

    # --- A. job object ------------------------------------------------------
    def _make_job(self):
        if os.name != "nt" or self._job is not None:
            return self._job
        import ctypes
        from ctypes import wintypes

        class BASIC(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong),
                        ("PerJobUserTimeLimit", ctypes.c_longlong),
                        ("LimitFlags", wintypes.DWORD),
                        ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t),
                        ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t),
                        ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class EXT(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", BASIC),
                        ("IoInfo", ctypes.c_size_t * 4),
                        ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        h = kernel.CreateJobObjectW(None, None)
        if not h:
            return None
        info = EXT()
        info.BasicLimitInformation.LimitFlags = 0x2000      # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        ok = kernel.SetInformationJobObject(
            wintypes.HANDLE(h), 2, ctypes.byref(info), ctypes.sizeof(info))    # 2 = ExtendedLimitInformation
        if not ok:
            kernel.CloseHandle(wintypes.HANDLE(h))
            return None
        kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        self._basic = (kernel, ctypes)
        self._job = h
        return h

    def spawn(self, name: str, argv: list, env: dict) -> subprocess.Popen:
        p = subprocess.Popen(argv, cwd=str(ROOT), env=env)
        self.children[name] = p.pid
        if os.name == "nt":
            try:
                job = self._make_job()
                if job:
                    kernel, ctypes = self._basic
                    kernel.AssignProcessToJobObject(wintypes_handle(job),
                                                    wintypes_handle(int(p._handle)))
            except Exception as e:                          # 挂不上就算了，还有 B 兜底
                logger.warning("[启动] 无法创建进程组 (%s)，仍可使用 Ctrl+C 停止", e)
        self.save()
        return p

    def close(self):
        if self._job is not None:
            try:
                import ctypes
                ctypes.WinDLL("kernel32").CloseHandle(self._job)
            except Exception:
                pass
            self._job = None

    # --- B. pid 记录 --------------------------------------------------------
    def save(self):
        try:
            self.run_file.parent.mkdir(parents=True, exist_ok=True)
            self.run_file.write_text(json.dumps(self.children), encoding="utf-8")
        except OSError:
            pass

    def load_stale(self):
        self.stale = {}
        try:
            self.stale = {k: int(v) for k, v in json.loads(self.run_file.read_text()).items()}
        except Exception:
            self.stale = {}

    def pid_alive(self, pid: int) -> bool:
        if os.name == "nt":
            import ctypes
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            h = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            if not h:
                return False
            code = ctypes.c_ulong()
            ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
            ctypes.windll.kernel32.CloseHandle(h)
            return bool(ok and code.value == 259)           # STILL_ACTIVE
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return False

    def reap_stale(self, ports: dict) -> None:
        """端口被占，且占端口的进程是我们自己上次记下的 —— 收掉它。不是我们的就别乱杀。"""
        for name, pid in sorted(self.stale.items()):
            if pid == os.getpid() or not self.pid_alive(pid):
                continue
            log(f"[dev] a previous run left {name} alive (pid {pid}) - stopping it")
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
        t0 = time.time()
        while time.time() - t0 < 8:
            if all(port_free(p) for p in ports.values()):
                return
            time.sleep(0.3)
        for p in ports.values():
            if not port_free(p):
                log(f"[dev] port {p} is still busy - it is held by something we did not start.")
                log(f"      change ours instead:  python main.py --api-port {p + 1}")
                sys.exit(5)


def wintypes_handle(value):
    import ctypes
    from ctypes import wintypes
    return wintypes.HANDLE(value)


# --------------------------------------------------------------------------- #
#  静态站 + /api 反代
# --------------------------------------------------------------------------- #
class DevHandler(SimpleHTTPRequestHandler):
    """GET 走 frontend/，/api* 丢给 uvicorn。只做本地开发需要的那点事。"""

    api_base = "http://127.0.0.1:8000"

    def translate_path(self, path):
        return super().translate_path(path.split("?", 1)[0].split("#", 1)[0])

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")       # 本地永远要最新的那份
        super().end_headers()

    def do_POST(self):    self._proxy()
    def do_PUT(self):     self._proxy()
    def do_PATCH(self):   self._proxy()
    def do_DELETE(self):  self._proxy()
    def do_OPTIONS(self): self._proxy()

    def do_GET(self):
        if self.path.startswith("/api"):
            self._proxy()
        else:
            super().do_GET()

    def _proxy(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else None
        headers = {k: v for k, v in self.headers.items() if k.lower() not in _STRIP_REQ}
        headers["X-Forwarded-For"] = self.client_address[0]
        headers["X-Forwarded-Proto"] = "http"
        headers["Host"] = self.headers.get("Host") or "127.0.0.1"
        req = urllib.request.Request(self.api_base + self.path, data=body,
                                     method=self.command, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                self._relay(r.status, r.headers, r.read())
        except urllib.error.HTTPError as e:                 # 4xx/5xx 也是合法响应，原样转
            self._relay(e.code, e.headers, e.read())
        except Exception as e:                              # 后端没起来 / 连不上
            payload = json.dumps({"error": {
                "code": "bad_gateway",
                "message": "后端进程没在跑（dev 代理连不上 " + self.api_base + "）。"
                           "看一下 main.py 那个窗口有没有报错。",
                "detail": {"proxy": str(e)[:200]},
            }}, ensure_ascii=False).encode("utf-8")
            logger.error("[代理] 502 %s %s (%s)", self.command, self.path.partition("?")[0], type(e).__name__)
            self._relay(502, {"Content-Type": "application/json; charset=utf-8"}, payload)

    def _relay(self, status, headers, payload):
        self.send_response(status)
        for k, v in (headers.items() if headers else []):
            if k.lower() not in _STRIP_RESP:
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    def log_message(self, fmt, *a):
        pass                                          # 全部自己管，别让 BaseHTTPRequestHandler 刷屏

    def log_error(self, fmt, *a):
        logger.error("[代理] %s", fmt % a)


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) != 0


def lan_ip() -> str:
    """Windows 优先选有网关的物理网卡，避免把代理隧道地址发给手机。"""
    if sys.platform == "win32":
        command = """
        $physical = (Get-NetAdapter -Physical).ifIndex
        Get-CimInstance Win32_NetworkAdapterConfiguration -Filter 'IPEnabled=True' |
            Where-Object { $_.DefaultIPGateway -and $_.InterfaceIndex -in $physical } |
            Sort-Object IPConnectionMetric |
            ForEach-Object { $_.IPAddress } |
            Where-Object { $_ -like '*.*' } | Select-Object -First 1
        """
        try:
            ip = subprocess.check_output(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                stderr=subprocess.DEVNULL, timeout=5,
            ).strip().decode("ascii")
            socket.inet_pton(socket.AF_INET, ip)
            return ip
        except (OSError, UnicodeError, subprocess.SubprocessError):
            pass
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("8.8.8.8", 53))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def wait_api(base: str, proc: subprocess.Popen, timeout: float = 120.0) -> bool:
    t0, last = time.time(), ""
    while time.time() - t0 < timeout:
        if proc.poll() is not None:
            logger.error("[接口] 启动失败，退出码 %s", proc.returncode)
            return False
        try:
            with urllib.request.urlopen(base + "/api/healthz", timeout=3) as r:
                if r.status == 200:
                    return True
                last = f"healthz -> {r.status}"
        except Exception as e:
            last = str(e)[:120]
        time.sleep(0.25)
    logger.error("[接口] 健康检查超时，已等待 %.0f 秒 (%s)", timeout, last)
    return False


# --------------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser(description="start the whole backend (embedded PostgreSQL + API) and the local site")
    ap.add_argument("--site-port", type=int, default=8765)
    ap.add_argument("--api-port", type=int, default=8000)
    ap.add_argument("--db-dir", default=str(ROOT / ".devdb"))
    ap.add_argument("--media-dir", default=str(ROOT / "backend" / "data"))
    ap.add_argument("--reset", action="store_true", help="archive default embedded DB and media in .dev-backups before starting fresh")
    ap.add_argument("--open", dest="open_browser", action="store_true", help="open the page when ready")
    ap.add_argument("--no-site", action="store_true", help="only database + API")
    ap.add_argument("--reload", action="store_true", help="uvicorn autoreload")
    ap.add_argument("--migrate", action="store_true", help="run backend.cli migrate explicitly before starting")
    ap.add_argument("--keep-db", action="store_true")
    ap.add_argument("--local-only", action="store_true")
    args = ap.parse_args()

    configure_console()
    started = time.monotonic()
    deps = ("fastapi", "uvicorn", "sqlalchemy", "asyncpg", "PIL")
    for mod in deps:
        try:
            __import__(mod)
        except ImportError:
            logger.error("[环境] 缺少依赖 %s，当前解释器 %s", mod, sys.executable)
            log("      装依赖（PyCharm 底部 Terminal 里敲 pip … 也一样）：")
            log(f'      "{sys.executable}" -m pip install -r backend\\requirements.txt pgserver')
            log("      想要干净环境就别用全局 Python：双击 dev\\start.bat 建一个 .venv，")
            log("      然后 PyCharm 里把解释器换成 .venv\\Scripts\\python.exe")
            return 2

    db_dir = Path(args.db_dir).resolve()
    media_dir = Path(args.media_dir).resolve()
    cur = read_env_file(ENV_FILE)
    ports = {"api": args.api_port}
    if not args.no_site:
        ports["site"] = args.site_port
    try:
        cur["DB_MODE"] = database_mode(cur)
        if args.reset:
            reset_local(cur, db_dir, media_dir, ports.values())
    except (ValueError, OSError) as exc:
        ap.error(str(exc))

    keeper = ChildKeeper(db_dir / RUN_FILE_NAME)
    if not all(port_free(p) for p in ports.values()):
        keeper.reap_stale(ports)

    token = cur.get("ADMIN_TOKEN") or "".join("%02x" % b for b in os.urandom(16))
    dsn, srv = start_pg(args, cur)
    env = backend_env(cur, dsn, token, str(media_dir))
    ensure_env_file(cur, dsn, token, str(media_dir))
    api_base = f"http://127.0.0.1:{args.api_port}"

    if args.migrate:
        log("[数据库] 执行迁移检查")
        if subprocess.run([sys.executable, "-m", "backend.cli", "migrate"],
                           cwd=str(ROOT), env=env).returncode != 0:
            logger.error("[数据库] 迁移失败")
            return 3

    uv = [sys.executable, "-m", "uvicorn", "backend.main:app",
          "--host", "127.0.0.1", "--port", str(args.api_port), "--log-config", str(SERVER_CONFIG)]
    if args.reload:
        uv.append("--reload")
    child = keeper.spawn("uvicorn", uv, env)
    atexit.register(keeper.close)

    httpd = None
    try:
        if not wait_api(api_base, child):
            return 4

        if not args.no_site:
            for ext, mime in ((".webp", "image/webp"), (".woff2", "font/woff2"),
                              (".mp3", "audio/mpeg"), (".ogg", "audio/ogg"),
                              (".svg", "image/svg+xml"),
                              (".js", "text/javascript; charset=utf-8")):
                mimetypes.add_type(mime, ext)
            DevHandler.api_base = api_base
            host = "127.0.0.1" if args.local_only else "0.0.0.0"
            httpd = ThreadingHTTPServer((host, args.site_port),
                                        lambda *a, **kw: DevHandler(*a, directory=str(FRONTEND), **kw))
            httpd.daemon_threads = True
            threading.Thread(target=httpd.serve_forever, daemon=True).start()

        origin = f"http://127.0.0.1:{args.site_port}"
        log("[就绪] 启动耗时 %.2f 秒，按 Ctrl+C 停止", time.monotonic() - started)
        if not args.no_site:
            log("[页面] %s/", origin)
            if not args.local_only:
                log("[手机] http://%s:%d/ (同一局域网)", lan_ip(), args.site_port)
        log("[接口] %s/api", api_base)
        log("[文档] %s/api/docs", api_base)
        if args.open_browser:
            webbrowser.open(origin + "/")

        while child.poll() is None:
            time.sleep(0.4)
        logger.log(logging.ERROR if child.returncode else logging.INFO, "[接口] 进程已退出，退出码 %s", child.returncode)
        return 1 if child.returncode else 0
    except KeyboardInterrupt:
        log("[停止] 正在关闭服务")
        return 0
    finally:
        if httpd is not None:
            httpd.shutdown()
        if child.poll() is None:
            child.terminate()
            for _ in range(60):
                if child.poll() is not None:
                    break
                time.sleep(0.1)
            if child.poll() is None:
                child.kill()
        keeper.children.clear()          # 记录清了，下次启动就不会去杀一个不相关的同 pid
        keeper.save()
        keeper.close()
        if srv is not None:
            # 默认顺手停掉内嵌 PostgreSQL；--keep-db 时留着，方便另一个终端跑 backend.cli
            if args.keep_db:
                log("[数据库] 已保留 PostgreSQL 进程 (--keep-db)")
            else:
                try:
                    srv.cleanup()
                    log("[数据库] 已停止，数据保留在 %s", db_dir)
                except Exception as e:
                    logger.warning("[数据库] 清理异常 %s", e)


if __name__ == "__main__":
    sys.exit(main())
