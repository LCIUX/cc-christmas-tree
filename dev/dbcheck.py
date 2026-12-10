#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据库连接自查：一次问清"这台库到底要什么样的连接"。

写这个脚本的起因（2026-12-10，用户机器上的真实故障）：`main.py` 起不来，
报的是 `ConnectionDoesNotExistError: connection was closed in the middle of operation`，
Windows 上面还叠一层 `WinError 64 指定的网络名不再可用`。
同一个库、同一个密码，换成 psycopg3 是连得上的——差别只在**asyncpg 默认完全不发 SSLRequest**，
而 `pg_hba.conf` 只留 `hostssl` 的服务器收到明文启动包会把连接直接关掉（不给任何错误消息）。
这种"服务器一声不响把连接关了"的形状，从报错文字上是看不出和 TLS 有关的。

用法：双击 `dev\\dbcheck.bat`，或在仓库根跑
    python dev\\dbcheck.py [--dsn postgresql://...]

它只做只读的事：连三次、发两个启动包、把服务器怎么回答的印出来。
不会建库、不会改任何配置文件。密码一律打码。
"""
from __future__ import annotations

import argparse
import asyncio
import os
import socket
import struct
import sys
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / "backend" / ".env"
SSLRequest_CODE = 80877103
PROTOCOL_3 = 196608
MODES = ("disable", "allow", "prefer", "require", "verify-ca", "verify-full")

say = lambda *a: print(*a, flush=True)


def read_env_file(path: Path) -> dict:
    out = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def dsn_parts(dsn: str) -> dict:
    """拆 DSN。支持 unix socket 两种写法（`postgresql://u@/db?host=/var/run/...`）。"""
    p = urlsplit(dsn)
    q = dict(parse_qsl(p.query, keep_blank_values=True))
    host = p.hostname or q.get("host") or ""
    port = p.port or int(q.get("port") or 5432)
    return {
        "unix": host.startswith("/"),
        "host": host,
        "port": port,
        "user": unquote(p.username or q.get("user") or os.environ.get("USER") or "postgres"),
        "password": unquote(p.password or "") if p.password else "",
        "database": (p.path or "").lstrip("/") or q.get("dbname") or "postgres",
        "ssl_in_url": q.get("ssl") or q.get("sslmode") or "",
        "query": q,
    }


def open_socket(parts: dict, timeout: float = 5.0) -> socket.socket:
    if parts["unix"]:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(timeout)
        s.connect(socket_path(parts["host"], parts["port"]))
        return s
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    s.connect((parts["host"], parts["port"]))
    return s


def socket_path(dir_: str, port: int) -> str:
    """PG 的套接字文件名 `.s.PGSQL.<port>`；不存在也让 connect 去报那个更直白的错。"""
    return str(Path(dir_) / f".s.PGSQL.{port}")


def recv1(s: socket.socket) -> str:
    try:
        b = s.recv(1)
    except socket.timeout:
        return "<超时>"
    except OSError as e:
        return f"<读失败 {e}>"
    return b.decode("latin-1") if b else "<连接被关掉，0 字节>"


def read_error(s: socket.socket) -> str:
    """读一条 PG 错误消息（'E' 开头那包），只为把服务器说的话原样印出来。"""
    try:
        head = s.recv(5)
        if len(head) < 5 or head[0:1] != b"E":
            return ""
        n = struct.unpack("!i", head[1:5])[0]
        body = s.recv(n - 5)
        fields = [x for x in body.split(b"\0") if x]
        text = b" ".join(f[1:] for f in fields if len(f) > 1 and f[0:1] in b"SCMQ").decode("utf-8", "replace")
        return text[:160]
    except OSError:
        return ""


def probe_ssl_request(parts: dict) -> str:
    """发 SSLRequest（8 字节）：'S'=愿意加密，'N'=不加密直接说，其他=服务器行为异常。"""
    try:
        s = open_socket(parts)
    except OSError as e:
        return f"<连不上：{e}>"
    try:
        s.sendall(struct.pack("!ii", 8, SSLRequest_CODE))
        ans = recv1(s)
        if ans == "S":
            return "S  (支持 TLS：它会等你做握手)"
        if ans == "N":
            return "N  (它自己不提供 TLS)"
        return ans
    finally:
        s.close()


def probe_plaintext_startup(parts: dict) -> str:
    """直接发明文 StartupMessage（就是 asyncpg 不给 ssl 参数时的做法）。
    被服务器一声不响关掉 = pg_hba 只留了 hostssl。"""
    body = b"".join(x.encode() + b"\0" for x in
                    ("user", parts["user"], "database", parts["database"], "application_name", "dbcheck")) + b"\0"
    try:
        s = open_socket(parts)
    except OSError as e:
        return f"<连不上：{e}>"
    try:
        s.sendall(struct.pack("!ii", len(body) + 8, PROTOCOL_3) + body)
        ans = recv1(s)
        err = read_error(s) if ans == "E" else ""
        if ans == "R":
            return "R  (明文收：它愿意不开加密继续认证)"
        if ans == "E":
            return f"E  (它给了错误消息：{err or '没读全'})"
        if "<" in ans:
            return f"{ans}  <- 这个就是那种最难查的形状：没有错误消息，连接没了"
        return ans
    finally:
        s.close()


def probe_asyncpg(dsn: str, mode: str) -> str:
    """连一次，并用 `pg_stat_ssl` 说这条连接在**服务器那一头**到底有没有加密。

    注意这一列说的是"PG 与它对端"：中间要是隔着 pgbouncer / stunnel / 反代，
    它显示的是 PG↔中间层那一段，不反映你到中间层之间是不是 TLS。
    """
    try:
        import asyncpg
    except ImportError:
        return "<没装 asyncpg>"
    kw = {} if mode == "<默认>" else {"ssl": mode}

    async def go():
        conn = await asyncpg.connect(dsn, timeout=8, **kw)
        try:
            # pg_stat_ssl 是按"这条连接"看的，最诚实：它说 ssl=false 就是没加密，
            # 别看 current_setting 那些全局开关（那说的是服务器配了什么，不是这条连接走了什么）
            row = await conn.fetchrow(
                "select ssl, version, cipher from pg_stat_ssl where pid = pg_backend_pid()")
            return dict(row or {})
        finally:
            await conn.close()
    try:
        got = asyncio.run(asyncio.wait_for(go(), timeout=20))
        if got:
            state = "加密" if got.get("ssl") else "明文"
            return f"连上了（这条连接：{state} {got.get('version') or ''} {got.get('cipher') or ''}）".rstrip()
        return "连上了（没查到 pg_stat_ssl 那一行，权限不够？）"
    except asyncio.TimeoutError:
        return "超时（20 秒没回）"
    except Exception as e:
        return f"{type(e).__name__}: {str(e)[:120]}"


def verdict(parts: dict, ssl_ans: str, plain_ans: str, asyncpg_results: dict) -> list[str]:
    """把上面几段的观察合成一句人话。规则刻意写得很窄：拿不准就让人把原文贴回来，
    而不是编一个听上去合理的结论（这一次我已经错过一次）。"""
    lines: list[str] = []
    server_tls = ssl_ans.startswith("S")
    server_no_tls = ssl_ans.startswith("N")
    server_dead = ssl_ans.startswith("<") or ssl_ans.startswith("E")
    plain_dead = plain_ans.startswith("<") or "0 字节" in plain_ans
    ok_modes = [m for m, r in asyncpg_results.items() if r.startswith("连上了")]
    unusable = [m for m, r in asyncpg_results.items() if r.startswith("<")]
    bad_modes = [m for m, r in asyncpg_results.items()
                 if not r.startswith("连上了") and not r.startswith("<")]
    if unusable:
        return ["  asyncpg 在**当前这个 Python** 里没装，第三、四段等于没测，结论不可信。",
                f"  现在用的是：{sys.executable}",
                "  换成交给后端的那个解释器再跑一遍：双击 dev\\dbcheck.bat（它会优先用 .venv），"
                "或 `\"<那个 python 的完整路径>\" dev\\dbcheck.py`"]

    if parts["unix"]:
        lines.append("  unix socket：TLS 这一项在这条路上没有意义（代码也不会注入 ssl=）。")
        if bad_modes and not ok_modes:
            lines.append("  但 asyncpg 在这台库上一种模式都连不上，那不是 TLS 的事："
                         "多半是认证方式或权限，把 [3] 那几行原文贴回来。")
        return lines

    encrypted_ok = [m for m in ok_modes if m in ("prefer", "require", "<默认>")]
    only_plain = bool(ok_modes) and set(ok_modes) <= {"disable"}

    # 服务器在启动阶段就回了一条错误消息 —— 这条排在最前面：
    # asyncpg 在 Windows 上经常读不到它（发完 FATAL 就关连接，proactor 竞态把消息吞了），
    # 于是屏幕上只剩"connection was closed…"。真相其实已经印在 [2] 里了。
    if plain_ans.startswith("E"):
        lines.append("  关键发现：**明文启动包服务器是收的，而且回了一条 FATAL 错误消息**（就在上面 [2]）。")
        lines.append("  而 asyncpg 只看到 connection was closed in the middle of operation ——")
        lines.append("  这是 Windows proactor 的已知竞态：服务器发完 FATAL 立刻关连接，客户端来不及读，")
        lines.append("  消息就丢了。所以**按 [2] 那句消息去改，别按 TLS 改**：")
        lines.append("  `数据库 xxx 不存在` -> main.py 现在会自己问 pg_database 并建库；")
        lines.append("  `permission denied` / 没有 pg_hba 条目 -> 是角色与 pg_hba 的事。")
        return lines

    if ok_modes and "<默认>" in ok_modes:
        lines.append("  asyncpg 默认就能连上 -> TLS 协商不是你的问题。")
        lines.append("  要是 main.py 仍然起不来，把它的报错原文贴回来（别只贴最后一行）。")
        return lines

    # 库名不存在要单独认出来。注意这条**只能从 asyncpg 那几行读**：
    # [2] 的明文启动包探测只读到 `R`（认证请求）就结束了——PG 是"先认证、后报库不存在"，
    # 不把 scram 走完就拿不到那句 FATAL。反过来 Windows 上 asyncpg 常常又读不到它
    # （服务器发完 FATAL 立刻关连接，proactor 竞态把消息吞了），所以两边都要看。
    missing = [r for r in asyncpg_results.values() if "does not exist" in r.lower()]
    if missing and not ok_modes:
        lines.append("  形状：连接层是通的，报的是**目标库不存在**：" + missing[0][:120])
        lines.append("  main.py 现在会先问维护库的 pg_database、没有就替你 CREATE DATABASE，"
                     "重跑一次即可；这里不建库是因为 dbcheck 只做只读的事。")
        return lines

    if only_plain and server_tls:
        lines.append("  形状：库答应加密（SSLRequest 答 S），可 asyncpg 只有 ssl=disable 进得去")
        lines.append("        -> **TLS 握手这一步过不去**（证书/协议版本/密码套件，")
        lines.append("        或者中间有安全软件在拦这条连接）。")
        lines.append("        本机回环上可以先 backend/.env 写 DB_SSL=disable 跑起来；")
        lines.append("        库不在同一台机器上时这只是权宜，得回头查服务器端 ssl_* 与中间设备。")
        return lines

    if plain_dead and encrypted_ok:
        lines.append("  形状：库只接受加密连接（SSLRequest 答 S，明文启动包被关掉）。")
        lines.append(f"        能连上的模式：{', '.join(ok_modes)}；"
                     f"backend/.env 写 DB_SSL={encrypted_ok[0]} 即可。")
        return lines

    if plain_dead and not ok_modes:
        lines.append("  加密和不加密都不收，asyncpg 一种模式都没连上 -> 不是协商方式的事。")
        lines.append("        看 [3] 里的报错：`no pg_hba.conf entry` 是 pg_hba 没放行这条来源；")
        lines.append("        认证失败是密码/角色；都不像就把整段贴回来。")
        return lines

    if server_no_tls and ok_modes:
        lines.append("  形状：库不提供 TLS（答 N），asyncpg 走明文连上了。")
        lines.append("        DB_SSL 保持留空就行；要真加密得先在服务器上开 ssl 并改 pg_hba。")
        return lines

    if server_no_tls and not ok_modes:
        lines.append("  库不提供 TLS，asyncpg 全模式失败 -> 与加密无关。")
        lines.append("        看 [3] 第一行（<默认>）的报错：认证方式（scram/trust）、库名、权限都长那样。")
        return lines

    if "connection refused" in ssl_ans.lower():
        lines.append("  这个端口上没人监听：PostgreSQL 服务没起、端口写错、或者库在另一台机器上。")
        lines.append("        Windows 上先 services.msc 找 postgresql-x64-* 启动它，"
                     "再核对 backend/.env 里 DATABASE_URL 的端口。")
        return lines

    if server_dead:
        lines.append("  连 SSLRequest 都没正常回答（端口上可能不是 PostgreSQL，或中间有设备在掐）。")
        lines.append("        先用 psql 试一次同一个 DSN：psql 也连不上就是服务端/网络，与本项目无关。")
        return lines

    lines.append("  没落到已知形状。把上面 [1]-[3] 的输出整段贴回来再判断，别只贴最后一行。")
    return lines


def main() -> int:
    ap = argparse.ArgumentParser(description="PostgreSQL 连接自查（只读）")
    ap.add_argument("--dsn", default=None, help="不写就用环境变量 DATABASE_URL，再不行用 backend/.env 里那行")
    a = ap.parse_args()

    cur = read_env_file(ENV_FILE)
    dsn = a.dsn or os.environ.get("DATABASE_URL") or cur.get("DATABASE_URL") or ""
    if not dsn:
        say("没有 DATABASE_URL：传 --dsn，或者先把 backend/.env.example 复制成 backend/.env 填好。")
        return 2
    db_ssl = os.environ.get("DB_SSL", cur.get("DB_SSL", ""))
    parts = dsn_parts(dsn)
    shown = dsn.split("://", 1)[-1]
    for secret in (parts["password"],):
        if secret:
            shown = shown.replace(secret, "***")

    say("=" * 72)
    say("DSN      :", shown)
    say("目标     :", "unix socket " + parts["host"] if parts["unix"] else f"{parts['host']}:{parts['port']}")
    say("库/用户  :", f"{parts['database']} / {parts['user']}")
    say("URL 里写的 ssl:", parts["ssl_in_url"] or "(没写)")
    say("DB_SSL   :", repr(db_ssl) if db_ssl else "(没写 = 交给 asyncpg 自己，实测它默认就会先发 SSLRequest)")
    say("可选值   :", " / ".join(MODES))
    say("=" * 72)

    say("\n[1] SSLRequest（问它要不要加密）")
    ssl_ans = probe_ssl_request(parts) if not parts["unix"] else "(unix socket 不测)"
    say("    ->", ssl_ans)

    say("\n[2] 明文 StartupMessage（= 显式写 ssl=disable 时的做法）")
    plain_ans = probe_plaintext_startup(parts) if not parts["unix"] else "(unix socket 不测)"
    say("    ->", plain_ans)

    say("\n[3] 真用 asyncpg 连一遍（这才是后端会走的路）")
    say("    注意：<默认> 就是什么都不传。实测 asyncpg 0.30/0.31 在这个状态下**也会先发 SSLRequest**，")
    say("    所以它连不上时，别急着怪 TLS，先看 [1][2] 服务器自己怎么说。")
    asyncpg_results: dict[str, str] = {}
    for mode in ("<默认>", "disable", "prefer", "require"):
        asyncpg_results[mode] = probe_asyncpg(dsn, mode)
        say(f"    ssl={mode:9} ->", asyncpg_results[mode])

    say("\n[4] 对照：psycopg3（libpq 的默认也是 prefer，所以你以前用它连得上的那条路）")
    try:
        import psycopg
    except ImportError:
        say("    <没装 psycopg，跳过>")
    else:
        for mode in ("prefer", "disable"):
            try:
                with psycopg.connect(dsn, sslmode=mode, connect_timeout=8) as conn:
                    say(f"    sslmode={mode:7} -> 连上了", conn.execute("select 1").fetchone())
            except Exception as e:
                say(f"    sslmode={mode:7} -> {type(e).__name__}: {str(e)[:110]}")

    say("\n判断:")
    for ln in verdict(parts, ssl_ans, plain_ans, asyncpg_results):
        say(ln)
    say("\n改法: 编辑 backend/.env 里 DB_SSL= 那一行（留空 = 交给 asyncpg 自己），然后重跑 main.py。")
    say("      这个文件在 .gitignore 里，改它不会进仓库。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
