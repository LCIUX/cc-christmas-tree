# backend —— 祝福墙后端（FastAPI + PostgreSQL，全异步）

上传一张图或写一段祝福，当场挂到公开的墙上；出问题的内容由你事后下架。
前端（`../frontend`）是纯静态的，这个服务只多管 `/api/*`。

---

## 1. 分层

依赖方向只往下，反向算违规，`tests/test_layers.py` 会当场拦住：

```
api/        HTTP 形状：路由 / 依赖注入 / 异常翻译      ← 只有这层碰 Request
services/   业务编排：校验、配额、落盘与回滚、审核状态机
crud/       唯一允许写 SQL 的地方，返回 models
db/         连接池 + 迁移执行器，不认识业务表
models/     行数据的类型化视图 + 状态枚举（没有 ORM）
schemas/    对外契约（pydantic 请求/响应模型）＝ OpenAPI 文档
utils/      纯工具：图片流水线、磁盘、文本清洗
core/       配置 / 错误 / 安全 —— 谁都能依赖，它谁都不依赖
```

## 2. 跑起来

```bash
cd <仓库根>
python3 -m venv .venv && . .venv/bin/activate
pip install -r backend/requirements.txt

cp backend/.env.example backend/.env      # 填 DATABASE_URL 和 ADMIN_TOKEN
set -a; . backend/.env; set +a

python -m backend.cli check               # 配置自检，不连库
python -m backend.cli migrate             # 建表
python -m backend.cli serve --port 8080   # 开发用；生产见第 5 节
```

文档：<http://127.0.0.1:8080/api/docs>。

测试需要一个真 PostgreSQL（不假库、不 mock SQL）：

```bash
pip install -r backend/requirements-dev.txt
python -m pytest backend/tests -q          # 46 条；没装 pgserver 就设 TEST_DATABASE_URL
```

## 3. 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/uploads` | **传一张图**。multipart：`image` 必填、`nickname` 选填 → 201 + `Location`，当场公开 |
| POST | `/api/texts` | **传一段文字**。JSON：`{"text": "...", "nickname": "..."}`，`text` 必填 → 201 + `Location` |
| GET | `/api/submissions?limit=&before=` | 墙上的祝福，最新在前，keyset 分页 |
| GET | `/api/submissions/{id}` | 单条；已下架的对外一律 404 |
| GET | `/api/stats` | approved / pending / rejected / today_new / latest_id |
| GET | `/api/media/{sha1}.webp`<br>`/api/media/{sha1}-thumb.webp` | 公开中的图；`Cache-Control: public, max-age=31536000, immutable` |
| GET | `/api/preview/{sha1}.webp?token=` | **未公开**图片的签名预览，令牌由后台列表给出；`no-store` |
| GET | `/api/admin/submissions?status=approved` | 后台列表。默认看**墙上最新的**（要摘哪条），`?status=pending` 才看待审 |
| GET | `/api/admin/submissions/{id}` | 后台视图：含来源 IP、UA、状态、预览链接 |
| POST | `/api/admin/submissions/{id}/reject` | **下架**（body 可带 `{"reason": "..."}`，可不带）。记录与文件都留着 |
| POST | `/api/admin/submissions/{id}/approve` | 上架 / 重新上架。`approved_at` 只记第一次，反复上下不会跳日期 |
| DELETE | `/api/admin/submissions/{id}` | 硬删；引用计数归零的图片文件顺带清掉（`X-Removed-Media-Files`） |
| GET | `/api/admin/stats` | 各状态数量 + 孤儿图片数 |
| GET | `/api` | 接口清单 + 当前限额（前端别把上限写死，读这里） |
| GET | `/api/healthz` | db 连通 + 图片目录可写；不齐时 503 |

两个上传口分开是因为形态不同：图片必须走 `multipart`，纯文字走 `multipart` 是无谓的开销。
它们共用同一条业务流水线（`services/submissions.py`）、同一份额度、同一套校验，
**不存在"走文字口能绕过图片口限制"这种事**。

**可见性**：默认 `REQUIRE_APPROVAL=0` → 上传即公开（201），后台的动作是**下架**不是放行。
设成 1 就翻回先审后发：上传进 `pending`（202）、对外一律不可见、`approve` 才上墙。
状态码跟着"东西现在能不能被看见"走，前端不用为两种模式写两套分支。

错误一律 `{"error": {"code", "message", "detail"}}`：
`bad_request 400` / `unauthorized 401` / `forbidden 403` / `not_found 404` /
`duplicate_image 409` / `payload_too_large 413` / `unsupported_media_type 415` /
`unprocessable 422`（含参数校验失败）/ `rate_limited 429`（带 `Retry-After`）/ `service_unavailable 503`。

命令行也能干后台的活（后台页面写出来之前这就是主入口）：

```bash
python -m backend.cli queue -n 20             # 默认列墙上最新的
python -m backend.cli reject 123 --reason "广告"
python -m backend.cli approve 123             # 重新上架
python -m backend.cli delete 123              # 硬删
python -m backend.cli gc --apply          # 清没人再引用的图片文件
```

## 4. 几个刻意的设计

**上传即公开，审核动作是"下架"而不是"放行"。** 默认 `REQUIRE_APPROVAL=0`，
成功码 201 带 `Location`，当场就能在公开列表里读到；出问题再 `reject` 摘下来。
选这个模型是因为礼物站的上传者是朋友，不该让他们的祝福卡在那里等一个还没写出来的后台页面。
代价要说清楚：**墙上会出现没人看过的内容**，所以 `delete` 和 `reject` 必须真的随手能用
（命令行现在就能干），而且配额闸门不能松。
未公开的东西（被下架的、开了先审后发的）在 `/api/media` 上统一 404——不给 403，
否则能枚举出"哪些图已存在但没公开"。

**重编码不留身份信息。** 解码后统一重编码成 WebP，保存时刻意不传 `exif=` / `icc_profile=`，
所以手机原图自带的机型、软件、拍摄时间（GPS 也在同一批里）到不了公网站点；
方向先用 `exif_transpose` 烘进像素，前端就不用再猜横竖。
这一条不花任何额外代码——它是重编码的副产品，测试只钉住"别哪天有人把 exif 传回去"
（`test_重编码不留身份信息`）。

**内容寻址。** 文件名是主图重编码后字节的 sha1，`media_objects` 表带引用计数。
同一张图重复提交 409；只有真的没人再引用时才删文件，`gc` 默认只列不删。

**先落盘再写库。** 反过来会留下一条指向不存在文件的记录，
接口一请求就是 503「图片文件缺失」——比多两个孤儿文件难查得多。

**`Image.MAX_IMAGE_PIXELS` 是进程级全局**，所以只在启动时按 `IMAGE_MAX_PIXELS` 设一次。
每次请求都改它的话，在 `to_thread` 里就是并发串味：A 请求的小阈值能让 B 请求的正常图被判成炸弹。

**格式判断自己嗅魔数**，不靠 Pillow 的异常顺序：实测 Pillow 12 对不认识的字节会在
`Image.open()` 内部就用猜出来的尺寸抛 `DecompressionBombError`（28 字节乱码被算成 6 亿像素），
照异常顺序翻译会把"这不是图片"误报成"图片太大"。

**来源 IP 一定过 `ipaddress` 校验。** `source_ip` 是 `inet` 列，
TestClient 的对端叫 `testclient`、代理后面也可能冒出乱码，直接写进去就是
`InvalidTextRepresentation` → 整个提交接口 500。认不出的归到 `0.0.0.0` 这个桶里共享额度，
不是各给一份。

**`ADMIN_TOKEN` 没配时后台是 503，不是敞开。** 配置漏了要 loudly fail。

**错误响应只有一个形状，包括框架自己发的那种。**
Starlette 对"路径打错"默认回 `{"detail": "Not Found"}`，跟文档承诺的 `{"error": {...}}` 不是一套；
`api/handlers.py` 里专门加了翻译，404 / 405 / 422 全走同一信封。
"只有边角情况不一样"是最难查的那类不一致——单测全绿，真机上前端一解析就崩。

**没排队时 `queue` 是 null，不是 `pending: 0`。** 给 0 会让前端以为"在排队、队首就是我"。
同理 `source_ip` 出后台用 `host()` 而不是 `inet::text`——后者会带 `/32` 后缀，难看还要前端再剥。

**`approved_at` 只记第一次上架。** 下架再上架，墙上这条的日期不该跳到今天。
这句听着像废话，但 SQL 里 `case when ... then ... end` 少写一个 `else approved_at`
就等于每次下架把它擦成 NULL——是真机跑出来才发现的，测试里补了回归。

## 5. 上线（nginx 发静态 + 反代 /api）

见 `nginx.example.conf`。步骤：

1. 建库建角色，把 DSN 写进 `/etc/giftwall/giftwall.env`（`chmod 600`）；
2. `pip install -r backend/requirements.txt`（想要 iPhone 直传 HEIC 再加 `pillow-heif`）；
3. `python -m backend.cli migrate`（`AUTO_MIGRATE=1` 时启动也会自动补）；
4. systemd 起 `uvicorn backend.main:app --uds /run/giftwall/giftwall.sock --workers 1`
   （多 worker 用 `gunicorn -k uvicorn.workers.UvicornWorker`，worker 数 = CPU 核数，
   连接池 `POOL_MAX_SIZE × worker 数` 要小于 PG 的 `max_connections`）；
5. nginx：`root` 指向前端目录，`location /api { proxy_pass http://giftwall_backend; }`，
   并设 `client_max_body_size` **略大于** `MAX_UPLOAD_BYTES`——让超大文件被 nginx 挡成 413，
   而不是在应用里读完再拒；
6. 确认 `curl -s https://域名/api/healthz` 是 `{"ok":true,...}`，再验一次上传。

备份：图片目录和数据库都要备；只有库知道"哪些图是公开的"，只备图片目录不够。

## 6. 还没做（按优先级）

1. **审核页面**。接口已经够它直接开写（`preview_url` 是给 `<img>` 用的签名链接）。
   没页面之前用 `python -m backend.cli queue / approve / reject`。
2. **磁盘 GC 的定时任务**。`cli gc --apply` 已经能跑，只是还没挂 cron。
3. ~~**前端接入上传**~~ —— 已经接上（v2.85）：右上角多了一颗独立的玻璃上传键，
   点开出照片/文本两个选项，分别打 `/api/uploads` 和 `/api/texts`，
   限额从 `GET /api` 读，错误提示直接用服务端那句 `error.message`。
   **还没接的是"上传的东西出现在墙上"**：现在的照片海和散字仍然只吃 `content.js` 里的
   `photos`/`corner`，`/api/submissions` 一条都没读。要让访客的内容真的上墙，
   得决定它落在哪一幕（挂进照片海？还是第三页那面 DOM 墙？），并且解决 §10 那条字体子集问题。
4. **文字祝福的字体子集**。`assets/fonts/xmas-title.woff2` 是裁过的子集，
   陌生人写的字大概率不在里面；真要把文字灌进散字粒子，得在服务端按条 `pyftsubset`。
5. **限流的第二层**。`RATE_IP_DAY` 依赖 `X-Forwarded-For`，在 nginx 不覆写该头时可以伪造，
   生产要在 nginx 配 `limit_req` 兜底。
6. `/api/uploads` 与 `/api/texts` 都是匿名写，值得再加一个轻量的机器人门槛（蜜罐字段或短时效令牌）。
   上传即公开的模型下这条更重要了——机器人发的东西会**直接出现在墙上**，不像先审后发那样天然兜一层。
7. `robots.txt` / 是否收录：这版没管，`main.py` 里也没注 noindex（那行只在工作仓库的发布包里）。
