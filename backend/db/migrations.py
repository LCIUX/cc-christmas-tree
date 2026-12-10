"""迁移执行器。

已实测的两条前提（Python 3.10 / psycopg 3.3 / PostgreSQL 16）：
  1. 没有参数时 conn.execute() 走 simple 协议，一次能吃下整个 .sql 脚本，
     包括 `$$ ... $$` 的 plpgsql 触发器块 → 所以不自己拆句（拆句在 dollar quote 上必错）。
  2. 迁移里全是 DDL，PG 的 DDL 可事务，所以整个文件包在一个 transaction 里：
     中途失败就整个回滚，不会出现"表建了一半、记录也写了"的脏状态。

规则：已执行过的文件内容变了就直接拒绝启动。改历史迁移是"线上库和本地库长得不一样"
的头号来源，宁可加一个编号更大的文件。
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from psycopg_pool import AsyncConnectionPool

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"

_BOOTSTRAP = """
create table if not exists schema_migrations (
    filename   text primary key,
    checksum   text not null,
    applied_at timestamptz not null default now()
);
"""


class MigrationError(RuntimeError):
    pass


def _files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        raise MigrationError(f"迁移目录不存在：{directory}")
    return sorted(directory.glob("*.sql"), key=lambda p: p.name)


async def apply(pool: AsyncConnectionPool,
                directory: Path | str = MIGRATIONS_DIR) -> list[str]:
    """按文件名顺序执行未跑过的迁移，返回本次真正执行的文件名。"""
    target = Path(directory)
    applied: list[str] = []
    async with pool.connection() as conn:
        async with conn.transaction():
            await conn.execute(_BOOTSTRAP)
        for path in _files(target):
            checksum = hashlib.sha256(path.read_bytes()).hexdigest()
            cur = await conn.execute(
                "select checksum from schema_migrations where filename = %s", (path.name,)
            )
            row = await cur.fetchone()
            if row is not None:
                if row["checksum"] != checksum:
                    raise MigrationError(
                        f"迁移 {path.name} 已执行过但内容变了；"
                        f"请新建一个编号更大的迁移文件，不要改历史。"
                    )
                continue
            async with conn.transaction():
                await conn.execute(path.read_text(encoding="utf-8"))
                await conn.execute(
                    "insert into schema_migrations (filename, checksum) values (%s, %s)",
                    (path.name, checksum),
                )
            applied.append(path.name)
    return applied


def checksums(directory: Path | str = MIGRATIONS_DIR) -> dict[str, str]:
    """给运维看：本地每个迁移的哈希（和线上 schema_migrations 对得上才安心）。"""
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()[:12]
            for p in _files(Path(directory))}
