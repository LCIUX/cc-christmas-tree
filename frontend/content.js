/* ============================================================================
 * content.js — 你要改的文件（DESIGN.md §14）
 * v2.2：照片换成真实相册（74 张，按时间排），配置见下面 photos。
 * 换字、换歌、调手感，只动这个文件，不碰 index.html 的动画代码。
 *
 * ⚠️ 改完 corner 里任何中文字，必须重跑字体子集，否则新字会变成豆腐块 □：
 *      python3 tools/subset.py
 *
 * v1.9 的六屏版配置（时间线 / 信纸 / 祝福语 / 照片 / 签 / 彩蛋）整份留在
 * tools/legacy/content.v1.9.js，文案原文在 DESIGN.md 附录 A——要捞回哪条都不用重写。
 * ==========================================================================*/

window.XMAS = {

  /* ---- 页面上仅有的文字（§4 裁决 3）---- */
  corner: "Merry Christmas",              // 左上角标（常驻）

  /* ---- [v2.85] 上传接口 ----
     后端和静态页同源部署（nginx 发前端 + 反代 /api）时保持默认即可。
     本地分开跑（页面 :5500、接口 :8080）就填 "http://127.0.0.1:8080/api"，
     也可以用 ?api= 临时覆盖。大小/字数上限不在这里写死——前端读 GET /api 的 limits。 */
  apiBase: "/api",

  /* ---- [v2.86] 星云海照片轮播 ----
     访客上传的照片会顶掉第二幕星云里某一格的本地照片，20 分钟一批重新抢格子，
     被顶掉的下一批自己回来。规则与取证见 README「星云海里的照片轮播」。
     填 false 整体关掉（网址加 ?norota=1 是临时关，不用改这里）。
     关掉之后照片仍然照常进第三页那面墙，只是不进星云。 */
  photoRotate: true,

  /* ---- [v2.86] 第三页墙上的文字卡 ----
     访客写的祝福会以"拍立得纸片"的形式混进那面照片墙（每 3 张照片插 1 张，
     倾斜角/贴纸由文本 id 的 hash 决定，所以所有人看到的是同一个姿势）。
     点开看全文，长文在纸里能滚。规则与取证见 README「墙上的文字卡」。
     填 false 整体关掉（网址加 ?notext=1 是临时关，不用改这里）。
     关掉只是墙上不加纸，祝福照常进库、后台照常能看。 */
  textWall: true,

  /* ---- 音频（§9：手势同步栈解锁，v2.0 起由"首次任意交互"触发）----
     [v2.17] 换成《长安姑娘》（李常超），160kbps 转码版；换文件名而不是覆盖 bgm.mp3，
     老访客的浏览器才不会继续放上一首的缓存。 */
  /* [v2.69] 原 changan.mp3 开头有 3.15 秒纯静音、结尾还有 2.65 秒静音（ffmpeg silencedetect 实测），
     听感就是"进站后前三秒没声音"。用 ffmpeg 剪成 changan-v2.mp3：从 3.10s 起、到 252.30s 止，
     并加 0.25s 淡入防爆音；总长 254.8s → 249.2s。换文件名而不是覆盖，老访客的缓存才不会继续放旧版。 */
  /* [v2.84] 回滚 v2.82 的分段调度：分成两段后接缝/整体听感都变差（用户实测"效果特别差"），
     改回单文件整首播放。preload='auto' 保留（整首预缓冲，避免流式在慢网下"一阵一阵"）。
     parts 留着不填时，播放逻辑会退化成单段 + 整首循环。 */
  audio: { src: "assets/audio/changan-v2.mp3", volume: 0.5 },

  /* ---- 相机轨道（§4.3）。整块删掉也行，index.html 里有同样的默认值 ---- */
  orbit: {
    drag: true,                    // 单指 / 鼠标拖动转树
    zoom: true,                    // 双指捏合 + 桌面滚轮拉近推远
    autoSpin: 0.08,                // 松手自转 rad/s；系统开了"减弱动态效果"时代码强制 0
    distance: { min: 12, max: 36 } // 与拍摄源项目一致的夹取
  },

  /* ---- 开场模式（§4.1）----
     grow   = 打开时树自底向上螺旋生长、相机同时绕树转 growTurns 圈后落回定标机位（默认）
     direct = 打开就是终态；chain = 旧的散星→雪橇→树→拼字粒子链
     也可用 ?mode=direct / ?mode=chain 临时切换；系统开了"减弱动态效果"时一律 direct。 */
  intro: { mode: "grow", growMs: 4200, growTurns: 1 },

  /* ---- 点树炸开后凝出的话（v2.1）。写成数组就是多行；也可以一句字符串 ----
     [v2.21] 换回最初的两行短句（用户要"一开始的：To 听听，圣诞快乐呀"）。
     注意 sampleText 会 filter 掉空串，空行要用一个空格占位。 */
  morphText: ["To 听听", "圣诞快乐呀"],
  morph: {
    seconds: 1.7,        // 一开一合各约这么久（前半炸开、后半成字）
    worldWidth: 7.2,     // 兜底值：页面按"目标屏宽"反算覆盖掉（两行短字用不到这么宽）
    center: [0, 5.45, 0],// 字的中心：略高于树腰，星云里最容得下它的位置
    charPx: 150, step: 3, budget: 9000,   // budget 同样由页面按设备覆盖（信要 2.4 万点才实）
    font: '"XMasTitle", serif',
    slant: 10,           // [v2.24] 字形倾斜角（度，斜体感）；用户：斜的是字体本身，不是整块字面
    bigFirst: 1.4,       // [v2.25] 首行首字符放大倍数（花体首字母感）；用户：这个"T"要大一点
    leadFont: '"GreatVibes", serif'   // [v2.29] 大首字单独字体；用户从 12 款海选里选定 Great Vibes
  },

  /* ---- 星云里的照片（57 张，按时间排；第 1 张 = 第一张合照.jpg）----
     assetVersion 是这批图的"版本号"：index.html 会把它拼成 pNN.webp?v=…，
     没有它，换过照片之后浏览器会继续端出**上一批的缓存**（占位图就是这么赖着不走的）。
     这一整段由 tools/gen_assets.py --from 自动同步，手工改也行，但下次跑 --from 会被覆盖。
     编号↔原文件名的对账表：assets/photos/MANIFEST.json（原图在 听听圣诞节快乐，不进项目）
     重新导入：python3 tools/gen_assets.py --from "<相册文件夹>" --first 第一张合照.jpg
     只想让某几张上墙：把它们留在文件夹里、其余挪走再跑一次即可（--no-content 可以只压图不改配置）。 */
  photos: [
    { src: "assets/photos/p01.webp", date: "2023-12-31", focusX: 0.64 }, { src: "assets/photos/p02.webp", date: "2023-03-12" },
    { src: "assets/photos/p03.webp", date: "2023-03-30" }, { src: "assets/photos/p04.webp", date: "2023-04-04" },
    { src: "assets/photos/p05.webp", date: "2023-04-08" }, { src: "assets/photos/p06.webp", date: "2023-04-20" },
    { src: "assets/photos/p07.webp", date: "2023-05-05" }, { src: "assets/photos/p08.webp", date: "2023-05-09" },
    { src: "assets/photos/p09.webp", date: "2023-05-09" }, { src: "assets/photos/p10.webp", date: "2023-05-10" },
    { src: "assets/photos/p11.webp", date: "2023-05-11" }, { src: "assets/photos/p12.webp", date: "2023-06-05" },
    { src: "assets/photos/p13.webp", date: "2023-06-05" }, { src: "assets/photos/p14.webp", date: "2023-06-13" },
    { src: "assets/photos/p15.webp", date: "2023-06-16" }, { src: "assets/photos/p16.webp", date: "2023-06-16" },
    { src: "assets/photos/p17.webp", date: "2023-07-02" }, { src: "assets/photos/p18.webp", date: "2023-08-06" },
    { src: "assets/photos/p19.webp", date: "2023-08-15" }, { src: "assets/photos/p20.webp", date: "2023-10-03" },
    { src: "assets/photos/p21.webp", date: "2023-10-03" }, { src: "assets/photos/p22.webp", date: "2023-10-04" },
    { src: "assets/photos/p23.webp", date: "2023-10-04" }, { src: "assets/photos/p24.webp", date: "2023-10-07" },
    { src: "assets/photos/p25.webp", date: "2023-10-07" }, { src: "assets/photos/p26.webp", date: "2023-12-10" },
    { src: "assets/photos/p27.webp", date: "2024-01-07" }, { src: "assets/photos/p28.webp", date: "2024-01-20" },
    { src: "assets/photos/p29.webp", date: "2024-02-19" }, { src: "assets/photos/p30.webp", date: "2024-04-02" },
    { src: "assets/photos/p31.webp", date: "2024-04-02" }, { src: "assets/photos/p32.webp", date: "2026-01-20" },
    { src: "assets/photos/p33.webp", date: "2026-01-20" }, { src: "assets/photos/p34.webp", date: "2026-02-03" },
    { src: "assets/photos/p35.webp", date: "2026-02-07" }, { src: "assets/photos/p36.webp", date: "2026-02-07" },
    { src: "assets/photos/p37.webp", date: "2026-02-09" }, { src: "assets/photos/p38.webp", date: "2026-11-01" },
    { src: "assets/photos/p39.webp", date: "2026-11-01" }, { src: "assets/photos/p40.webp", date: "2026-11-02" },
    { src: "assets/photos/p41.webp", date: "2026-11-02" }, { src: "assets/photos/p42.webp", date: "2026-11-02" },
    { src: "assets/photos/p43.webp", date: "2026-11-12" }, { src: "assets/photos/p44.webp", date: "2026-12-08" },
    { src: "assets/photos/p45.webp", date: "2026-12-08" }, { src: "assets/photos/p46.webp", date: "2026-12-08" },
    { src: "assets/photos/p47.webp", date: "2026-12-08" }, { src: "assets/photos/p48.webp", date: "2026-12-08" },
    { src: "assets/photos/p49.webp", date: "2026-12-08" }, { src: "assets/photos/p50.webp", date: "2026-12-08" },
    { src: "assets/photos/p51.webp", date: "2026-12-08" }, { src: "assets/photos/p52.webp", date: "2026-12-08" },
    { src: "assets/photos/p53.webp", date: "2026-12-08" }, { src: "assets/photos/p54.webp", date: "2026-12-08" },
    { src: "assets/photos/p55.webp", date: "2026-12-08" }, { src: "assets/photos/p56.webp", date: "2026-12-08" },
    { src: "assets/photos/p57.webp", date: "2026-12-08" }
  ],

  /* [v2.19] 照片墙的列钉选：键 = photos 里的 src，值 = 列号（0 起，1 = 第二列）。
     只影响最后一页的照片墙排布；p01（镜中拍立得）最重要，钉在第二列、第一眼可见。 */
  wallPin: { "assets/photos/p01.webp": 1 },

  /* [v2.63] 第三页照片墙的**显式分列顺序**（用户口述，四列从左到右）。
     元素写 "01"…"57" 这种两位编号即可（对应 pNN.webp），也可写完整文件名。
     每列是从上往下滚动的顺序，列内会自动循环；四列加起来应当覆盖全部照片，
     没被列到的照片会兜底追加到第 1 列末尾。
     一旦配了这个，上面的 wallPin 就不再生效（它只作旧行为保留）。 */
  wallOrder: [
    ["16", "17", "19", "20", "21", "22", "26", "27", "28", "29", "30", "31", "36", "43"],
    ["03", "05", "07", "12", "14", "15", "18", "23", "24", "25", "34", "35", "37", "38", "39"],
    ["09", "02", "04", "10", "11", "13", "42", "01", "50", "32", "33", "41", "06", "08"],
    ["40", "44", "45", "46", "47", "48", "49", "51", "52", "53", "54", "55", "56", "57"]
  ],

  assetVersion: "20261208-0eeb28",   // 由 --from 自动生成，别手改

  /* ---- 拼字机器（2D 降级路径与 ?mode=chain 还在用）---- */
  titleWord: "听听",
  wordGrade: "A",

  /* ---- 其它开关（§12.4）---- */
  enable: { reducedMotion: "auto" }
};
