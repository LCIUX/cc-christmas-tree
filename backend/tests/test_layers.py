"""分层守卫。

这类测试不证明功能对不对，它防的是半年后有人（包括我）在 router 里顺手写一句 SQL、
或者把 Pillow 塞进 service 之外，把刚理清楚的分层重新搅回去。
规则有测试兜着，退化就会被拦住——不然分层只是文档里的两句漂亮话。
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SQL_ALLOWED = {"crud", "db", "migrations", "tests"}
SQL_RE = re.compile(r"\b(select\s+.+?\s+from|insert\s+into|update\s+\w+\s+set|"
                    r"delete\s+from|create\s+table|alter\s+table)\b", re.I)

# 重依赖只允许出现在这些层（顶层目录名，或根目录单文件的 stem）
HEAVY_IMPORTS = {
    "PIL": {"utils", "tests"},
    "psycopg": {"db", "crud", "api", "tests"},       # api 只为了翻译数据库异常
    "aiofiles": {"utils", "tests"},
    "anyio": {"services", "utils", "tests"},
    "fastapi": {"api", "main", "tests"},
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


def test_只有_crud_和_db_层能写_SQL():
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


def test_services_不依赖_HTTP_框架():
    """service 层不许 import fastapi，否则它就得靠 HTTP 才能被测试。"""
    for rel, source in _code_files():
        if _area(rel) != "services":
            continue
        assert not re.search(r"(from|import)\s+fastapi", source), f"{rel} 引用了 fastapi"
        assert "app.state" not in source, f"{rel} 直接摸了 app.state"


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


def test_状态机的取值和库约束一致():
    """库里 check 约束列了哪几个状态，代码里就必须只有这几个。
    谁加第四个（比如 'held'）必须同时改两处——这条测试就是为了让"只改一处"当场失败。
    """
    from backend.models.submission import SubmissionStatus

    sql = (ROOT / "migrations" / "0001_init.sql").read_text(encoding="utf-8")
    match = re.search(r"status in \(([^)]*)\)", sql)
    assert match, "迁移里没找到 status 的 check 约束"
    declared = {v.strip().strip("'") for v in match.group(1).split(",")}
    assert declared == {s.value for s in SubmissionStatus}, \
        f"迁移里是 {sorted(declared)}，代码里是 {sorted(s.value for s in SubmissionStatus)}"


def test_审核动作的取值和库约束一致():
    """这条是踩过坑之后加的：代码里发了 'unpublish'，库里的 check 约束没有它，
    于是"撤回"这个动作 500，而堆栈里只会看到 CheckViolation。
    """
    from backend.crud.submissions import _ACTION_BY_STATUS
    from backend.models.submission import MODERATION_ACTIONS

    sql = (ROOT / "migrations" / "0001_init.sql").read_text(encoding="utf-8")
    match = re.search(r"action in \(([^)]*)\)", sql)
    assert match, "迁移里没找到 moderation_events.action 的 check 约束"
    declared = {v.strip().strip("'") for v in match.group(1).split(",")}
    assert declared == set(MODERATION_ACTIONS), \
        f"迁移里是 {sorted(declared)}，代码里是 {sorted(MODERATION_ACTIONS)}"
    # 状态迁移表用到的动作必须在允许集合里
    assert set(_ACTION_BY_STATUS.values()) <= declared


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
