# frontend —— 圣诞礼物页（纯静态）

一个私人圣诞礼物页：会散的 WebGL 星河圣诞树，星云里飘着 57 张真实聊天截图，
点开任意一张就在手机上看成"文字在左、照片在右"的分栏；右上角可以上传照片或祝福。
零依赖、零打包，`index.html` 一个文件跑完动画与交互。

## 怎么打开 / 怎么部署

本地：在这个目录起任意静态服务器（`python -m http.server`）即可。
上线：nginx 把 `root` 指向这个目录，再把 `/api` 反代到后端——见 `../backend/README.md` 第 5 节。
没有构建步骤，没有 npm 依赖，没有 `dist/`。

## 来源与授权（请读完这一段）

- **树的渲染移植自 <https://github.com/zwxll/galaxy-christmas-tree>。** 该仓库没有 LICENSE 文件，
  按 GitHub 的默认规则即"保留所有权利"。这里的 `assets/tree-gl.js` 是它的 WebGL2 衍生移植，
  公开托管仅用于**非商业的私人礼物页**，不视为获得再分发授权。
  若原作者认为不妥，开个 issue 或直接说明，我会在收到后立刻删除该文件并下线本站。
- **`assets/audio/changan-v2.mp3` 是第三方录音。** 它是《长安姑娘》（李常超）的 ffmpeg 转码版
  （剪掉开头 3.1s 与结尾静音、加 0.25s 淡入，160kbps，总长 249.2s），
  **不是**自合成占位音——早期 README 那么写过，是错的，现已更正。
  同样只作非商业私人礼物使用，权利人要求即删。
- **页面里的照片是我与亲友的真实聊天/游戏截图，属私人内容。**
  它们能被看到这个网址的人看到，但不代表任何人有转载、爬取、二次发布的权利。
  照片编号与原文件的对账表（含原始文件名）不在仓库里，只在本地工作目录。
- 其余代码（`index.html`、`content.js`）为本站原创，同样仅个人非商业使用。

## 第三方素材

- 字体四支，都做了子集化：前三支 SIL OFL 1.1，第四支（`xmas-kai`，上传弹窗两行菜单用的
  阿里妈妈东方大楷）**不是 OFL**，是厂商声明永久免费商用、版权仍属阿里巴巴，只随页发 215 码位子集。
  明细、体积与重新裁字的命令见 `FONTS-NOTICE.md`。
- 图标三枚（`assets/icons/`）：矢量原样内联进 `index.html`，只删掉了厂商留在 SVG 里的
  `<metadata>` 水印、把 `fill` 改成 `currentColor`，路径未动。

## 目录

    index.html                 单文件引擎（内联样式 + 粒子/轨道/玻璃 UI）
    content.js                 文案、照片清单、后端地址 apiBase
    assets/tree-gl.js          WebGL2 树运行时（由 tools/port_tree.py 生成的产物，别手改）
    assets/photos/pNN.webp     57 张照片（按需流送，显存常驻上限 24 张）
    assets/fonts/*.woff2       四支子集字体
    assets/audio/changan-v2.mp3  BGM（见上面的授权说明）
    assets/icons/*.svg         上传/照片/文本三枚图标的原件（页面里是内联副本）
    robots.txt                 Disallow: / —— 这页不欢迎爬虫

## 只有一条渲染路径：WebGL2

**2026-12-10 起删掉了 2D 兜底。** 以前 `index.html` 里自带一套"拿不到 WebGL2 就页面自绘"的零件：
2D 螺旋树 + 伪轨道（相位/压扁/缩放）、2D 照片投影、粒子池拼字、chain 开场（散星→雪橇→树→拼字）、
点树火花，约六百多行。现在树、金色底座盘、绸带、星云照片、散字**只在 `assets/tree-gl.js` 里画**。

于是失败的处理从"降级"改成**重试**：`tryGL()` 失败后按 300 / 900 / 2200 / 5000 / 11000 ms 退避重来，
`webglcontextlost`（切后台被系统收回上下文是最常见的一种）也算一次新事故、重新给满预算；
回到前台还会再试一轮。耗尽之后屏幕中间留一句话，而不是给你一棵假树。

- 唯一的例外是 `#sky` 那张 2D 画布：它还在，只干一件事——把**放大那张照片**按 2×DPR 原图贴上去
  （GL 的离屏缓冲只有画布的 20%~35%，直接放大会糊）。
- 画质档 `high / medium` 只按设备定一次（触屏 = medium）。**帧率自适应阶梯已删除**，
  掉帧时不再偷偷降分辨率、更不会因此关掉 GL。
- 调试参数：`?mode=direct` 跳过生长、`?morph=0~1` 把相位钉死（截图取证）、`?split=1|0` 强制分栏、
  `?gldebug=1` 打日志、`?noptr=1` 只用输入兜底。已作废：`?gl2d=` `?glhold=` `?stage=` `?grade=` `?only=`。
- 判断当前是哪条路径，控制台看 `__dbg`：`gl` / `tries` / `gaveUp` / `quality`。
  注意 `__dbg` 里 **2D 粒子池那几个字段（`alive`/`bad`/`avgDist`/`targets`）已随池一起删除**，
  老 CHECKLIST 里"抄 `__dbg` 看 `bad` 是否为 0"那条取证口径作废。
- 要找回旧实现：`git show 7069cf9:frontend/index.html`。

## 缓存号这条线别断

`index.html` 里 `<script src="content.js?v=…">` 与 `content.js` 里的 `assetVersion`
（`20261208-0eeb28` 这种"日期+内容哈希"，照片 URL 会拼 `?v=`）是两条独立的缓存钥匙。
**改了 `content.js` / `tree-gl.js` 就要升 `?v=`；换了照片就要重算 `assetVersion`。**
只升 HTML 的号不会让老访客重新下载 JS 和图片——这个坑以前炸过一次（"占位图还在"）。
