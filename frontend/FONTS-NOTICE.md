# 字体许可

`assets/fonts/` 随页分发四支**子集化**字体：

| 文件 | 字体 | 作者 / 来源 | 许可 | 体积 / 覆盖 |
| --- | --- | --- | --- | --- |
| `xmas-title.woff2` | Ma Shan Zheng（马善政毛笔楷书） | 马善政，via Google Fonts | SIL OFL 1.1 | 85KB · 294 码位（含 182 个汉字） |
| `xmas-flower.woff2` | Alex Brush | Robert E. Leuschke（TypeSETit），via Google Fonts | SIL OFL 1.1 | 33KB · 225 码位（拉丁） |
| `great-vibes.woff2` | Great Vibes | Sudeep Chatterjee（Fontsource 分发） | SIL OFL 1.1 | 42KB · 230 码位（拉丁，大首字专用） |
| `xmas-kai.woff2` | 阿里妈妈东方大楷 Alimama DongFangDaKai | 阿里妈妈（阿里巴巴集团），经 `cn-fontsource-alimama-dong-fang-da-kai-regular` 分包 | **非 OFL**，官方声明永久免费商用，版权仍属阿里巴巴 | 87KB · 343 码位（上传弹窗能显示的**每一句话** + ASCII + 中文标点，见下） |

前三支是 OFL 1.1：允许随作品再分发，条件是不得单独售卖字体本身、修改后不得使用原字体名、
并**保留许可声明**。完整条款见 <https://openfontlicense.org/>。

第四支走的是另一条路：阿里妈妈东方大楷**不是开源字体**，是厂商声明"永久免费商用"的免费作品
（v1.001 beta，7018 字）。我们只随页发一个 343 码位的子集，属于"作为作品的一部分分发"，
不做单独售卖；CSS 里的家族名也按"修改后不得使用原字体名"的规矩改成了自定义的 `XMasKai`，
不冒用阿里妈妈的名义。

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

`index.html` 里四处用法：`XMasTitle` 正文标题与散字粒子、`XMasFlower` 左上角标、
`GreatVibes` 信件的大首字母、`XMasKai` 上传弹窗的文案
（2026-12-10 是菜单两行 `.urow .lab b`；2026-12-11 起是 `.uhead b` / `.usend b` / `#u-note`）。
