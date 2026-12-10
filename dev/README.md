# 本地把前后端一起跑起来

## 一条命令

双击 **`dev\start.bat`**（或命令行跑 `powershell -NoProfile -ExecutionPolicy Bypass -File dev\start.ps1`）。
第一次会建 `.venv` 并装依赖（约 1～2 分钟，含一个内嵌的 PostgreSQL 16），之后每次都很快。
跑起来后浏览器会自动打开：

**<http://127.0.0.1:8765/>** ← 就是这个网址，前后端都在它后面

窗口里会打印局域网地址（形如 `http://192.168.x.x:8765/`），**手机连同一个 Wi-Fi 就能打开它试上传**。
第一次 Windows 防火墙会弹询问，勾上"专用网络"允许；不勾就只在本机测。

## 它到底起了什么

| 端口 | 谁 | 作用 |
| --- | --- | --- |
| `8765` | `dev\up.py` 里的 dev 服务器 | 发 `frontend/` 静态文件，并把 `/api/*` 转发给 8080（等于顶替生产环境的 nginx） |
| `8080` | uvicorn + FastAPI | 后端接口；Swagger 在 <http://127.0.0.1:8080/api/docs> |
| 内嵌 | pgserver 起的 PostgreSQL 16 | 数据存在 `.devdb/`，只在 127.0.0.1 上监听 |

页面用的是它上线后的默认配置 `apiBase = "/api"`（同源），所以本地没有任何 CORS 特例——
**本地看到的行为就是将来 nginx 之后的行为**。想让页面直连别的后端，才需要在网址后加
`?api=http://主机:端口/api`。

## 数据落在哪

- `.devdb/` —— 内嵌 PostgreSQL 的整个数据目录（gitignored）。停掉服务它还在，下次起来内容照旧。
- `backend/data/media/` —— 上传后重编码出的 WebP 主图与缩略图（gitignored）。
- `backend/.env` —— 第一次运行自动生成，写进 `DATABASE_URL` / `ADMIN_TOKEN` / `DATA_DIR` 等。
  已存在就**不会覆盖**（那是你可能自己改过的）。想彻底从空库开始：

  ```
  .venv\Scripts\python.exe dev\up.py --reset
  ```

  其他可选参数：`--site-port 8899`、`--api-port 8123`、`--local-only`（只听 127.0.0.1）、`--no-browser`、
  `--keep-db`（退出时不关内嵌 PG，方便别的终端继续连）。

## 改代码之后

- 改 `frontend/index.html`、`content.js`、素材 → 浏览器刷新即可（dev 服务器一律回 `Cache-Control: no-store`，
  不会像在真机上那样吃缓存）。
- 改后端 → Ctrl+C 停掉再双击 `start.bat`。只想让 API 热重载，可以单独跑：
  `.venv\Scripts\python.exe -m backend.cli serve --port 8080 --reload`（这时静态站仍用 up.py 或另开一个）。

## 审核（后台页面还没写，先用命令行）

`backend\core\config.py` 只读**环境变量**，它不会自己去解析 `.env`，所以先加载一次：

```powershell
. .\dev\env.ps1                                   # 注意点号和空格
.venv\Scripts\python.exe -m backend.cli queue      # 墙上最新的（要摘哪条）
.venv\Scripts\python.exe -m backend.cli queue --status pending
.venv\Scripts\python.exe -m backend.cli reject 12 --reason "广告"
.venv\Scripts\python.exe -m backend.cli approve 12
.venv\Scripts\python.exe -m backend.cli stats
```

想先审后发（上传不再当场公开，201 变 202、对外一律 404），把 `backend/.env` 里的
`REQUIRE_APPROVAL` 改成 `1` 再重启——状态机一直在库里，不用改代码。

## 常见问题

**`python` 没找到** → `winget install -id Python.Python.3.12`，重装时勾 Add python.exe to PATH，然后再双击。

**pgserver 装不上 / 起不来**（个别精简版 Windows 缺 VC 运行库） → 用你自己的 PostgreSQL：
把 `backend/.env` 里的 `DATABASE_URL` 换成你的 DSN（如 `postgresql://用户:密码@127.0.0.1:5432/giftwall`），
再双击 `start.bat`；脚本看到已有 `DATABASE_URL` 就不再内嵌起库。

**端口被占**（`Address already in use` / `Only one usage of each socket address`） →
换端口：`.venv\Scripts\python.exe dev\up.py --site-port 8899 --api-port 8123`。

**上传 .heic 报 415** → iPhone 直传需要额外装解码器：`.venv\Scripts\pip install pillow-heif`，
重启后端即可（生产环境同理，见 `backend/requirements.txt` 里那行注释）。

**手机打开页面但传不上** → 十有八九是防火墙只放了"专用网络"而你当前是"公用网络"，
或者路由器开了 AP 隔离。先用电脑自己验通，再处理网络。

**上传的内容看不见** → 这是**已知未接**的一条：照片海目前只吃 `content.js` 里的清单，
`/api/submissions` 还没接进渲染。上传确实成功了（去 `/api/submissions` 或 `cli queue` 能看到），
但页面上还不会显示。

## 关掉

在那个窗口按 **Ctrl+C**，PG、uvicorn、静态站会一起停。数据都留着。
