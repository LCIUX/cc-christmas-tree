# cc-christmas-tree

一个圣诞礼物站：会散的 WebGL 星河圣诞树 + 公开祝福墙。仓库分两半——

```
frontend/   纯静态的单页（零依赖、零打包）。任何静态服务器直接发这个目录就行。
backend/    祝福墙 API（FastAPI + SQLAlchemy 2 / asyncpg + PostgreSQL，全异步，Alembic 管表结构）。跑在自己的服务器上。
deploy/     从本机推送到 GitHub 的脚本（不含任何凭据）。
```

历史从这里重新开始（一条 initial commit）。同一份内容的旧版本与逐版记录在
`https://github.com/LCIUX/hello-tingting`，那个仓库仍是线上站点，不要指望两边能快进合并。

## 前端

`frontend/index.html` 是单文件引擎，`frontend/content.js` 是文案与照片清单，
素材在 `frontend/assets/`。授权与素材来源请先读
[`frontend/README.md`](frontend/README.md) 与 `frontend/FONTS-NOTICE.md`——
那里面有"上游仓库没有 LICENSE"、"照片是私人内容"、"BGM 是第三方录音"这三条必须读到的说明。

本地看效果：在 `frontend/` 起一个静态服务器就行（`python -m http.server`），
不需要后端；后端不在时页面照常工作，只是上传会提示"后端还没上线"。

## 上传入口长在哪

右上角现在是**两颗**液态玻璃：左边三键胶囊（横屏｜重播｜音符），右边单独一颗纸飞机键。
点纸飞机弹出一块同样材质的玻璃面板，两个选项：

```
照片 → 选图 → （可填署名）→ 送出   POST /api/uploads   multipart
文本 → 写祝福 → 送出              POST /api/texts     JSON
```

面板里只放必要字段，限额不写死在页面上——启动时读 `GET /api` 的 `limits`
（字数、署名长度、图片大小都跟着服务端改）。图标内联在 `index.html` 里，
原件留在 `frontend/assets/icons/`（`feiji` / `zhaopian` / `wenben`，厂商水印已删）。

后端地址默认同源 `/api`，两种改法：`frontend/content.js` 里写 `apiBase`，
或临时用 `?api=http://127.0.0.1:8080/api` 覆盖（本地前后端分开跑就用这个）。

## 后端

上传一张图或写一段祝福，当场挂到墙上；出问题的内容由你事后下架（`reject`）。
跑法、接口表、设计取舍、上线步骤都在 [`backend/README.md`](backend/README.md)。

```bash
pip install -r backend/requirements.txt
cp backend/.env.example backend/.env      # 填 DATABASE_URL / ADMIN_TOKEN
python -m backend.cli migrate
python -m backend.cli serve --port 8080   # http://127.0.0.1:8080/api/docs
python -m pytest backend/tests -q         # 需要真 PostgreSQL，见 backend/requirements-dev.txt
```

`.env`、`backend/data/`（上传的图片落在这里）都在 `.gitignore` 里，别提交。

## ⚠️ 如果以后要发 GitHub Pages

本仓库**不带**部署工作流（决定：只当代码仓库，站点将来上自己的域名）。
将来要加回来时有一条红线：产物目录必须写 `path: frontend`，**不能写 `path: .`**。
写 `.` 等于把仓库根当静态站点发布——那时候 `backend/` 的源码、接口写法、
甚至误提交的 `.env` 都会变成公网上可直接下载的文件。这是这个仓库唯一一条会
自己造成泄漏的配置，所以留在这里而不是留在一个已删除的文件里。

## 本地跑起来（前后端一起）

入口是仓库根的 **`main.py`**：跑它就起内嵌 PostgreSQL 16（库名 `mytree`，不用装数据库、不用 docker）+ FastAPI
接口 + 静态站，停它就停全套。在 PyCharm 里右键 Run 即可；还没建 `.venv` 就先双击
`dev\start.bat`（建环境、装依赖，然后跑 `main.py --open`）。

页面地址 **<http://127.0.0.1:8765/>** —— 这个端口同时发静态页并把 `/api` 转给 8080 的后端，
等价于上线后 nginx 的角色，所以本地没有只在开发环境才生效的 CORS 特例。
端口表、`--reset` 等参数、手机怎么连、命令行审核、常见报错，都在 [`dev/README.md`](dev/README.md)。

## 推送到 GitHub

远端已经指好：`origin` = `https://github.com/LCIUX/cc-christmas-tree`，
`hello-tingting` = 旧仓库（站点仍在上面跑）。第一次推在你电脑上点一下就行：

```
双击 deploy\push.bat
# 或
powershell -NoProfile -ExecutionPolicy Bypass -File deploy\push.ps1
```

脚本不含任何凭据，第一次会让 Git Credential Manager 弹浏览器登录 GitHub。
以后每次改完提交，同样跑它（内容是把 `main` 推上去并设 upstream）。

## 上线到自己的服务器

nginx 发 `frontend/` 这一份静态文件，`/api` 反代到 uvicorn（或 UDS），
细节与 `client_max_body_size` 那条坑见 [`backend/README.md`](backend/README.md) 第 5 节。
