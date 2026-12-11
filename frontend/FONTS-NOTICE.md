# 字体许可

`assets/fonts/` 随页分发四支**子集化**字体：

| 文件 | 字体 | 作者 / 来源 | 许可 | 体积 / 覆盖 |
| --- | --- | --- | --- | --- |
| `xmas-title.woff2` | Ma Shan Zheng（马善政毛笔楷书） | 马善政，via Google Fonts | SIL OFL 1.1 | 85KB · 294 码位（含 182 个汉字） |
| `xmas-flower.woff2` | Alex Brush | Robert E. Leuschke（TypeSETit），via Google Fonts | SIL OFL 1.1 | 33KB · 225 码位（拉丁） |
| `great-vibes.woff2` | Great Vibes | Sudeep Chatterjee（Fontsource 分发） | SIL OFL 1.1 | 42KB · 230 码位（拉丁，大首字专用） |
| `xmas-kai.woff2` | 阿里妈妈东方大楷 Alimama DongFangDaKai | 阿里妈妈（阿里巴巴集团），经 `cn-fontsource-alimama-dong-fang-da-kai-regular` 分包 | **非 OFL**，官方声明永久免费商用，版权仍属阿里巴巴 | **2.43MB · 7017 码位 = 整份**（2026-12-11 末用户"把字体全量下载吧"，不再裁；裁子集的路线与数据见下，想退回随时能退回） |

前三支是 OFL 1.1：允许随作品再分发，条件是不得单独售卖字体本身、修改后不得使用原字体名、
并**保留许可声明**。完整条款见 <https://openfontlicense.org/>。

第四支走的是另一条路：阿里妈妈东方大楷**不是开源字体**，是厂商声明"永久免费商用"的免费作品
（v1.001 beta，7018 字）。我们只随页发一个子集（现 1812 码位），属于"作为作品的一部分分发"，
不做单独售卖；CSS 里的家族名也按"修改后不得使用原字体名"的规矩改成了自定义的 `XMasKai`，
不冒用阿里妈妈的名义。
**发得越大越要留意这件事**：2026-12-11 末因为"输入框也要用这支字体"，子集从 343 扩到 1812 码位
（87KB → 579KB）。它仍然只是原字体（5.1MB / 7018 字）的一个子集、仍然只随页分发，
但如果哪天要改成"整支字体随页发"，那已经接近单独再分发字体本身，得先去复核厂商的授权说明。

一条要说清的事实：子集化（fontTools，未加 `--keep-names`）会把 woff2 内部的
name 记录一起裁掉，所以这四个文件里的 `family` / `license` 字段是空的——
**本文件就是那份被保留下来的许可声明**，不要因为它不在字体里就删掉。

子集化过程：只裁页面实际渲染到的字符（拉丁字母/数字/标点 + 文案里出现的汉字）。
由此有个必须记住的副作用——**改文案里的中文字必须重跑子集**，
否则新字不在这四支字体里，落到 `xmas-flower` 上会变成豆腐块 □，
落到系统字体上则是"就那一个字字体不对"。工作仓库里的 `tools/subset.py` 负责前三支
（本仓库不含 tools/，它在生成这些资产的那一侧）。

`xmas-kai.woff2` 的裁法特殊一点，因为这个家族**不在 Google Fonts 上**（`css2` 直接回 400），
`@fontpkg/*` 系列也没有它，能拿到的只有按 unicode-range 切好的 67 个 woff2 切片。
切片是同一个字源裁出来的，所以可以先合再子集：

    # 1) 取字源：67 片全下 -> pyftmerge 合并成一份完整 TTF（实测每字点数/包围盒与切片一致）
    npm pack cn-fontsource-alimama-dong-fang-da-kai-regular   # 或直接抓 jsDelivr 上的 font.css + *.woff2
    pyftmerge --output-file=_raw/AlimamaDongFangDaKai.ttf L*.woff2       # 7213 glyph / cmap 7017
    # 2) 子集，flag 跟 tools/subset.py 保持一致（裁空 name 表、重算包围盒、去 hinting）
    python -m fontTools.subset _raw/AlimamaDongFangDaKai.ttf --unicodes=U+4E00,... \
           --name-IDs= --recalc-bounds --no-hinting -o kai.ttf
    python -m fontTools.ttLib kai.ttf --flavor woff2 -o assets/fonts/xmas-kai.woff2
    # （第二行只认 -o；写成 --output-file 会被 fontTools CLI 当未知参数报错）

合并出来的 `_raw/AlimamaDongFangDaKai.ttf`（5.1MB）只存在本地工作目录的 `tools/_raw/`，
那目录是 gitignore 的，不入库。

**码位是怎么定下来的（2026-12-11 重裁，215 → 343）**：菜单那一屏改成只剩两个图标之后，
文案整条搬进点进去那一屏，东方大楷也跟着搬到 标题 / 送出 / 框内提示 三处。
框内提示有一类内容不在前端源码里——它显示后端回来的 `message` / `detail`
（配额满了、这张图已经在墙上、图片太大……）。所以这次不是手工列字，而是用
`ast` 扫：**前端**取 `say()/bad()/prog()` 的字面量与 `<b>` 文案；
**后端**只取 `api/handlers|deps`、`api/routers/public|media`、`core/errors`、
`schemas/common`、`services/*`、`utils/images|text` 里**非文档字符串、≤40 字符**的
中文常量，并剔掉挂在 `summary=` / `description=` 上的（那些是 `/api/docs` 的说明文字，
永远进不了页面）。`cli.py`、`main.py`、`tests/`、`alembic/`、`models/`、`db/` 整个排除。
这么算下来 343 个码位、87KB（原来 215 码位 44KB）；重裁只动"有哪些字"，
不动度量——新旧两份的 upem 都是 1000、hhea 都是 840/-160、汉字 advance 都是整 1em，
所以行高和字距一个像素都没变（`outputs/verify_menu.py` 的 A 段就是量这个）。

**2026-12-11 末扩到 1812 码位 / 579KB**（用户："输入的文本的字体也要采用跟「写一段祝福」一样的字体"）。
343 那份只够"页面自己会写的字"，用户随手打的祝福大多不在里面，会一个字楷体一个字黑体，
所以早期 README 特意写着"正文故意不套"。要把正文也套上，就必须让子集覆盖日常输入：

    # 字表：forfudan/chinese-characters-frequency《六億知乎語料通規漢字字頻表》
    # （6 亿字知乎语料、按频数降序、只收《通用规范汉字表》内的字；社交语料，比书面语料贴这里的使用场景）
    NCHARS=1500 python3 outputs/subset_kai_common.py     # 知乎 Top1500 + 原 343 + 站内文案 + ASCII/标点

覆盖率与体积都量过（同一支 3500 字全裁是 1.33MB）：

| 取前 N 常用字 | 单字累计覆盖 | 20 字一句"整句不掉字"的概率 | 合并后码位 | woff2 |
| --- | --- | --- | --- | --- |
| 1200 | 93.83% | ≈ 28% | — | — |
| **1500（采用）** | **96.04%** | **≈ 44%** | **1812** | **579KB** |
| 2000 | 98.13% | ≈ 69% | 2208 | 718KB |
| 2500 | 99.12% | ≈ 84% | 2656 | 880KB |
| 3500（≈GB2312 一级） | 99.80% | ≈ 96% | 3870 | 1329KB |

表里第二列是"任意一个字有楷体位"的比例，第三列才是眼睛看到的——**一句 20 字要每个字都覆盖**，
所以 0.96²⁰≈44%。他挑的是 1500 这一档；嫌零星掉字就把 `NCHARS` 改成 2000/2500 重跑同一条命令，
**页面代码一个字不用动**（`#u-body` 已经指到 `XMasKai`），只需把 `@font-face` 的 `?v=` 升一位。
`font-display` 也从 `block` 改成了 `swap`：87KB 时不可见期看不见，579KB 在手机网上会被看见。
换字体**必须升 URL 上的 `?v=`**——老访客缓存里还是那份 343 码位的，症状是"他打的字仍是黑体"，
从代码上完全看不出问题。

**2026-12-11 末改成整份（7017 码位 / 2.43MB）**——用户一句"把字体全量下载吧"，于是不再裁子集，
直接把 `tools/_raw/AlimamaDongFangDaKai.ttf`（4.93MB）整份转 woff2 覆盖同名文件，`?v=` 升到 `20261211b`：

    python3 -c "from fontTools.ttLib import TTFont; f=TTFont('.../AlimamaDongFangDaKai.ttf'); f.flavor='woff2'; f.save('assets/fonts/xmas-kai.woff2')"

**没有再砍任何东西**：量过源件的表分布，`glyf` 占 **98.1%**（`GSUB` 才 1KB，`cmap/loca/hmtx` 各 28KB），
所以这份 2.43MB 几乎全是轮廓本身，不存在"去掉字形表能省一半"那种便宜。

整份换来的是（都是脚本量出来的，不是估的）：**GB2312 国标简体 6763 个汉字 100% 覆盖**
（1812 子集只有 25.02%，即"随便打一句简体祝福"要靠概率不掉字）。
仍然要说清两个边界：

1. **繁体与人名罕用字依旧缺**。汉字区 `U+4E00–9FFF` 共 20992 码位，这支只收 6763 个（32.2%）；
   实测缺 `龍 鳳 雲 飛 紅 艷 輝 軍 軒 偉 傑 穎 玥 囍 強 濤 貞 靜 麗 陽 鋒` 这一类。
   缺的字会掉回系统字体，一个词里半楷半黑——**这不是子集没裁够，是这支字体本来就没有**，
   要连繁体一起吃下得换家族（思源宋体那类，20MB+ 量级），不是再扩裁能解决的。
2. **2.43MB 只在点开上传弹窗时才下载**：`@font-face` 是"渲染到才取"，用它的四处
   （`.uhead b` / `.usend b` / `#u-note` / `#u-body`）都在 `display:none` 的 `#uform` 里。
   看树的人一个字节不多下；代价是第一次点开弹窗会先用系统字体顶上、楷体到了再换脸
   （`font-display:swap`，逐字进场只演 opacity/transform，不会跳位），之后走缓存。

**取证时别问浏览器"缺不缺字"**：`document.fonts.check('16px XMasKai', '龍')` 对**这支字体没有的字**
回的是 `true`——它问的是"渲染这段字要用到的字体加载好了吗"，缺的字改用回退字体，而系统字体永远算加载好。
所以判覆盖只读 woff2 的 cmap（`outputs/shoot_kai_full.py` 里两个都打了，对照着看这个坑），
`fonts.check` 只适合用来**等字体下载完**。

要退回子集：`NCHARS=1500 python3 outputs/subset_kai_common.py` 重生成 579KB 那份，
再把 `?v=` 升一位。页面代码不用动。

`index.html` 里四处用法：`XMasTitle` 正文标题与散字粒子、`XMasFlower` 左上角标、
`GreatVibes` 信件的大首字母、`XMasKai` 上传弹窗的**全部**文字
（2026-12-10 是菜单两行 `.urow .lab b`；2026-12-11 起是 `.uhead b` / `.usend b` / `#u-note`；
同日末再加 **`#u-body` = 用户自己打的正文**，于是子集从 343 扩到 1812，见上）。
