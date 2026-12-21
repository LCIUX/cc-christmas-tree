"""命令行入口。后台页面还没有的这段时间，审核直接在服务器上敲命令就够了：

    python -m backend.cli check                          # 配置自检（不连库）
    python -m backend.cli migrate                        # 建表 / 补齐迁移
    python -m backend.cli serve [--host --port --reload]
    python -m backend.cli stats                          # 各状态数量 + 孤儿图片
    python -m backend.cli queue [-n 20] [--status approved]
    python -m backend.cli show 123
    python -m backend.cli reject 123 --reason "广告"      # 下架
    python -m backend.cli approve 123                    # 重新上架
    python -m backend.cli delete 123                     # 硬删 + 清文件
    python -m backend.cli gc [--apply]                   # 清孤儿图片（默认只列不删）

读环境变量：DATABASE_URL / DATA_DIR / ADMIN_TOKEN / HOST / PORT / DEV_RELOAD
（在仓库里放了 `backend/.env` 的话，这些键会自动读进来——已存在的环境变量优先。
这样 `main.py --keep-db` 之后在另一个终端直接敲 `python -m backend.cli stats` 也能用。）
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from pathlib import Path

from backend import __version__
from backend.core import config, envfile
from backend.core.logging_config import SERVER_CONFIG, configure_console
from backend.db.base import Database
from backend.services import media as media_service
from backend.services import moderation

DAY_LABEL = "%m-%d %H:%M"
ENV_FILE = Path(__file__).resolve().parent / ".env"


def load_env_file(path: Path | None = None) -> int:
    """把 backend/.env 并进 os.environ（**已有的环境变量赢**），返回补了几个键。

    为什么放在 cli 而不是 config：`uvicorn backend.main:app` 那条路一直是靠进程环境
    （systemd / docker / main.py 注入），config 层保持"只读 env"这条规矩更干净；
    只有"人坐在终端前敲命令"这一种入口需要替他把文件读进来。解析规则在
    `core/envfile.py`，alembic 的 `env.py` 用的是同一个函数——两处行为必须一样，
    不然"cli 连上了、alembic 连不上"这种问题最难查。
    """
    return envfile.load_into_environ(path or ENV_FILE)


def _settings(require_db: bool = True) -> config.Settings:
    config.reset_cache()
    s = config.load_settings()
    if require_db and not s.database_url:
        sys.exit("缺少 DATABASE_URL —— 照着 backend/.env.example 配一份再跑")
    return s


async def _with_db(fn, *, auto_migrate=True):
    s = _settings()
    database = Database.from_settings(s)
    await database.open()
    try:
        if auto_migrate and s.auto_migrate:
            await database.migrate()
        return await fn(database, s)
    finally:
        await database.close()


def _run(fn, *, auto_migrate=True) -> None:
    sys.exit(asyncio.run(_with_db(fn, auto_migrate=auto_migrate)))


# ---------------- 子命令 ----------------
def cmd_check(_: argparse.Namespace) -> None:
    s = _settings(require_db=False)
    print(json.dumps(config.public_snapshot(), ensure_ascii=False, indent=2))
    problems = []
    if not s.database_url:
        problems.append("DATABASE_URL 没配")
    if not s.admin_token:
        problems.append("ADMIN_TOKEN 没配 → 所有 /api/admin/* 会返回 503")
    if s.behind_proxy:
        problems.append("BEHIND_PROXY=1：会信任 X-Forwarded-For，"
                        "确认前面确实是你的 nginx（否则限流可被绕过）")
    print("\n检查结论：" + ("；".join(problems) if problems else "没有发现问题"))


def cmd_migrate(_: argparse.Namespace) -> None:
    async def run(db, s):
        applied = await db.migrate()
        logging.getLogger("giftwall.cli").info(
            "[数据库] %s，版本 %s，连接%s",
            "已执行迁移 " + ", ".join(applied) if applied else "无待执行迁移",
            await db.server_version(), "正常" if await db.ping() else "失败")
    _run(run, auto_migrate=False)


def cmd_serve(args: argparse.Namespace) -> None:
    import uvicorn
    s = _settings()
    host = args.host or os.environ.get("HOST", "127.0.0.1")
    port = args.port or int(os.environ.get("PORT", "8000"))
    reload_ = args.reload or os.environ.get("DEV_RELOAD", "0") == "1"
    logging.getLogger("giftwall.cli").info("[启动] http://%s:%s/api/docs  数据目录 %s", host, port, s.data_dir)
    uvicorn.run("backend.main:app", host=host, port=port, reload=reload_, log_config=str(SERVER_CONFIG))


def cmd_stats(_: argparse.Namespace) -> None:
    async def run(db, s):
        print(json.dumps(await moderation.stats(db), ensure_ascii=False, indent=2))
    _run(run)


def cmd_queue(args: argparse.Namespace) -> None:
    async def run(db, s):
        rows = await moderation.queue(db, status=args.status, limit=args.limit,
                                      before_id=args.before)
        if not rows:
            print(f"（{args.status} 里空的）"
                  + ("—— 默认策略是上传即公开，所以 pending 本来就该是空的"
                     if args.status == "pending" else ""))
            return
        for r in rows:
            thumb = ""
            if r.has_image:
                from backend.utils import storage
                thumb = f"  缩略图={storage.path_for(s.media_dir, r.image_sha1, 'thumb')}"
            text = (r.text or "").replace("\n", " ")[:40]
            print(f"#{r.id:>7}  {r.status.value:<9}  "
                  f"{r.created_at.strftime(DAY_LABEL) if r.created_at else '-'}  "
                  f"署名={r.nickname or '-'}｜文字={text or '-'}｜"
                  f"图={r.image_width}x{r.image_height}{thumb}")
        print(f"\n下一步：python -m backend.cli reject <id> --reason \"...\"（下架）"
              "或 delete <id>（硬删）")
    _run(run)


def cmd_show(args: argparse.Namespace) -> None:
    async def run(db, s):
        row = await moderation.detail(db, args.id)
        print(json.dumps({k: (v.isoformat() if hasattr(v, "isoformat") else v)
                          for k, v in row.raw.items()}, ensure_ascii=False, indent=2))
    _run(run)


def cmd_approve(args: argparse.Namespace) -> None:
    async def run(db, s):
        row, changed = await moderation.approve(db, args.id)
        print(f"#{row.id} -> {row.status.value}" + ("" if changed else "（本来就在墙上）"))
    _run(run)


def cmd_reject(args: argparse.Namespace) -> None:
    async def run(db, s):
        row, changed = await moderation.reject(db, args.id, args.reason)
        print(f"#{row.id} -> {row.status.value}" + (f"｜备注：{args.reason}" if args.reason else "")
              + ("" if changed else "（已经是驳回状态）"))
    _run(run)


def cmd_delete(args: argparse.Namespace) -> None:
    async def run(db, s):
        row, removed = await moderation.remove(db, s, args.id)
        print(f"已删除 #{row.id}；顺带清掉 {removed} 个图片文件"
              "（若为 0，说明这张图还有别的记录在用）")
    _run(run)


def cmd_gc(args: argparse.Namespace) -> None:
    async def run(db, s):
        from backend.crud import media as media_crud
        orphans = await media_crud.orphan_hashes(db, limit=args.limit)
        if not orphans:
            print("没有孤儿图片。")
            return
        for sha1 in orphans:
            print(sha1)
        if not args.apply:
            print(f"\n共 {len(orphans)} 个候选，只列不删；确认后再加 --apply")
            return
        removed = 0
        for sha1 in orphans:
            removed += await media_service.discard_orphan(db, s, sha1)
        print(f"已删除 {removed} 个文件（{len(orphans)} 个候选）")
    _run(run)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="backend.cli",
                                description=f"祝福墙后端命令行 {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("check", help="只看配置，不连库").set_defaults(func=cmd_check)
    sub.add_parser("migrate", help="执行未跑过的迁移").set_defaults(func=cmd_migrate)

    sv = sub.add_parser("serve", help="本地起服务")
    sv.add_argument("--host", default=None)
    sv.add_argument("--port", type=int, default=None)
    sv.add_argument("--reload", action="store_true")
    sv.set_defaults(func=cmd_serve)

    sub.add_parser("stats", help="各状态数量").set_defaults(func=cmd_stats)

    q = sub.add_parser("queue", help="列内容（默认列墙上最新的）")
    q.add_argument("--status", default="approved", choices=["pending", "approved", "rejected"],
                   help="pending 只有在 REQUIRE_APPROVAL=1 时才会有东西")
    q.add_argument("-n", "--limit", type=int, default=20)
    q.add_argument("--before", type=int, default=None)
    q.set_defaults(func=cmd_queue)

    sh = sub.add_parser("show", help="看一条")
    sh.add_argument("id", type=int)
    sh.set_defaults(func=cmd_show)

    for name, fn in (("approve", cmd_approve), ("reject", cmd_reject), ("delete", cmd_delete)):
        c = sub.add_parser(name, help={"approve": "上架 / 重新上架",
                                       "reject": "下架（记录和文件都留着）",
                                       "delete": "硬删并清理文件"}[name])
        c.add_argument("id", type=int)
        if name == "reject":
            c.add_argument("--reason", default=None)
        c.set_defaults(func=fn)

    g = sub.add_parser("gc", help="清理没人再引用的图片文件")
    g.add_argument("--apply", action="store_true", help="真删（默认只列清单）")
    g.add_argument("--limit", type=int, default=500)
    g.set_defaults(func=cmd_gc)
    return p


def main(argv: list[str] | None = None) -> None:
    configure_console()
    load_env_file()
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
