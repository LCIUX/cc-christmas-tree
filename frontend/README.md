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

- 字体三支，全部 SIL OFL 1.1 且做了子集化，明细与体积见 `FONTS-NOTICE.md`。
- 图标三枚（`assets/icons/`）：矢量原样内联进 `index.html`，只删掉了厂商留在 SVG 里的
  `<metadata>` 水印、把 `fill` 改成 `currentColor`，路径未动。

## 目录

    index.html                 单文件引擎（内联样式 + 粒子/轨道/玻璃 UI）
    content.js                 文案、照片清单、后端地址 apiBase
    assets/tree-gl.js          WebGL2 树运行时（由 tools/port_tree.py 生成的产物，别手改）
    assets/photos/pNN.webp     57 张照片（按需流送，显存常驻上限 24 张）
    assets/fonts/*.woff2       三支子集字体
    assets/audio/changan-v2.mp3  BGM（见上面的授权说明）
    assets/icons/*.svg         上传/照片/文本三枚图标的原件（页面里是内联副本）
    robots.txt                 Disallow: / —— 这页不欢迎爬虫

## 缓存号这条线别断

`index.html` 里 `<script src="content.js?v=…">` 与 `content.js` 里的 `assetVersion`
（`20261208-0eeb28` 这种"日期+内容哈希"，照片 URL 会拼 `?v=`）是两条独立的缓存钥匙。
**改了 `content.js` / `tree-gl.js` 就要升 `?v=`；换了照片就要重算 `assetVersion`。**
只升 HTML 的号不会让老访客重新下载 JS 和图片——这个坑以前炸过一次（"占位图还在"）。
