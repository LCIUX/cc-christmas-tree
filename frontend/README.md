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

## 手机端点开上传弹窗会卡，这一版做了四件事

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

| # | 改动 | 位置 | 作用 |
| --- | --- | --- | --- |
| 1 | 同尺寸不再重建位移图 + ResizeObserver 合帧 | `glassButtons()` 的 `sync()` | 位移图是 `mapFor()` 现拼的、带 `Math.random()` id，每次写 `href` = 重新解码一张 SVG 并 purge 掉旧滤镜的整批缓存 |
| 2 | 弹窗打开时**完全停帧**，并暂停 `#corner` 流光 | `setUiCalm()` / `loop()` / `iDown`·`iMove` | backdrop 只要有一帧不动，整条链就重算一次；冻住才是 ×0.49。拖背景时给 1.2 秒放行窗口（否则"拖了不动"像卡死），松手自动重新停帧。**所有设备一视同仁**，不按 pointer 分档 |
| 3 | 触屏档内层玻璃不再各挂一份 `backdrop-filter` | `DEEP = !COARSE` + `.glass.gflat` + `@media (pointer:coarse)` | 一个 `backdrop-filter` 就是一个 backdrop root，嵌套时子层用不上父层算好的快照（见 MDN backdrop root 定义），层数直接乘代价。**CSS 那条媒体查询是必须的**：iPhone 走不到 `glassButtons()`（JS 对 webkit 直接 return），只能靠 CSS 摘 |
| 4 | 选图预览降到长边 ≤1200 | `fileEl` 的 change | 手机原图解码位图约 40MB，而这张预览嵌在玻璃里每帧重采样；**上传仍然发原文件**，只换显示源，`createImageBitmap` 不支持就退回原图 |

2 对所有设备生效（用户要求"不论什么系统都不能卡"，弱笔记本一起受益）；3 只影响触屏，
桌面的三层材质一帧没少。要回滚：2 删 `open()` 里那行 `setUiCalm(true)`、
3 删掉 CSS 那条 `@media (pointer:coarse)` 并把 `DEEP` 写死 `true`、4 删掉那段 `createImageBitmap`。

沙箱能证明的两件事：**接线确实生效**（`outputs/verify_calm.py`，Chrome 手机 / Chrome 桌面 /
Firefox UA 三种环境各跑一遍）——弹窗开着时 GL 出帧 = **0**、主循环 rAF 反而从 ~10fps 回到 60fps
（说明之前卡的就是"画"这件事本身）；拖背景 1.2 秒内放行 8 帧、松手后自动重新停帧；
关弹窗立刻恢复、`#corner` 回到 `running`；Firefox UA（模拟 webkit 那条 early-return 路径）下
`.ubox/.usend` 的 computed `backdrop-filter` 也是 `none`。零 pageerror。
以及 **1 的削减**（同尺寸 6 次调用重写 0 次、真改高度重写 1 次，HEAD 是 6+1）。

但**绝对收益**这个沙箱量不出来：headless 用 swiftshader 软件光栅，场景自己就只剩 ~8fps；
而且 `rAF` 帧间隔只反映主线程，backdrop-filter 的账记在光栅线程上
（我第一版整页实验九组数全是 16.7ms 满帧，就是这么废的）。真机定案仍然值得做一次：
Android `chrome://inspect` / iPhone Safari Web Inspector，弹窗打开后 Console 里跑
`document.querySelectorAll('.glass[data-gf]').forEach(e=>e.style.backdropFilter='none')`
——立刻顺滑就是玻璃定罪；再单跑
`document.querySelectorAll('.ubox,.usend').forEach(e=>e.style.backdropFilter='none')`
看"嵌套层数"占多少；跑 `corner.style.animationPlayState='paused'` 验证第二个必变源。

一个仍未证实的推断，记在这里免得被当成事实：`feDisplacementMap` / `feImage` 在 Chrome 的
GPU 光栅里是否属于"不支持 → 该 tile 退回 CPU"，**没有权威清单可引**（Skia 头文件里没有这类标注）。
能站住的只有"每帧重算"这条，退不退 CPU 需要真机 trace 定案。

## 缓存号这条线别断

`index.html` 里 `<script src="content.js?v=…">` 与 `content.js` 里的 `assetVersion`
（`20261208-0eeb28` 这种"日期+内容哈希"，照片 URL 会拼 `?v=`）是两条独立的缓存钥匙。
**改了 `content.js` / `tree-gl.js` 就要升 `?v=`；换了照片就要重算 `assetVersion`。**
只升 HTML 的号不会让老访客重新下载 JS 和图片——这个坑以前炸过一次（"占位图还在"）。
