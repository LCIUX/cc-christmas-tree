"""`DATABASE_URL → 引擎 URL` 这一条规矩的单测（不连库）。

为什么值得单独一个文件：这条规矩**同时决定三件事**——用哪个驱动、库名怎么解、
TLS 怎么协商。2026-12-10 用户机器上 `main.py` 起不来，报的是
`ConnectionDoesNotExistError: connection was closed in the middle of operation`
（Windows 上叠一层 `WinError 64 指定的网络名不再可用`），而同一个 DSN 用 psycopg3 连得好好的。

**我当时给的因果解释是错的，而且是拿真库验出来的错**：我以为是"asyncpg 默认不发 SSLRequest"，
于是用一个"只接受加密连接"的转发器（收 SSLRequest 就回 S 并做 TLS，收明文启动包就直接关）
试了 asyncpg 0.30.0 和 0.31.0——不给 `ssl` 参数时它**先发的是 SSLRequest**，
只有显式 `ssl='disable'` 才走明文。所以现在的规矩是：**默认不干预驱动的 TLS 行为**，
只把 `DB_SSL` 这颗螺丝留给真要拧的人。下面第一条就是钉这个的：
免得以后有人为了"修那个其实不存在的 bug"把默认值又改回去。
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

from backend.core.config import SSL_MODES, sqlalchemy_url

ROOT = Path(__file__).resolve().parents[2]        # 仓库根（main.py 在那儿）

TCP = "postgresql://postgres:pw@127.0.0.1:5432/mytree"
ASYNC_TCP = "postgresql+asyncpg://postgres:pw@127.0.0.1:5432/mytree"
UNIX_EMPTY = "postgresql://postgres@/mytree"                            # 空 host
UNIX_DIR = "postgresql://postgres:@/mytree?host=/var/run/postgresql"    # pgserver 给的那种


@pytest.fixture(autouse=True)
def _clean_db_ssl(monkeypatch):
    """环境变量由 monkeypatch 还原，快照缓存也要独立于测试执行顺序。"""
    from backend.core import config

    monkeypatch.delenv("DB_SSL", raising=False)
    config.reset_cache()
    yield
    config.reset_cache()


def test_默认不动驱动的_tls_行为():
    """钉住"不干预"。asyncpg 自己会先发 SSLRequest，我们不该再盖一层默认值。"""
    assert sqlalchemy_url(TCP) == ASYNC_TCP


def test_连不上库时日志里要有一句下一步(tmp_path, caplog):
    """uvicorn 打出来的那条栈全是 SQLAlchemy/asyncio 的内部帧，一句"该做什么"都没有。
    lifespan 在 re-raise 之前补的那几行才是给运维看的（2026-12-10 那次就是靠这个方向查的），
    所以钉两件事：提示里有 dbcheck，日志里没有口令。
    """
    import logging

    from fastapi.testclient import TestClient

    from backend.core.config import Settings
    from backend.main import create_app

    s = Settings(database_url="postgresql://someone:sup3rsecret@127.0.0.1:1/mytree",
                 data_dir=str(tmp_path), admin_token="t", auto_migrate=True)
    with caplog.at_level(logging.ERROR):
        with pytest.raises(Exception):
            TestClient(create_app(settings=s)).__enter__()

    text = caplog.text
    assert "dbcheck" in text, text[-800:]
    assert "sup3rsecret" not in text, "口令漏进日志了"
    assert "someone:***@" in text, text[-500:]


def test_默认不干预时_url_里根本没有_ssl_这项():
    """`connect_args` 里没有 ssl == asyncpg 用它自己的默认。写出来是为了让"不干预"
    不是只在字符串层面成立。"""
    from sqlalchemy.ext.asyncio import create_async_engine

    eng = create_async_engine(sqlalchemy_url(TCP))
    _, cparams = eng.dialect.create_connect_args(eng.url)
    assert "ssl" not in cparams, cparams


@pytest.mark.parametrize("mode", ["prefer", "require", "disable", "verify-ca"])
def test_明确要求才注入(mode):
    assert sqlalchemy_url(TCP, ssl=mode) == f"{ASYNC_TCP}?ssl={mode}"


@pytest.mark.parametrize("dsn", [UNIX_EMPTY, UNIX_DIR])
def test_unix_socket_不掺合_tls(dsn):
    """本地套接字上加密没有意义；写上去只会让人以为链路是加密的。"""
    assert "ssl" not in sqlalchemy_url(dsn, ssl="require")


def test_已经写了的_ssl_照办_sslmode_翻译成_asyncpg_认的名字():
    assert sqlalchemy_url(TCP + "?ssl=require", ssl="disable") == ASYNC_TCP + "?ssl=require"
    assert sqlalchemy_url(TCP + "?ssl=require&connect_timeout=3", ssl="disable").count("ssl=") == 1
    # libpq 拼法（运维从 psql / psycopg 那边抄来的）asyncpg 不认，留着会当未知参数报错
    fixed = sqlalchemy_url(TCP + "?sslmode=disable")
    assert "ssl=disable" in fixed and "sslmode" not in fixed


def test_已有的别的查询参数不能被弄丢():
    out = sqlalchemy_url(TCP + "?application_name=tree", ssl="require")
    assert "application_name=tree" in out and "ssl=require" in out


def test_密码里的特殊字符原样保留():
    """`urlsplit` / `urlunsplit` 来回一趟最容易吃掉 `%40` 这种转义；密码里带 @ / ? 是真事。"""
    from urllib.parse import unquote

    dsn = "postgresql://postgres:p%40ss%2Fw@127.0.0.1:5432/mytree"
    out = sqlalchemy_url(dsn)
    assert ":p%40ss%2Fw@" in out, out          # 转义没被拆开，否则 @ 会当成 host 分隔符
    # SQLAlchemy 解出来的是**解码后**的口令，asyncpg 收到的也是这个（这是规矩，不是 bug）
    assert make_url(out).password == unquote("p%40ss%2Fw") == "p@ss/w"


def test_postgres_简写也要标准化成_postgresql():
    """SQLAlchemy 只认 `postgresql+dialect`，`postgres+asyncpg` 是个不存在的入口名。"""
    assert sqlalchemy_url("postgres://u@h:5432/db").startswith("postgresql+asyncpg://u@h:5432/db")


def test_别的驱动不改也不注入():
    """写了 `+psycopg` 就是刻意选的（libpq 自己懂 sslmode），我们不该改人家的选择。"""
    dsn = "postgresql+psycopg://u@h:5432/db"
    assert sqlalchemy_url(dsn, ssl="require") == dsn


def test_DB_SSL_环境变量说了算(monkeypatch):
    monkeypatch.setenv("DB_SSL", "require")
    assert sqlalchemy_url(TCP).endswith("?ssl=require")
    monkeypatch.setenv("DB_SSL", "")            # 空 = 不干预，这也是默认
    assert "ssl" not in sqlalchemy_url(TCP)
    monkeypatch.setenv("DB_SSL", "REQUIRE")     # 大小写不该有影响
    assert sqlalchemy_url(TCP).endswith("?ssl=require")


def test_不认识的_DB_SSL_会被拦住():
    with pytest.raises(RuntimeError, match="DB_SSL"):
        sqlalchemy_url(TCP, ssl=".verifiy-full")        # 故意拼错
    with pytest.raises(RuntimeError):
        sqlalchemy_url(TCP, ssl="verify-fuller")
    assert set(SSL_MODES) >= {"disable", "prefer", "require"}


def test_配置层对_DB_SSL_的说法要一致(monkeypatch):
    """`load_settings` 也得认识这一项：`cli check` / healthz 的快照里给运维看的就是它，
    不能环境变量改了、快照里看不见，或者反过来快照里有、连接时不生效。"""
    from backend.core import config

    for key in ("DB_SSL", "DATABASE_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("DATABASE_URL", TCP)
    assert config.load_settings().db_ssl == ""            # 默认不干预
    monkeypatch.setenv("DB_SSL", "require")
    assert config.load_settings().db_ssl == "require"
    assert config.public_snapshot()["db_ssl"] == "require"
    monkeypatch.setenv("DB_SSL", "nope")
    with pytest.raises(RuntimeError, match="DB_SSL"):
        config.load_settings()


def test_交给_asyncpg_的参数里真的有_ssl():
    """光看字符串不够：要确认 SQLAlchemy 把它当成 **connect 的 kwarg** 传下去，
    而不是留在 URL 里当装饰。"""
    from sqlalchemy.ext.asyncio import create_async_engine

    eng = create_async_engine(sqlalchemy_url(TCP, ssl="require"))
    _, cparams = eng.dialect.create_connect_args(eng.url)
    assert cparams["ssl"] == "require", cparams
    assert cparams["host"] == "127.0.0.1" and cparams["database"] == "mytree"


def test_main_py_那份备胎与这里说的同一句话():
    """`main.py` 要在"依赖装没装对"被确认之前跑，所以它自己留了一份实现。
    **两份必须一致**，否则会出现"main.py 说连不上、后端却连得上"这种最难查的分裂。"""
    spec = importlib.util.spec_from_file_location("repo_main", ROOT / "main.py")
    repo_main = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(repo_main)

    cases = (TCP, UNIX_EMPTY, UNIX_DIR, TCP + "?ssl=require", TCP + "?sslmode=disable",
             "postgres://u@h:5432/db", "postgresql+psycopg://u@h/db",
             "postgresql://u:p%40ss@h:5432/db?application_name=x")
    for case in cases:
        for mode in (None, "", "prefer", "require"):
            mine = sqlalchemy_url(case, mode)
            theirs = repo_main.to_asyncpg_url(case, mode)
            assert mine == theirs, f"mode={mode!r} dsn={case}\n  config: {mine}\n  main.py: {theirs}"

    # 唯一刻意的不一致：纯 libpq 关键字串（没有 ://）。config 直接说清规矩，
    # main.py 只打印一句"不猜"然后交给后端——两处都不该把它硬拼成 URL。
    with pytest.raises(RuntimeError):
        sqlalchemy_url("dbname=x user=y")
    assert repo_main.to_asyncpg_url("dbname=x user=y") == ""
