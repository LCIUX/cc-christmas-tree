# backend —— 祝福墙后端（FastAPI + PostgreSQL，全异步）

上传一张图或写一段祝福，当场挂到公开的墙上；出问题的内容由你事后下架。
前端（`../frontend`）是纯静态的，这个服务只多管 `/api/*`。

---

## 1. 分层

依赖方向只往下，反向算违规，`tests/test_layers.py` 会当场拦住：

```
api/        HTTP 形状：路由 / 依赖注入 / 异常翻译      ← 只有这层碰 Request
services/   业务编排：校验、配额、落盘与回滚、审核状态机
crud/       唯一允许出现 SQLAlchemy 实体（*Row）的地方，对外一律返回 models 的视图
db/         异步引擎与会话封装 + Alembic 迁移执行器，不认识业务表
models/     SQLAlchemy 声明式映射（表结构＝代码）+ 行数据的类型化视图 + 状态枚举
alembic/    迁移脚本（versions/*.py）。结构变了就 `alembic revision`，别手工 ALTER 库
schemas/    对外契约（pydantic 请求/响应模型）＝ OpenAPI 文档
utils/      纯工具：图片流水线、磁盘、文本清洗
core/       配置 / 错误 / 安全 —— 谁都能依赖，它谁都不依赖
```

数据这一路的分工值得说白一点，因为它是 2026-12-10 从"手写 SQL + psycopg3"换过来的：
**表结构只有一份事实来源，就是 `models/`**。`alembic/versions/` 里的第一版是从原来那条
`.sql` 一字不改平移的（字段、约束名、部分唯一索引、触发器都在），此后新增结构一律
`alembic revision`。`test_layers.py` 会拿真库跑一次 `compare_metadata`（开着 `compare_type`
和 `compare_server_default`），模型和库对不上就直接红——这条比原来"正则扫 .sql 文件"硬得多，
因为它连"有人手工 ALTER 过线上库"都抓得到。
它也有比不出来的东西，别当免死金牌用：**索引的 WHERE 条件、触发器、函数、权限**都不在
autogenerate 的射程里。所以"同一张图只能占一次、下架后释放"这条真正活在部分索引条件里的规则，
另有一条直接读 `pg_get_indexdef` 的断言盯着（`test_图片去重的部分索引条件还在`）。
路由层和业务层拿到的一直是 `Submission` 这种 dataclass 视图，不是 ORM 行对象，
所以 `source_ip` 不会因为谁顺手 `jsonable_encoder(row)` 而漏出去。

## 2. 跑起来

```bash
cd <仓库根>
python3 -m venv .venv && . .venv/bin/activate
pip install -r backend/requirements.txt

cp backend/.env.example backend/.env      # 填 DATABASE_URL 和 ADMIN_TOKEN

python -m backend.cli check               # 配置自检，不连库
python -m backend.cli migrate             # 建表（跑 Alembic 到 head）
python -m backend.cli serve --port 8080   # 开发用；生产见第 5 节
```

`backend/.env` 由 cli 自己读（已有的环境变量优先，容器里 `Environment=` 才是权威），
所以不必再 `set -a; . backend/.env`。`main.py` 那条路是它把配置注入 uvicorn 子进程，也不依赖 shell。
`DATABASE_URL` 写最普通的 `postgresql://用户:密码@主机:5432/mytree` 就行，
代码会补成 `postgresql+asyncpg://…`。

文档：<http://127.0.0.1:8080/api/docs>。

测试需要一个真 PostgreSQL（不假库、不 mock SQL）：

```bash
pip install -r backend/requirements-dev.txt
python -m pytest backend/tests -q          # 91 条；没装 pgserver 就设 TEST_DATABASE_URL
```

## 3. 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/uploads` | **传一张图**。multipart：`image` 必填、`nickname` 选填 → 201 + `Location`，当场公开 |
| POST | `/api/texts` | **传一段文字**。JSON：`{"text": "...", "nickname": "..."}`，`text` 必填 → 201 + `Location` |
| GET | `/api/submissions?limit=&before=&kind=` | 墙上的祝福，最新在前，keyset 分页。`kind=image` 只要带图的、`kind=text` 只要带字的（默认 `all`） |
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
（命令行现在就能干）。**配额闸门在 2026-12-11 末按用户要求默认关掉了**
（`RATE_IP_DAY=0` / `RATE_GLOBAL_DAY=0` = 不限，`TEXT_MAX_LEN=0` = 不限长）：
他要的是"朋友想发几条发几条、想写多长写多长"，换来的风险是脚本或转发链接能反复灌墙，
只能靠他自己事后删。代码路径没动（`if s.rate_ip_day > 0` 本来就认 0 为关），
想开回来在 `.env` 填正数即可，`backend/tests` 仍然用显式小值测这两道闸真的会响。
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
同理 `source_ip` 出后台是纯地址串，不带 `/32`：asyncpg 把 `inet` 直接解成 `ipaddress` 对象，
`models/base.py::ip_to_text` 负责收成人看得懂的形式（手写 SQL 时代靠 `host(source_ip)`，
因为 `inet::text` 会带回掩码——坑换了形状，还在）。

**`approved_at` 只记第一次上架。** 下架再上架，墙上这条的日期不该跳到今天。
这句听着像废话，但 SQL 里 `case when ... then ... end` 少写一个 `else approved_at`
就等于每次下架把它擦成 NULL——是真机跑出来才发现的，测试里补了回归。
换到 SQLAlchemy 之后写成 `case((cond, coalesce(approved_at, now())), else_=SubmissionRow.approved_at)`，
那个 `else_` 和当初少写的那一句是同一件事。

**asyncpg 的三条脾气**（换驱动那天踩齐的，写在这儿省得下一个人再踩）：

1. **一条语句一次 prepare**。`op.execute("CREATE FUNCTION …; CREATE TRIGGER …;")` 会直接报
   `cannot insert multiple commands into a prepared statement`，所以迁移里每个 `op.execute()`
   只放一条命令（`0001_initial.py` 里那两段就是这么拆开的）。
2. **`:参数::类型` 的写法不认**，`::` 会被当成占位符的一部分。要转型一律
   `cast(:secs as double precision)`——`crud/counters.py` 里那两处是这个原因。
3. **`inet` 读出来是 `ipaddress.*` 对象**，不是字符串。别在 crud 之外的地方假设它是 str，
   所以转换只放在 `Submission.from_row` 一处。

**判约束冲突看 SQLSTATE，不看异常类名。** `23505` 是唯一键撞了（→ 409 duplicate_image）；
`23514` / `23502` / `23503` 是 check / NOT NULL / 外键——那是我们自己的 bug，
不该伪装成"数据库暂时不可用"的 503，所以 `api/handlers.py` 把这三位一起归 500
（编号抄错一位的后果是把 NOT NULL 报成"稍后再试"，注释里也钉着这句）。
异常类名会随驱动变（psycopg 时代叫 `UniqueViolation`），SQLSTATE 是 PG 说的事实。

**check 约束的名字不加表名前缀**（`models/base.py` 的命名约定里 `"ck": "%(constraint_name)s"`）。
看起来只是审美问题，实际上是：`test_layers` 拿 `pg_get_constraintdef` 按字面量查那三条约束，
Alembic 又共享同一张命名表，前缀一加上名字就变成 `ck_submissions_submissions_status_chk`，
测试会报"库里没有 submissions_status_chk"，而库其实好着。

**`alembic/env.py` 里那句 `fileConfig(..., disable_existing_loggers=False)` 不能删。**
Python 的 `fileConfig` 默认 `disable_existing_loggers=True`，而 `AUTO_MIGRATE=1` 时这段是在
**应用进程里**跑的：启动跑完一次迁移，`uvicorn.access` 和 `giftwall.api` 就被整片禁用。
现象特别误导——dev 代理自己打的 `[api ]` 那几行还在，接口却再也不记任何访问日志。

**`requirements.txt` 写区间，不写 `==x.y.*`。** 这条是用户在自己机器的全局 Python 里装依赖
时暴露的：那一版把 Pillow 12.0.0 卸了换成 11.3.0、fastapi 0.127 换成 0.115。
一个还在干别的事的解释器里，钉死小版本等于把别人的依赖往下拽（旁边 pdfplumber 就明确要
`Pillow>=12.2`），而降级的报错不会指名到我们头上。区间两端都在真库上把全套测试跑绿过，
版本号记在文件注释里；真要精确复现就上 `pip freeze` 的锁文件。

**连不上库时有 `dev/dbcheck.py`（`dev\dbcheck.bat`），别猜。** 它把四件事分开测：
服务器对 `SSLRequest` 的回答（`S`/`N`）、明文 `StartupMessage` 收不收、asyncpg 在
`<默认>/disable/prefer/require` 下各自的结果、以及 psycopg3 作为对照。四行一对，形状就出来了：
只接受加密的库、库根本不提供 TLS、端口上没人听、握手协议对不上，是四种不同的修法。

这条也记一个**错误的结论 + 最后真正的原因**，免得下次再照抄：用户机器上 `main.py` 报
`ConnectionDoesNotExistError: connection was closed in the middle of operation`
（Windows 叠一层 `WinError 64`）时，我先归因成"asyncpg 默认不发 SSLRequest，所以被
`hostssl` 的库关了"，还顺手把 `DB_SSL` 默认写成 `prefer`。**拿真库验过才发现是错的**：
用一个"收 SSLRequest 就回 S、收明文就关连接"的转发器测 asyncpg 0.30.0 和 0.31.0，
不给 `ssl` 参数时它**先发的是 SSLRequest**，只有显式 `ssl='disable'` 才走明文。
所以现在 `DB_SSL` **默认留空 = 不干预**，`test_config.py` 里第一条就钉着这个默认值——
"修一个其实不存在的 bug"最容易以"看起来更稳"的形式回来。

真正的原因是他后来一句 `psql` 暴露的：**目标库 `mytree` 不存在**。关键在于 PostgreSQL 报这种错是
"发一条 FATAL，然后立刻关连接"，而 Windows 的 proactor 事件循环在这一步常常来不及把那条消息读出来
（就变成 `WinError 64` + "closed in the middle of operation"）。Linux 上同一个场景 asyncpg 报的是
规规矩矩的 `InvalidCatalogNameError: database … does not exist`，所以**这个坑是平台特有的，
"客户端报上来的错"不能当事实来源**。修法是不再解读错误文本：`main.py` 先连**维护库 `postgres`**，
问 `select 1 from pg_database where datname = :d`，没有就 `CREATE DATABASE`，然后再连目标库确认一次。
顺手两个实测事实：`prefer` 的"退回明文"只覆盖**服务器答 `N`** 那一种（握手已开始再失败不会重试，
所以"只有 `disable` 连得上"是一种真形状）；`dbcheck` 的明文启动包探测只会读到 `R`，
因为 PG 是**先认证、后报库不存在**，不走完 scram 拿不到那句 FATAL。

**`alembic.ini` 只准写 ASCII。** Alembic 读它是 `configparser.read(..., encoding="locale")`，
而 zh-CN 的 Windows 上 locale 就是 GBK：文件里放 UTF-8 中文注释，报出来的是
`UnicodeDecodeError: 'gbk' codec can't decode byte 0xaf`，发生在**解析 ini 那一步**，
和数据库、和迁移内容都没关系，却把 `AUTO_MIGRATE` 整个打死在启动里（用户机器上真发生过）。
`.py` 与 `.mako` 不受影响（Python 源码永远按 UTF-8 读），所以只有 ini 这一份要克制，
中文说明写在这儿和 `dev/README.md`。`tests/test_cli.py` 会用 gbk 把这份 ini 真读一遍钉住它。

## 5. 上线（nginx 发静态 + 反代 /api）

见 `nginx.example.conf`。步骤：

1. 建库建角色（本地那套默认库名 `mytree`，线上随你），把 DSN 写进 `/etc/giftwall/giftwall.env`
   （`chmod 600`）。DSN 写 `postgresql://用户:密码@主机:5432/库名` 就行，`+asyncpg` 由代码补；
2. `pip install -r backend/requirements.txt`（想要 iPhone 直传 HEIC 再加 `pillow-heif`）；
3. `python -m backend.cli migrate`（`AUTO_MIGRATE=1` 时启动也会自动补到 Alembic 的 head；
   回滚靠**新建一条往前走的迁移**，不改历史，也不指着 `alembic downgrade`）；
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
   **接的是"上传的东西出现在墙上"**：
   **图片 2026-12-12 接上**——前端读 `GET /api/submissions?kind=image`（本次新加的过滤，
   只回带图的，省得轮播为了几张图翻一整串纯文字），把访客照片按 20 分钟一批的哈希
   顶进第二幕星云的格子，刚传完那张立刻占一格，本地图被顶掉后下一批自己回来；
   拿不到接口时一格都不换。细节与取证见 `../frontend/README.md`「星云海里的照片轮播」。
   **`reject`/`delete` 是真在用的**：下架之后 `/api/media` 返 404，而它也从
   `/api/submissions` 的返回里消失了，所以下一次拉取（≤5 分钟）那一格就换回本地照片。
   **文字同日接上，走的是第三页那面 DOM 墙**（`kind=text`）：祝福变成一张拍立得纸片插在照片之间，
   点开看全文。它是**普通 DOM 文本**，不是 GL 粒子，所以下面第 4 条那个字体子集**根本用不上**——
   正文用的是已经全量化的 `xmas-kai.woff2`。下架同样在下次拉取（≤5 分钟）消失。
   仍然没接的只有"墙上的**散字粒子**"：那部分只吃 `content.js` 里的 `corner`。
4. **文字祝福的字体子集**。`assets/fonts/xmas-title.woff2` 是裁过的子集，
   陌生人写的字大概率不在里面；真要把文字灌进散字粒子，得在服务端按条 `pyftsubset`。
   （**2026-12-11 末动了一大半**：上传弹窗那一侧的 `xmas-kai.woff2` 从 343 码位一路换成**整份
   7017 码位 / 2.43MB**（用户"把字体全量下载吧"），GB2312 简体 6763 字全覆盖，输入框里的字不再掉黑体；
   仍缺繁体与人名罕用字，那是这支字体本身没有的。墙上的**散字粒子**用的还是 `xmas-title` 那 294 码位，
   那条没变——所以陌生人写的祝福要真上墙当粒子，仍然要么服务端按条裁字、要么换全字集。）
5. **限流的第二层**。`RATE_IP_DAY` 依赖 `X-Forwarded-For`，在 nginx 不覆写该头时可以伪造，
   生产要在 nginx 配 `limit_req` 兜底。**注意这两道闸现在默认是关的**（用户 2026-12-11"不需要设置上限"），
   所以这一条从"加固"变成了"要不要把闸重新装回来"的备选：填 `RATE_IP_DAY=20` 或配 nginx 都行。
6. `/api/uploads` 与 `/api/texts` 都是匿名写，值得再加一个轻量的机器人门槛（蜜罐字段或短时效令牌）。
   上传即公开的模型下这条更重要了——机器人发的东西会**直接出现在墙上**，不像先审后发那样天然兜一层。
7. `robots.txt` / 是否收录：这版没管，`main.py` 里也没注 noindex（那行只在工作仓库的发布包里）。
