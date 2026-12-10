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

## 手机端点开上传弹窗会卡：玻璃改成"快照式"

先说结论：**卡的不是那棵树**。手机档 GL 的渲染缓冲被压到 `dpr ≤ 1.2`、长边 ≤ 960（`tree-gl.js:1750`），
390×844 的屏上只有约 443×960，比屏幕原生像素少五倍多，跑分好的手机画它毫不费力。
贵的是盖在它上面的**液态玻璃**：`backdrop-filter` 的语义是"把身后已经画好的画面当纹理再采样一遍"，
而身后那张 canvas 每帧都在动——Skia 缓存一条滤镜结果的键里带着源内容版本号，版本一变整条
3×`feDisplacementMap` 链就得从头重算，**一次缓存都命中不了**。手机 GPU 全是 tile-based，
"采样已渲染内容"意味着把 tile memory resolve 回主存再读回来，每层一次、每帧一次。
所以这吃的是**内存带宽**，不是 ALU——CPU 跑分高买不到带宽。桌面独显带宽是手机的十几倍又不是 TBDR，
同一段 CSS 在电脑上几乎免费，这就是"电脑不卡手机卡"。

沙箱受控实测（同一套三层嵌套链，6 秒烧掉的 CPU 核秒，两轮取小）：
背景静止 ×0.49 · 背景每帧变 ×1.43 · 每帧还重写位移图 **×3.91**；iOS 那套 `blur(12px)` 磨砂兜底
实测 ×1.45，**不比 SVG 链便宜**，别指望换个内核就没事。

**中间试过一个被否掉的方案**：弹窗打开时把整个场景冻结（连 `#corner` 流光一起停），
backdrop 一旦不动，滤镜结果就能复用。实测有效（GL 出帧 0、rAF 从 ~10fps 满回 60fps），
但用户 2026-12-10 明确说"弹窗期间背景不能停"，所以 `setUiCalm` / `calmHold` / CSS 那条
`@media (pointer:coarse)` 已全部删除，改成下面的快照方案——场景照常满帧跑。

现在这样（`glassButtons()` 一次重写，**所有内核同一条路径**）：

| # | 做法 | 关键点 |
| --- | --- | --- |
| 1 | 玻璃不再采样实时背景，改采样**自己的快照** | 每个外壳内部插两块 `<canvas class="gbg">`，`loop()` 在 GL 出帧之后调 `glassSnapTick(now)`，把 `#gl` + `#sky` 对应区域抓进背后那块，然后用 `XFADE`(0.15s) 的透明度过渡交换；那条 feImage + 3×`feDisplacementMap` 链从 `backdrop-filter` 搬到**元素级** `filter` 上。像素一样、观感一样，但重算次数从每帧 60 次降到 `SNAP_MS`(130ms) ≈ 7.7 次/秒 |
| 1b | 为什么是"两块 canvas 交换"而不是一块 | 低频抓会带来**台阶感**（用户 2026-12-10：整体不卡了，但"弹窗里面的画面不够丝滑"）。把"采样"和"显示"分开：仍然低频抓，但两次快照之间用一次淡入淡出接上——合成器混合的是两张**已经算完滤镜**的层，所以观感连续。代价实测 +27%~41%（相对单层静止），仍远低于每帧重算。想回到"直接跳变"：把 `XFADE` 设成 0 |
| 1c | 抓图区域用布局坐标，不用 `getBoundingClientRect` | 弹窗开合自带 `transform:translateY(-8px) scale(.94)`，rect 会把它算进去 → 动画期间抓到的区域是错的，映象先偏一下再回正（也是"跳"的一部分）。`layoutBox()` 走 `offsetLeft/offsetTop` 链，与两张 fixed canvas 同一套坐标，顺带把 `html.rotl` 的特判消掉了 |
| 2 | 全页 `backdrop-filter` 归零 | JS 对五个 `.glass[data-gf]` 一律写 `backdropFilter='none'`（含 CSS 里的磨砂兜底那条）→ **一个 backdrop root 都不剩**，没有回读、没有 tile resolve |
| 3 | 内层不再各做一块玻璃 | `.ubox` / `.usend` 走 `.glass.gflat` 实底（高光/亮边/内发光照旧）。旧版里"触屏才降级 + CSS 媒体查询补 iOS"那套分支全部删掉，因为 iOS 现在也跑 `glassButtons()` 了 |
| 4 | 位移图同尺寸不重建 + ResizeObserver 合帧 | `sync()` 按"宽×高×圆角"存键早退；RO 攒进一个 rAF。位移图是 `mapFor()` 现拼的、内含 `Math.random()`，每次写 `href` = 新建一条滤镜 + 重新解码一张 SVG（实测这项最贵，×3.91） |
| 5 | 选图预览降到长边 ≤1200 | `createImageBitmap` + canvas 重画一张显示源；**上传仍发原文件**，本来更小就不动（以免反被放大），任何一步失败退回 `objectURL` 原图 |

三条必须记住的实现约束：

- **抓图只能在同一帧里、GL 画完之后做**。WebGL 画布在合成之后会被清空（未开
  `preserveDrawingBuffer`），实测在 rAF 之外直接 `drawImage(#gl)` 拿到的是全 0。所以入口只有
  `loop()` 里那一行 `glassSnapTick(now)`，`window.glassSnap()` / `glassSnapNow()` 只是请求重抓。
- **源矩形要按比例换算，目标矩形必须是 (0,0,w,h)**。`#gl` 的位图只有 CSS 尺寸的 ~1.1 倍，
  用 px 直接减会裁错；而快照画布的原点就是元素左上角——写成元素的视口坐标会把画面甩到画布外
  （我就栽过一次，玻璃里只剩底色，只有边缘蹭进来一条）。
- **快照只拿得到 canvas，拿不到 DOM 层**：`#corner` 的花体字、桌面那面 DOM 照片墙不会出现在玻璃里。
  实测面板均亮度 36.8 vs 旧版 40.4（少了 #corner 的粉光），偏暗一点对文字可读性反而有利。
  真要它们进玻璃，得把它们也画进一张离屏 canvas，别指望 `drawImage` 能截 DOM。
- 坐标一律走 `layoutBox()`（`offsetLeft/offsetTop` 链）。**别改回 `getBoundingClientRect()`**：
  开合动画的 `scale(.94)` 会污染它，`html.rotl`（body 被 `rotate(90deg)`）下 rect 更是和 canvas
  位图不在同一空间。两条坑一次解决。

验收脚本 `outputs/verify_snap.py`（Chrome 手机 / Chrome 桌面 / Firefox UA 三档 × 改前改后）：
五种玻璃元素 computed `backdrop-filter` 全为 `none`、`.gbg` 三张尺寸正确、滤镜挂在 canvas 上、
快照里有画面（`#upanel` 那张 over40=8213、拖动相机后变 10560，证明 500ms 重抓真的在跟随场景）、
弹窗开着 GL 照常出帧（39 帧/2 秒）、面板仍是 200×159 无溢出、零 pageerror。
`sync()` 的削减也单独测过：同尺寸连敲 6 次重写 **0** 次，真改高度重写 **1** 次（旧版 6+1）。

绝对收益在这个沙箱里仍然量不出来（headless 用 swiftshader 软件光栅，场景自己就只剩 ~8fps；
`rAF` 帧间隔也不反映光栅线程），真机定案可做：Android `chrome://inspect` / iPhone Safari Web Inspector，
弹窗打开后 Console 里跑
`document.querySelectorAll('.glass[data-gf]').forEach(e=>e.style.backdropFilter='none')`
——立刻顺滑就是玻璃定罪。

一个仍未证实的推断，记在这里免得被当成事实：`feDisplacementMap` / `feImage` 在 Chrome 的
GPU 光栅里是否属于"不支持 → 该 tile 退回 CPU"，**没有权威清单可引**（Skia 头文件里没有这类标注）。
能站住的只有"每帧重算"这条，退不退 CPU 需要真机 trace 定案。

## 缓存号这条线别断

`index.html` 里 `<script src="content.js?v=…">` 与 `content.js` 里的 `assetVersion`
（`20261208-0eeb28` 这种"日期+内容哈希"，照片 URL 会拼 `?v=`）是两条独立的缓存钥匙。
**改了 `content.js` / `tree-gl.js` 就要升 `?v=`；换了照片就要重算 `assetVersion`。**
只升 HTML 的号不会让老访客重新下载 JS 和图片——这个坑以前炸过一次（"占位图还在"）。
