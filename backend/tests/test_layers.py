"""分层守卫。

这类测试不证明功能对不对，它防的是半年后有人（包括我）在 router 里顺手写一句 SQL、
把 Pillow 塞进 service 之外，或者**改了 ORM 模型却忘了写迁移**——换到 SQLAlchemy 之后，
最后这条从"正则扫迁移文件"升级成"拿真库 autogenerate 比一次 diff"，比文件更硬。

规则有测试兜着，退化就会被拦住；不然分层只是文档里的两句漂亮话。
"""
from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent      # backend/


@pytest.fixture(scope="module", autouse=True)
def _schema_is_up(client):
    """本文件的几条"问真库"的断言，必须等 lifespan 把迁移跑完才有东西可问。

    不挂这个夹具时，单独跑 `pytest backend/tests/test_layers.py`（没有 test_api 先把
    client 建出来）会看到"库里没有 submissions_status_chk"——那不是 schema 的锅，
    是问得早。依赖 session 级 client 就是让 lifespan 一定先走完。
    """
    return client


# SQL / DDL 只许出现在这些地方：查询在 crud，引擎与会话在 db，结构在 models 与 alembic
# （"migrations" 是手写 .sql 时代的目录，2026-12-10 已经交给 alembic/，别再放回来）
SQL_ALLOWED = {"crud", "db", "models", "alembic", "tests"}
SQL_RE = re.compile(r"\b(select\s+.+?\s+from|insert\s+into|update\s+\w+\s+set|"
                    r"delete\s+from|create\s+table|alter\s+table)\b", re.I)

# 重依赖只允许出现在这些层（顶层目录名，或根目录单文件的 stem）
HEAVY_IMPORTS = {
    "PIL": {"utils", "tests"},
    "sqlalchemy": {"db", "crud", "models", "api", "alembic", "tests"},
    "asyncpg": {"db", "tests"},
    "alembic": {"db", "tests"},
    "anyio": {"services", "utils", "db", "tests"},
    "aiofiles": {"utils", "tests"},
    "fastapi": {"api", "main", "tests"},
}

# 生产代码不许 import 测试工具（反方向一旦成立，测试就成了运行时依赖）
FORBIDDEN_IN_PROD = {
    "backend.tests.dbprobe": {"tests"},
}


def _area(rel: Path) -> str:
    """包名（api/crud/...），根目录的单文件用它的文件名（main / cli）。"""
    return rel.parts[0] if len(rel.parts) > 1 else rel.stem


def _strip_docstrings_and_comments(source: str) -> str:
    """注释和文档字符串里当然可以写 "Image.open(...)"——那正是文档该讲的事。
    守卫要看的是代码里真的这么干了没有。
    """
    without_docs = re.sub(r'""".*?"""|\'\'\'.*?\'\'\'', '""', source, flags=re.S)
    return "\n".join(ln for ln in without_docs.splitlines()
                     if not ln.strip().startswith("#"))


def _py_files():
    for path in ROOT.rglob("*.py"):
        rel = path.relative_to(ROOT)
        if "__pycache__" in str(rel):
            continue
        yield rel, path.read_text(encoding="utf-8")


def _code_files():
    for rel, source in _py_files():
        yield rel, _strip_docstrings_and_comments(source)


def test_只有_crud_db_models_alembic_能写_SQL():
    offenders = []
    for rel, source in _code_files():
        if rel.name == "test_layers.py":
            continue                       # 本文件的正则里就带着这些词
        if _area(rel) in SQL_ALLOWED:
            continue
        for lineno, line in enumerate(source.splitlines(), 1):
            if SQL_RE.search(line):
                offenders.append(f"{rel}:{lineno}: {line.strip()[:70]}")
    assert not offenders, "SQL 漏到了业务层之外：\n" + "\n".join(offenders)


def test_重依赖不越层():
    offenders = []
    for rel, source in _py_files():
        area = _area(rel)
        for module, allowed in HEAVY_IMPORTS.items():
            if re.search(rf"^\s*(from|import)\s+{module}[.\b]", source, re.M):
                if area not in allowed:
                    offenders.append(f"{rel} 用了 {module}（只允许在 {sorted(allowed)}）")
    assert not offenders, "；".join(offenders)


def test_函数名不许盖掉本模块导入的名字():
    """`insert` / `delete` / `update` 既是 SQLAlchemy 的构造函数，也是 crud 层的动词，
    两边都叫这个名字时**后定义的赢**，于是函数里那句 `delete(SubmissionRow)` 调到了自己：

        TypeError: delete() missing 1 required positional argument: 'submission_id'

    这锅看着完全像测试的，其实是模块把自己的导入挡住了。解法就是带别名
    （`from sqlalchemy import delete as sql_delete`）。这条守卫用 ast 看模块顶层，
    不执行任何代码，所以不需要数据库。
    """
    import ast

    offenders = []
    for rel, source in _py_files():
        if rel.name == "test_layers.py":
            continue
        tree = ast.parse(source)
        imported: set[str] = set()
        for node in tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                imported |= {(a.asname or a.name.split(".")[0]) for a in node.names}
        defined = {n.name for n in tree.body
                   if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        if both := sorted(imported & defined):
            offenders.append(f"{rel}: {both}")
    assert not offenders, "函数定义覆盖了同名导入：\n" + "\n".join(offenders)


def test_生产代码不许依赖测试工具():
    for rel, source in _code_files():
        area = _area(rel)
        for module, allowed in FORBIDDEN_IN_PROD.items():
            if module in source and area not in allowed:
                raise AssertionError(f"{rel} import 了 {module}")


def test_services_不依赖_HTTP_框架():
    """service 层不许 import fastapi，否则它就得靠 HTTP 才能被测试。"""
    for rel, source in _code_files():
        if _area(rel) != "services":
            continue
        assert not re.search(r"(from|import)\s+fastapi", source), f"{rel} 引用了 fastapi"
        assert "app.state" not in source, f"{rel} 直接摸了 app.state"


def test_路由与业务层不许碰_ORM_实体():
    """ORM 实体（SubmissionRow 等）只该在 crud 里出现。

    外面拿到实体就意味着"表结构"开始往契约层渗透——
    最坏的情况是有人直接 jsonable_encoder(row) 把 source_ip 一起发出去。
    """
    names = ("SubmissionRow", "ModerationEventRow", "MediaObjectRow")
    for rel, source in _code_files():
        area = _area(rel)
        if area in {"crud", "models", "alembic", "db", "tests"}:
            continue
        for n in names:
            assert n not in source, f"{rel} 直接用了 ORM 实体 {n}，请改用 Submission 视图"


def test_router_里不许出现_image_库或磁盘写入():
    """路由层只该做"解析参数 / 调 service / 装 schema"。"""
    for rel, source in _code_files():
        if _area(rel) != "api":
            continue
        for bad in ("Image.open", "os.replace", "aiofiles.open", "thumbnail("):
            assert bad not in source, f"{rel} 里出现了 {bad}"


def test_公开契约里没有隐私字段():
    from backend.schemas.submission import SubmissionPublic

    leaked = {"source_ip", "user_agent", "status", "reject_reason", "preview_url",
              "approved_at", "updated_at"}
    assert not (set(SubmissionPublic.model_fields) & leaked), \
        "SubmissionPublic 不该带后台字段，要那些请用 SubmissionAdmin"


def test_状态机的取值和库约束一致(pg_dsn):
    """库里 check 约束实际允许哪几个状态，代码里就必须只有这几个。

    以前这条是拿正则去读迁移 .sql 文件；换成 Alembic 之后改成**问真库**
    （pg_get_constraintdef），因为它同时还能抓到"有人手工 ALTER 过线上库"这种
        文件和代码都对得上的情况。
    """
    from backend.models.submission import STATUS_VALUES, SubmissionStatus

    assert {s.value for s in SubmissionStatus} == set(STATUS_VALUES)
    clause = _constraint_def(pg_dsn, "submissions_status_chk")
    assert clause, "库里没有 submissions_status_chk"
    assert set(re.findall(r"'([^']+)'", clause)) == set(STATUS_VALUES), clause


def test_审核动作的取值和库约束一致(pg_dsn):
    """这条是踩过坑之后加的：代码里发了 'unpublish'，库里的 check 约束没有它，
    于是"撤回"这个动作 500，而堆栈里只会看到 CheckViolation。
    """
    from backend.crud.submissions import _ACTION_BY_STATUS
    from backend.models.submission import MODERATION_ACTIONS

    clause = _constraint_def(pg_dsn, "moderation_action_chk")
    assert clause, "库里没有 moderation_action_chk"
    declared = set(re.findall(r"'([^']+)'", clause))
    assert declared == set(MODERATION_ACTIONS), \
        f"库里是 {sorted(declared)}，代码里是 {sorted(MODERATION_ACTIONS)}"
    assert set(_ACTION_BY_STATUS.values()) <= declared


def test_库的结构就是模型的结构(pg_dsn):
    """autogenerate 必须比出**零**差异。

    这条顶掉了原来"正则扫迁移文件"的写法，也更能抓真东西：加列、改类型、改默认值却
    忘了生成迁移，这里会红。

    但它有自己的盲区，别把话说满：**索引的 WHERE 条件比不出来**（compare_metadata 只比
    索引名和列），触发器、函数、权限同理。所以部分唯一索引那条另有一条读真库的断言
    （`test_图片去重的部分索引条件还在`），触发器在迁移里也由 op.execute 钉着。
    """
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    from backend.core.config import sqlalchemy_url
    from backend.models import Base

    async def _diff() -> list:
        engine = create_async_engine(sqlalchemy_url(pg_dsn), poolclass=NullPool)
        try:
            async with engine.connect() as conn:
                def grab(sync_conn):
                    # opts 要和 alembic/env.py 里那份一致，否则"测试比 env.py 更宽松"，
                    # 于是 alembic revision --autogenerate 生成的东西这里却看不出来。
                    ctx = MigrationContext.configure(
                        sync_conn,
                        opts={"compare_type": True, "compare_server_default": True})
                    return compare_metadata(ctx, Base.metadata)
                return await conn.run_sync(grab)
        finally:
            await engine.dispose()

    diff = asyncio.run(_diff())
    assert not diff, "模型和库对不上，请生成一条迁移：\n" + "\n".join(str(d) for d in diff)


def test_图片去重的部分索引条件还在(pg_dsn):
    """`submissions_active_image_key` 的业务规则**整个活在那个 WHERE 里**：
    同一张图只能占一次，但被下架(rejected)的那条不该继续占——所以条件必须是
    `image_sha1 is not null and status <> 'rejected'`。

    少了后半句，下架过的图就永远不能重传；少了前半句，所有纯文字的提交（sha1 为 NULL）
    会互相撞唯一键。两种都是"上线当天没人发现、三天后才炸"的那种。
    autogenerate 看不见索引条件，所以这条直接问 pg_get_indexdef。
    """
    from backend.tests.dbprobe import query_one

    row = query_one(pg_dsn,
                    "select lower(pg_get_indexdef(indexrelid)) from pg_index i"
                    " join pg_class c on c.oid = i.indexrelid"
                    " where c.relname = :n", n="submissions_active_image_key")
    assert row, "库里没有 submissions_active_image_key 这条索引"
    ddl = row[0]
    assert "where" in ddl, f"它不是部分索引，条件丢了：{ddl}"
    assert "image_sha1 is not null" in ddl, ddl
    assert "status <> 'rejected'" in ddl.replace("::text", ""), ddl
    assert "unique" in ddl, ddl


def test_库跑在最新一版迁移上(pg_dsn):
    from backend.db import migrations

    head = migrations.script(pg_dsn).get_current_head()
    assert asyncio.run(migrations.current_revision(pg_dsn)) == head, \
        "跑 migrations.upgrade() 之前别的地方手工改过库？"


def test_错误码唯一且状态码自洽():
    from backend.core import errors

    seen: dict[str, int] = {}
    for name in dir(errors):
        obj = getattr(errors, name)
        if not (isinstance(obj, type) and issubclass(obj, errors.ApiError)):
            continue
        if name == "ApiError":
            assert obj.code == "internal_error" and obj.status == 500
            continue
        if obj.code in seen:
            assert seen[obj.code] == obj.status, f"{name} 的 {obj.code} 状态码冲突"
        seen[obj.code] = obj.status
    for expected in ("bad_request", "unauthorized", "forbidden", "not_found",
                     "duplicate_image", "payload_too_large", "unsupported_media_type",
                     "unprocessable", "rate_limited", "service_unavailable"):
        assert expected in seen, f"错误码 {expected} 消失了"


def _constraint_def(dsn: str, name: str) -> str | None:
    from backend.tests.dbprobe import query_one

    row = query_one(
        dsn,
        "select pg_get_constraintdef(oid) from pg_constraint where conname = :n",
        n=name)
    return row[0] if row else None
