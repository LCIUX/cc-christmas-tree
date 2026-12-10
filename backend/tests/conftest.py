"""测试夹具：起一个真 PostgreSQL（pgserver 内嵌），不假库、不 mock SQL。

为什么不用 sqlite 兼容层跑"差不多就行"：
迁移脚本、inet、部分唯一索引、keyset 分页、date_trunc 全是 PG 方言，
拿 sqlite 测出来的只是"看起来能跑"，上线第一天才炸。

想连自己库跑：`TEST_DATABASE_URL=postgresql://... pytest backend/tests`
"""
from __future__ import annotations

import contextlib
import os
import tempfile

import pytest
from fastapi.testclient import TestClient

ADMIN_TOKEN = "test-admin-token"
# RFC 5737 文档保留地址，别拿真公网 IP 当测试值
IP = "203.0.113.77"
IP_HEADER = {"X-Forwarded-For": IP}
ADMIN_HEADER = {"Authorization": f"Bearer {ADMIN_TOKEN}"}

# 测试里把配额调紧，好让 429 真的能被测到；全站闸留大数，免得用例互相抢额度
RATE_IP_DAY = 5
RATE_GLOBAL_DAY = 1000

_IP_SEQ = 0          # unique_ip 的会话级计数器，见下面 fixture 的注释


@pytest.fixture(scope="session")
def pg_dsn():
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        yield url
        return
    try:
        import pgserver
    except ImportError:                                    # pragma: no cover
        pytest.skip("装 pgserver（requirements-dev.txt）或设 TEST_DATABASE_URL 才能跑接口测试")
    srv = pgserver.get_server(tempfile.mkdtemp(prefix="giftwall-pg-"), cleanup_mode="delete")
    yield srv.get_uri()


# 这套测试会写的环境变量清单。每次造 client 之前**全部先删干净**，
# 否则上一个 client 的 override 会漏给下一个：
# 实测过一次 REQUIRE_APPROVAL 漏（201 变 202），一次 MAX_UPLOAD_BYTES 漏（小图被判 413），
# 症状都和被测代码无关，查起来最费时间。
MANAGED_ENV = (
    "DATABASE_URL", "DB_SSL", "DATA_DIR", "ADMIN_TOKEN", "RATE_IP_DAY", "RATE_GLOBAL_DAY",
    "BEHIND_PROXY", "REQUIRE_APPROVAL", "MAX_UPLOAD_BYTES", "IMAGE_MAX_SIDE",
    "IMAGE_MIN_SIDE", "TEXT_MAX_LEN", "NICKNAME_MAX_LEN", "THUMB_MAX_SIDE",
    "WEBP_QUALITY", "CORS_ORIGINS", "PUBLIC_BASE_URL", "SITE_NAME", "PREVIEW_TTL",
)


def build_client(pg_dsn: str, data_dir: str, **overrides):
    """造一个挂在这套库上的 app 并跑完 lifespan（开池 + 迁移 + 建目录）。

    调用方负责 __exit__，否则连接池会漏。
    """
    from backend.core import config

    for key in MANAGED_ENV:
        os.environ.pop(key, None)
    os.environ.update({
        "DATABASE_URL": pg_dsn,
        "DATA_DIR": data_dir,
        "ADMIN_TOKEN": ADMIN_TOKEN,
        "RATE_IP_DAY": str(RATE_IP_DAY),
        "RATE_GLOBAL_DAY": str(RATE_GLOBAL_DAY),
        "BEHIND_PROXY": "1",
        "REQUIRE_APPROVAL": "0",
    })
    for key, value in overrides.items():
        os.environ[key.upper()] = str(value)
    config.reset_cache()
    settings = config.load_settings()
    config.reset_cache()

    from backend.main import create_app
    from fastapi.testclient import TestClient
    client = TestClient(create_app(settings=settings))
    client.__enter__()
    return client


@pytest.fixture(scope="session")
def client(pg_dsn, tmp_path_factory):
    """主力客户端：常规用例共用一个 app 与一个数据目录。"""
    data_dir = str(tmp_path_factory.mktemp("giftwall-data"))
    c = build_client(pg_dsn, data_dir)
    try:
        yield c
    finally:
        c.__exit__(None, None, None)


@pytest.fixture()
def fresh_client(pg_dsn, tmp_path):
    """需要不同配置时用：`with fresh_client(admin_token="", rate_ip_day=2) as c: ...`"""
    counter = {"n": 0}

    @contextlib.contextmanager
    def _make(**overrides):
        counter["n"] += 1
        c = build_client(pg_dsn, str(tmp_path / f"data-{counter['n']}"), **overrides)
        try:
            yield c
        finally:
            c.__exit__(None, None, None)

    yield _make


@pytest.fixture()
def admin() -> dict:
    return {**ADMIN_HEADER, **IP_HEADER}


@pytest.fixture()
def unique_ip():
    """每次调用给一个整个会话都没用过的来源 IP。

    计数器必须是模块级：RATE_IP_DAY 是按 IP 累计的，
    如果每个用例都从同一个 IP 开始，前面用例攒的额度会把后面用例的 429 提前引爆，
    测出来的"限流"跟被测代码没关系。
    """
    def _header() -> dict:
        global _IP_SEQ
        _IP_SEQ += 1
        # 198.51.100.0/24 是文档保留网段；超出 250 个就换第二段，保证整个会话不重号
        second = _IP_SEQ // 250
        last = _IP_SEQ % 250 + 1
        return {"X-Forwarded-For": f"198.51.{100 + second}.{last}"}

    return _header
