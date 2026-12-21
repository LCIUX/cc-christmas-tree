"""命令行入口的几条断言。

为什么要单独测 cli：它是"后台页面还没有的这段时间"的主要审核手段，也是
`main.py --keep-db` 之后在另一个终端能直接用的那一条路。这条路全靠
"配置写在 backend/.env 里、进程环境里一个变量都没有也能跑"，
而这一点恰好最容易被"反正 uvicorn 那条路是好的"掩盖过去。
"""
from __future__ import annotations

import asyncio
import os

import pytest

from backend import cli
from backend.core.config import sqlalchemy_url
from backend.db import migrations

MANAGED = ("DATABASE_URL", "DATA_DIR", "ADMIN_TOKEN", "AUTO_MIGRATE", "SITE_NAME",
           "POOL_MIN_SIZE", "POOL_MAX_SIZE", "POOL_TIMEOUT")


def test_env_文件补进环境但不覆盖已有的(tmp_path, monkeypatch):
    f = tmp_path / "t.env"
    f.write_text('# 注释跳过\n'
                 '\n'
                 'DATABASE_URL="postgresql://u:p@127.0.0.1:5432/mytree"\n'
                 "ADMIN_TOKEN=tok-from-file\n", encoding="utf-8")
    for key in MANAGED:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("DATA_DIR", "/from/systemd")   # 真环境变量是权威，只是这里没写它

    assert cli.load_env_file(f) == 2
    # 这条只管"文件有没有读进环境"；TLS 那一项归 test_config 管，所以这里只看前缀
    assert sqlalchemy_url(os.environ["DATABASE_URL"]).startswith(
        "postgresql+asyncpg://u:p@127.0.0.1:5432/mytree")
    assert os.environ["ADMIN_TOKEN"] == "tok-from-file"
    assert os.environ["DATA_DIR"] == "/from/systemd"      # 没被文件里的值盖掉


def test_env_文件不存在时安静跳过(tmp_path):
    assert cli.load_env_file(tmp_path / "nope.env") == 0


def test_env_文件的解析规则就那三条(tmp_path):
    """极简是有意的：这个文件给运维看，一眼读得懂比能写花活重要。"""
    from backend.core import envfile

    f = tmp_path / "t.env"
    f.write_text("\n"
                 "# 注释跳过\n"
                 "A=1\n"
                 'B="带引号"\n'
                 "E=has=equals\n"          # 值里可以再带 =
                 "没有等号的那行\n", encoding="utf-8")
    assert envfile.parse(f) == {"A": "1", "B": "带引号", "E": "has=equals"}
    # 只有**成对**的引号才剥。单边留着：密码里带一个引号时被吃掉一截最难查
    f.write_text('F="没闭合\nG=\'两边都有\'\n', encoding="utf-8")
    assert envfile.parse(f) == {"F": '"没闭合', "G": "两边都有"}


def test_alembic_ini_只准写_ascii():
    """Alembic 读 ini 用的是 `configparser.read(..., encoding="locale")`
    （`alembic/util/compat.py:read_config_parser`），而 zh-CN 的 Windows 上 locale 就是 **GBK**。
    这个文件里写过中文注释，于是在用户机器上报的是：

        UnicodeDecodeError: 'gbk' codec can't decode byte 0xaf in position 24

    发生在**解析 ini 这一步**，跟数据库、跟迁移内容都没关系，但它把 AUTO_MIGRATE 整个打死在启动里，
    看起来像"数据库连不上"。所以 ini（和 mako 模板）只准 ASCII，以免 Windows 上的配置解析失败。
    """
    from pathlib import Path
    backend_dir = Path(__file__).resolve().parents[1]
    for rel in ("alembic.ini", "alembic/script.py.mako"):
        p = backend_dir / rel
        raw = p.read_bytes()
        assert max(raw) < 128, (
            f"{rel} 里有非 ASCII 字节（第 {next(i for i, b in enumerate(raw) if b > 127) + 1} 个）")
        if p.suffix != ".ini":
            continue          # mako 只查字节；拿 ConfigParser 读模板会被它自己的 %{} 气到
        import configparser

        cp = configparser.ConfigParser()
        assert cp.read(str(p), encoding="gbk"), f"{rel} 用 gbk 读不回来"
        assert cp.sections(), f"{rel} 读出来是空的"


def test_命令行敲的_alembic_也能跑(pg_dsn):
    """直接运行 `python -m alembic -c backend\\alembic.ini …`，
    那就要 alembic.ini 的 `script_location = %(here)s/alembic`、env.py 自己补 sys.path
    这两件事都成立。用真 DSN 跑 `current`，顺带验异步 env 能连上库、能报出版本号。
    """
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    env = {**os.environ, "DATABASE_URL": pg_dsn, "PYTHONPATH": str(root),
           "PYTHONIOENCODING": "utf-8"}
    env.pop("ALEMBIC_NO_LOGGING", None)

    def run(*argv) -> str:
        p = subprocess.run([sys.executable, "-m", "alembic", "-c", "backend/alembic.ini", *argv],
                           cwd=str(root), env=env, capture_output=True, encoding="utf-8", timeout=120)
        assert p.returncode == 0, p.stdout + p.stderr
        return (p.stdout + p.stderr).strip()

    head = migrations.script(pg_dsn).get_current_head()
    assert head in run("heads")
    run("upgrade", "head")   # 单独运行时也能从空测试库开始。
    assert head in run("current")
    assert head in run("history")


def test_cli_migrate_只靠_env_文件就能把库升到最新(pg_dsn, tmp_path, monkeypatch):
    """环境里一个 DATABASE_URL 都没有，配置全部来自那个文件——跑真迁移。"""
    env = tmp_path / "cli.env"
    env.write_text(f"DATABASE_URL={pg_dsn}\nDATA_DIR={tmp_path / 'data'}\nAUTO_MIGRATE=1\n",
                   encoding="utf-8")
    for key in MANAGED:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(cli, "ENV_FILE", env)

    with pytest.raises(SystemExit) as gone:      # cli.main 一律以退出码结束
        cli.main(["migrate"])
    assert gone.value.code in (None, 0), f"migrate 退出码 {gone.value.code}"

    at_head = asyncio.run(migrations.current_revision(pg_dsn))
    assert at_head == migrations.script(pg_dsn).get_current_head()
