#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dev/up.py —— 一条命令把整站在本机跑起来。

三件事按顺序做：

  1. 真 PostgreSQL        pgserver 自带的 PG 16 二进制（不用装服务、不用 docker）
                          —— 如果 backend/.env 里已经写了 DATABASE_URL，就直接用你的库
  2. 后端 API             python -m uvicorn backend.main:app -> 127.0.0.1:8080
  3. 静态站 + /api 反代    本文件 -> 0.0.0.0:8765

为什么第 3 步要自己搭一层反代，而不是让页面直接打 :8080：
那样前端会用它上线后的默认值 `apiBase = "/api"`（同源），本地看到的就是将来
nginx 干的事；否则"CORS + 跨端口"这条路径只在你自己电脑上生效，等于没测。

控制台只打 ASCII——Windows 控制台默认是 cp936，中文和箭头容易变成乱码或报错。
中文说明都在 dev/README.md 里。
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FRONTEND = ROOT / "frontend"
ENV_FILE = ROOT / "backend" / ".env"

# 转发时不该原样带过去的头部（逐跳头部 + 两个会让我们看不懂的）
_STRIP_REQ = {"host", "connection", "keep-alive", "content-length",
              "accept-encoding", "proxy-connection", "te", "trailers", "upgrade"}
_STRIP_RESP = {"connection", "keep-alive", "content-length", "transfer-encoding",
               "upgrade", "proxy-authenticate", "proxy-authorization", "date", "server"}

log = lambda *a: print(*a, flush=True)


# --------------------------------------------------------------------------- #
#  1. 数据库
# --------------------------------------------------------------------------- #
def read_env_file(path: Path) -> dict:
    """只读 key=value，够 .env 用了；注释和空行跳过。"""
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


def write_env_file(path: Path, values: dict) -> None:
    """没有 .env 才生成，有就一个字节都不动（那可能是你自己改过的）。"""
    head = (
        "# 本地开发用的配置。这个文件在 .gitignore 里，不会进仓库。\n"
        "# 键的完整列表见 backend/.env.example，分层含义见 backend/README.md。\n"
    )
    body = "".join(f"{k}={v}\n" for k, v in values.items())
    path.write_text(head + "\n" + body, encoding="utf-8")
    log(f"[db] wrote {path.relative_to(ROOT)}")


def ensure_db(args):
    """返回 (dsn, admin_token, 是否是我们自己起的 pgserver)。"""
    cur = read_env_file(ENV_FILE)
    token = cur.get("ADMIN_TOKEN") or "".join(
        "%02x" % b for b in os.urandom(16))

    if cur.get("DATABASE_URL"):
        log("[db] using DATABASE_URL from backend/.env (your own PostgreSQL)")
        return cur["DATABASE_URL"], token, None

    try:
        import pgserver
    except ImportError:
        log("[db] pgserver is not installed. Either:")
        log("       pip install pgserver        (one command, no installer)")
        log("   or write DATABASE_URL=... into backend/.env to use your own PostgreSQL.")
        sys.exit(2)

    pgdir = Path(args.db_dir).resolve()
    if args.reset and pgdir.exists():
        log(f"[db] --reset: removing {pgdir}")
        subprocess.run([sys.executable, "-c",
                        f"import shutil,sys; shutil.rmtree({str(pgdir)!r}, ignore_errors=True)"])
    pgdir.mkdir(parents=True, exist_ok=True)
    log(f"[db] starting embedded PostgreSQL 16 in {pgdir} ...")
    t0 = time.time()
    srv = pgserver.get_server(str(pgdir), cleanup_mode=None)
    try:                                   # 首次会建库；已存在就报错，忽略即可
        srv.psql("CREATE DATABASE giftwall")
        log("[db] created database giftwall")
    except Exception:
        log("[db] database giftwall already exists")
    dsn = srv.get_uri("giftwall")
    log(f"[db] ready in {time.time() - t0:.1f}s")

    if not ENV_FILE.exists():
        write_env_file(ENV_FILE, {
            "DATABASE_URL": dsn,
            "ADMIN_TOKEN": token,
            "DATA_DIR": "backend/data",
            "AUTO_MIGRATE": "1",
            "SITE_NAME": "tingting-dev",
            "REQUIRE_APPROVAL": "0",
        })
    return dsn, token, srv


def backend_env(dsn: str, token: str, data_dir: str) -> dict:
    env = dict(os.environ)
    env.update({
        "DATABASE_URL": dsn,
        "ADMIN_TOKEN": token,
        "DATA_DIR": data_dir,
        "AUTO_MIGRATE": "1",
        "BEHIND_PROXY": "1",          # 反代在本机，X-Forwarded-For 由 dev 代理写
        "SITE_NAME": env.get("SITE_NAME", "tingting-dev"),
    })
    return env


def run_cli(env: dict, *cli_args: str) -> int:
    """跑 python -m backend.cli …，cwd 必须是仓库根（backend 是包名）。"""
    p = subprocess.run([sys.executable, "-m", "backend.cli", *cli_args],
                       cwd=str(ROOT), env=env)
    return p.returncode


# --------------------------------------------------------------------------- #
#  2/3. 静态站 + /api 反代
# --------------------------------------------------------------------------- #
class DevHandler(SimpleHTTPRequestHandler):
    """GET 走 frontend/，/api* 丢给 uvicorn。行为刻意做小：只做本地开发需要的部分。"""

    api_base = "http://127.0.0.1:8080"
    site_origin = "http://127.0.0.1:8765"

    def translate_path(self, path):        # 忽略 query/fragment，交给父类做余下的
        return super().translate_path(path.split("?", 1)[0].split("#", 1)[0])

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")   # 本地永远要最新的那份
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
        headers["X-Forwarded-For"] = "127.0.0.1"
        headers["X-Forwarded-Proto"] = "http"
        headers["Host"] = self.headers.get("Host") or "127.0.0.1"
        req = urllib.request.Request(self.api_base + self.path, data=body,
                                     method=self.command, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                self._relay(r.status, r.headers, r.read())
        except urllib.error.HTTPError as e:          # 4xx/5xx 也是合法响应，要原样转
            self._relay(e.code, e.headers, e.read())
        except Exception as e:                       # 后端没起来 / 连不上
            payload = json.dumps({"error": {
                "code": "bad_gateway",
                "message": "后端进程没在跑（dev 代理连不上 " + self.api_base + "）。"
                           "看一下跑 dev\\start.bat 的那个窗口有没有报错。",
                "detail": {"proxy": str(e)[:200]},
            }}, ensure_ascii=False).encode("utf-8")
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

    def log_message(self, fmt, *a):        # 少刷屏：只留 API 相关的行
        line = fmt % a
        if self.path.startswith("/api"):
            log(f"[api ] {self.command} {self.path} -> {line.split(') [')[-1].rstrip(']') if ') [' in line else line}")


def port_free(port: int) -> bool:
    """能不能占这个端口。上一次被硬关掉（关窗口而不是 Ctrl+C）会把 uvicorn 留下，
    这时直接报错比让它 bind 失败再吐一屏 traceback 好懂得多。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) != 0


def lan_ip() -> str:
    """挑一个本机对外网卡的地址给手机用（不真发包）。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 53))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def wait_api(base: str, timeout: float = 90.0) -> bool:
    t0 = time.time()
    last = ""
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(base + "/api/healthz", timeout=3) as r:
                if r.status == 200:
                    log("[api] healthy")
                    return True
                last = f"healthz -> {r.status}"
        except Exception as e:
            last = str(e)[:120]
            time.sleep(0.5)
    log(f"[api] NOT ready after {timeout:.0f}s ({last})")
    return False


# --------------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser(description="local dev: PostgreSQL + API + static site")
    ap.add_argument("--site-port", type=int, default=8765)
    ap.add_argument("--api-port", type=int, default=8080)
    ap.add_argument("--db-dir", default=str(ROOT / ".devdb"),
                    help="embedded PostgreSQL 的数据目录")
    ap.add_argument("--media-dir", default=str(ROOT / "backend" / "data"),
                    help="上传图片落盘目录（已在 .gitignore 里）")
    ap.add_argument("--reset", action="store_true", help="先把 .devdb 删干净，从空库开始")
    ap.add_argument("--keep-db", action="store_true",
                    help="退出时不关内嵌 PostgreSQL（这样别的终端还能用 backend.cli 连它）")
    ap.add_argument("--local-only", action="store_true", help="只听 127.0.0.1，手机访问不了")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    for name, port in (("site", args.site_port), ("api", args.api_port)):
        if not port_free(port):
            log(f"[port] {name} port {port} is already in use.")
            log("       an earlier run may still be alive - close that window with Ctrl+C, or")
            log(f"       pick other ports:  dev\\up.py --site-port {port + 100} --api-port {port + 1}")
            return 5

    for mod, why in (("fastapi", "backend/requirements.txt"),
                     ("uvicorn", "backend/requirements.txt"),
                     ("psycopg", "backend/requirements.txt"),
                     ("PIL", "backend/requirements.txt")):
        try:
            __import__(mod)
        except ImportError:
            log(f"[env] missing module {mod!r}. Run:  pip install -r {why}")
            return 2

    dsn, token, srv = ensure_db(args)
    env = backend_env(dsn, token, str(Path(args.media_dir).resolve()))
    api_base = f"http://127.0.0.1:{args.api_port}"

    log("[db] applying migrations ...")
    if run_cli(env, "migrate") != 0:
        log("[db] migrate failed - see the output above")
        return 3
    log("[db] " + ("ok (server at " + dsn.rsplit("@", 1)[-1] + ")"))

    log(f"[api] uvicorn -> {api_base}  (docs: {api_base}/api/docs)")
    child = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.main:app",
         "--host", "127.0.0.1", "--port", str(args.api_port), "--log-level", "info"],
        cwd=str(ROOT), env=env)

    for ext, mime in ((".webp", "image/webp"), (".woff2", "font/woff2"),
                      (".mp3", "audio/mpeg"), (".svg", "image/svg+xml"),
                      (".js", "text/javascript; charset=utf-8")):
        mimetypes.add_type(mime, ext)
    DevHandler.api_base = api_base
    host = "127.0.0.1" if args.local_only else "0.0.0.0"
    origin = f"http://127.0.0.1:{args.site_port}"
    DevHandler.site_origin = origin

    if not wait_api(api_base):
        child.terminate()
        return 4

    httpd = ThreadingHTTPServer((host, args.site_port),
                                lambda *a, **kw: DevHandler(*a, directory=str(FRONTEND), **kw))
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    urls = [f"{origin}/"]
    if not args.local_only:
        urls.append(f"http://{lan_ip()}:{args.site_port}/   (phone on the same Wi-Fi)")
    log("")
    log("=" * 66)
    log("  site is up:")
    for u in urls:
        log("    " + u)
    log(f"  api:  {api_base}/api   docs: {api_base}/api/docs")
    log(f"  admin token (for python -m backend.cli ...): {token}")
    log("  Ctrl+C stops everything.")
    log("=" * 66)
    if not args.no_browser:
        webbrowser.open(origin + "/")

    try:
        while child.poll() is None:
            time.sleep(0.5)
        log("[api] uvicorn exited with code %s - shutting the site down" % child.returncode)
        return 1 if child.returncode else 0
    except KeyboardInterrupt:
        log("")
        log("[dev] stopping ...")
    finally:
        httpd.shutdown()
        if child.poll() is None:
            child.terminate()
            for _ in range(40):
                if child.poll() is not None:
                    break
                time.sleep(0.1)
            if child.poll() is None:
                child.kill()
        if srv is not None and not args.keep_db:
            try:
                srv.cleanup()          # 停 postgres 进程；数据留在 .devdb 里，下次继续用
                log("[db] postgres stopped (data kept in %s)" % args.db_dir)
            except Exception as e:
                log("[db] cleanup note: %s" % e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
