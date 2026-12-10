# 字体许可

`assets/fonts/` 随页分发三支**子集化**字体：

| 文件 | 字体 | 作者 / 来源 | 许可 | 体积 / 覆盖 |
| --- | --- | --- | --- | --- |
| `xmas-title.woff2` | Ma Shan Zheng（马善政毛笔楷书） | 马善政，via Google Fonts | SIL OFL 1.1 | 85KB · 294 码位（含 182 个汉字） |
| `xmas-flower.woff2` | Alex Brush | Robert E. Leuschke（TypeSETit），via Google Fonts | SIL OFL 1.1 | 33KB · 225 码位（拉丁） |
| `great-vibes.woff2` | Great Vibes | Sudeep Chatterjee（Fontsource 分发） | SIL OFL 1.1 | 42KB · 230 码位（拉丁，大首字专用） |

三者均为 OFL 1.1：允许随作品再分发，条件是不得单独售卖字体本身、修改后不得使用原字体名、
并**保留许可声明**。完整条款见 <https://openfontlicense.org/>。

一条要说清的事实：子集化（fontTools，未加 `--keep-names`）会把 woff2 内部的
name 记录一起裁掉，所以这三个文件里的 `family` / `license` 字段是空的——
**本文件就是那份被保留下来的许可声明**，不要因为它不在字体里就删掉。

子集化过程：只裁页面实际渲染到的字符（拉丁字母/数字/标点 + 文案里出现的汉字）。
由此有个必须记住的副作用——**改文案里的中文字必须重跑子集**，
否则新字不在这三支字体里，落到 `xmas-flower` 上会变成豆腐块 □，
落到系统字体上则是"就那一个字字体不对"。工作仓库里的 `tools/subset.py` 负责这件事
（本仓库不含 tools/，它在生成这些资产的那一侧）。

`index.html` 里三处用法：`XMasTitle` 正文标题与散字粒子、`XMasFlower` 左上角标、
`GreatVibes` 信件的大首字母。
