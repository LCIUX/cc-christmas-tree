# 本地把前后端一起跑起来

## 入口就一个文件：仓库根的 `main.py`

跑它就有全套——内嵌 PostgreSQL + FastAPI 接口 + 静态站（带 `/api` 反代）。
停它也停全套（Ctrl+C，或 PyCharm 的红色 Stop）。

**PyCharm 里**：第一次先把解释器指到 `.venv`（Settings → Project → Python Interpreter →
Add Interpreter → Add Local Interpreter → Existing → 选 `.venv\Scripts\python.exe`），
然后在编辑器里打开 `main.py`，右键 → **Run 'main'**。以后每次就是一下。

**没开 PyCharm 或者还没建 `.venv`**：双击 **`dev\start.bat`**。它负责找 Python、
建 `.venv`、装依赖（`backend/requirements.txt` + `pgserver`），最后跑 `main.py --open`。

起来之后浏览器地址是：

**<http://127.0.0.1:8765/>** ← 页面在这里，前后端都通

窗口里还会打一个局域网地址（形如 `http://192.168.x.x:8765/`），**手机连同一路由器就能打开它试上传**。
第一次 Windows 防火墙会问，勾"专用网络"允许；不想让局域网访问就加 `--local-only`。

## 各端口是什么

| 端口 | 谁 | 作用 |
| --- | --- | --- |
| `8765` | `main.py` 里的 dev 服务器 | 发 `frontend/` 静态文件，并把 `/api/*` 转给 8080（顶替生产环境的 nginx） |
| `8080` | uvicorn + FastAPI | 接口；Swagger 在 <http://127.0.0.1:8080/api/docs> |
| 内嵌 | pgserver 起的 PostgreSQL 16 | 只在 127.0.0.1，数据在 `.devdb/`，库名 `mytree` |

页面用的是它上线后的默认配置 `apiBase = "/api"`（同源），所以本地没有任何只在开发机生效的
CORS 特例——本地看到的行为就是将来 nginx 之后的行为。真要连别的后端，才在网址后面加
`?api=http://主机:端口/api`。

## 参数

直接 Run 用的就是默认值。要带参数就右键 Run 之前 Edit Configuration 里填
`Script parameters`（或者用命令行）：

```
.venv\Scripts\python.exe main.py --reset            # 从空库空盘开始（删 .devdb 和 backend/data）
.venv\Scripts\python.exe main.py --reload           # 改后端代码自动重载
.venv\Scripts\python.exe main.py --no-site          # 只要数据库 + 接口
.venv\Scripts\python.exe main.py --keep-db          # 退出时留着 PostgreSQL，别的终端能继续连它
.venv\Scripts\python.exe main.py --site-port 8899 --api-port 8123
.venv\Scripts\python.exe main.py --local-only --migrate
```

`--open` 是唯一建议只在双击脚本里带的：它启动完自动开浏览器，自己反复重跑时每跑一次会多开一个标签页。

## 数据落在哪

- `.devdb/` —— 内嵌 PostgreSQL 的整个数据目录（gitignored）。停掉服务它还在，下次起来内容照旧。
- `backend/data/media/` —— 上传后重编码出的 WebP 主图与缩略图（gitignored）。
- `backend/.env` —— 第一次运行自动生成（`DATABASE_URL` / `ADMIN_TOKEN` / `DATA_DIR` 等）。
  **已存在就绝不覆盖**，那是你可能自己改过的。想彻底换库就删掉它再跑，或者直接把
  `DATABASE_URL` 改成你自己的 PostgreSQL——脚本看到它已有值就不再内嵌起库。
  写最普通的形式就够了：`postgresql://postgres:密码@127.0.0.1:5432/mytree`，
  `+asyncpg` 由代码补（`backend/core/config.py::sqlalchemy_url`）；库不存在时 `main.py` 会自己建。

## 改代码之后

- 改 `frontend/` 里的任何东西 → 浏览器刷新即可（dev 服务器一律回 `Cache-Control: no-store`，
  不会像在真机上那样吃缓存）。
- 改后端 → 重启 `main.py`；嫌烦就加 `--reload`。
- **改了表结构**（`backend/models/` 里加列、加索引、动约束）→ 别只重启：
  先生成一条迁移，再让启动流程把它跑上。

  ```powershell
  .venv\Scripts\python.exe -m alembic -c backend\alembic.ini revision --autogenerate -m "加个字段"
  .venv\Scripts\python.exe main.py --migrate
  ```

  忘了生成也不会偷偷跑掉：`pytest` 里有一条拿真库比模型 (`compare_metadata`) 的用例，
  有差异就红。手工在 psql 里 ALTER 开发库同样会被它抓到。

## 审核（后台页面还没写，先用命令行）

`backend.cli` 自己会把 `backend/.env` 读进来（**已存在的环境变量优先**，容器里 `Environment=` 才是权威），
所以开个新终端直接敲就行，不用先加载什么：

```powershell
.venv\Scripts\python.exe -m backend.cli queue            # 墙上最新的（要看摘哪条）
.venv\Scripts\python.exe -m backend.cli reject 12 --reason "广告"
.venv\Scripts\python.exe -m backend.cli approve 12
.venv\Scripts\python.exe -m backend.cli stats
.venv\Scripts\python.exe -m backend.cli gc               # 没人引用的图片（只列不删，加 --apply 才删）
```

`dev\env.ps1` 还是留着了：想亲手起 `uvicorn`（不走 `main.py`）、或者想让 PowerShell 里
`$env:ADMIN_TOKEN` 有值好抄的时候才需要它。

`ADMIN_TOKEN` 在 `main.py` 启动时那个横幅里也印了一份。想改成先审后发：把
`backend/.env` 里的 `REQUIRE_APPROVAL` 改成 `1` 再重启——状态机一直在库里，不用改代码。

## 停了之后端口还被占？

正常按 Ctrl+C 一定干净。但**直接关掉窗口**或 PyCharm 的 Stop 是硬杀主进程，
`uvicorn` 可能留在后面占着 8080。两道防线：

1. Windows 上 `main.py` 会把子进程挂进一个 Job Object（`KILL_ON_JOB_CLOSE`），
   主进程一死系统连带杀掉子进程——不依赖 atexit，硬杀也管用。
2. 万一上面这招在这台机器上不生效，`main.py` 在 `.devdb/run.json` 里记了自己起过的进程 pid；
   下次启动发现端口被占且占端口的正是我们记过的那个 pid，就先收掉它再继续。
   **不是自己起的进程绝不乱杀**，那种情况它会打印端口号让你换 `--api-port`。

## 常见问题

**`python` 没找到** → `winget install -id Python.Python.3.12`，装时勾 Add python.exe to PATH，再双击。

**`missing module 'fastapi'`** → PyCharm 里解释器没选 `.venv`；或者依赖还没装（跑一次 `dev\start.bat`）。

**pgserver 装不上 / 起不来**（pgserver 只有 CPython 3.9-3.12 的 64 位 wheel，所以 3.13 上
`pip install pgserver` 会报 `from versions: none`；个别精简版 Windows 还缺 VC 运行库）
→ 用你自己的 PostgreSQL：把 `backend/.env` 里的 `DATABASE_URL` 换成你的 DSN
（如 `postgresql://用户:密码@127.0.0.1:5432/mytree`，`+asyncpg` 代码会自己补），再跑 `main.py`
——库不存在时它会替你建。后端本身在 3.13 上跑没问题，只有内嵌库这一步挑版本。

**`connection was closed in the middle of operation`（常伴随 `WinError 64`）**
→ 2026-12-10 这台机器上就是这么卡的，**真原因是 `mytree` 这块库不存在**（`psql` 一眼看得见
`致命错误: 数据库 "mytree" 不存在`，asyncpg 却看不到：PG 发完这条 FATAL 就关连接，
Windows 的事件循环来不及读，消息就丢了）。现在 `main.py` 不靠读错误文本判断——
它先连维护库 `postgres` 问 `pg_database`，没有就替你 `CREATE DATABASE`，再连目标库确认一次，
所以**重跑 `main.py` 就会自己把库建出来**。
仍然连不上时它会自己把 `disable / prefer / require` 各试一次并给结论；要看更细的
（服务器对 `SSLRequest` 答 S 还是 N、psycopg 对照）跑 `D:\PYTHON\python.exe dev\dbcheck.py`。
案底留这儿：我最初说这是"asyncpg 不发 SSLRequest"，**实测是错的**（0.30/0.31 都会先发），
`DB_SSL` 因此默认留空、不干预驱动行为。

**改了 `backend/.env` 里的键但服务没反应** → 现在 `main.py` 会把 `.env` **整份**透传给后端进程
（以前只转六个键，`DB_SSL`、`RATE_IP_DAY`、`REQUIRE_APPROVAL` 这些写了等于没写）。
只有 `DATABASE_URL`（可能是内嵌库给的）、`DATA_DIR`（`--media-dir`）、`BEHIND_PROXY`（本地确实是反代）
由启动器说了算。改完要重启 `main.py`——`.env` 是启动时读的。

**`Address already in use`** → 见上面"端口还被占"，或直接换端口。

**`UnicodeDecodeError: 'gbk' codec can't decode byte …`（栈里是 configparser / alembic）**
→ 不是编码设置问题，是 `backend\alembic.ini` 里被写进了中文：Alembic 用**系统 locale**（中文 Windows
= GBK）读这个 ini。这份文件只准 ASCII，中文说明放 `backend/README.md`；测试里已经用 gbk 真读一遍钉住。

**上传 `.heic` 报 415** → iPhone 直传要多装一个解码器：`.venv\Scripts\pip install pillow-heif`，重启后端。

**手机打开页面但传不上** → 多半是防火墙只放了"专用网络"而当前是"公用网络"，或者路由器开了
AP 隔离。先用电脑验通，再处理网络。

**上传的内容在页面上看不见** → 2026-12-12 起两条都接上了（图片进第二幕星云海、文字进第三页那面墙），
看不见通常是这几种，按顺序排：① 后端没起来 / 页面与接口不同源，前端拿不到 `/api/submissions`
——这种情况下**一格都不会换、一张纸都不加**，是设计好的降级，`cli queue` 里能看到就说明库里有；
② 看的是**手机竖屏**：竖屏根本没有第三页（`wallOK = !SPLIT || LAND`），文字卡自然看不见；
③ 星云海是 20 分钟一批的哈希轮播，刚传的那张虽然立刻占格，但下一批可能被别人的顶掉；
④ 墙上的纸是"每条祝福在整面墙上只出现一次"，一列 40 多格里只占两三格，
视口一次只看得到 5 格，祝福少的时候屏幕上常常一张都没有——不是漏插；
⑤ 网址上带了 `?norota=1` / `?notext=1`，或 `content.js` 里把 `photoRotate` / `textWall` 填成了 `false`。
