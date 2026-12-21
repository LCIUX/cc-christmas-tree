window.XMAS = {

  /* ---- 页面上仅有的文字（§4 裁决 3）---- */
  corner: "Merry Christmas",              // 左上角标（常驻）

  /* ---- [v2.85] 上传接口 ----
     后端和静态页同源部署（nginx 发前端 + 反代 /api）时保持默认即可。
     本地分开跑（页面 :5500、接口 :8000）就填 "http://127.0.0.1:8000/api"，
     也可以用 ?api= 临时覆盖。大小/字数上限不在这里写死——前端读 GET /api 的 limits。 */
  apiBase: "/api",

  // 星云和照片墙只展示访客公开提交的内容。
  photos: [],
  photoRotate: true,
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
     注意 sampleText 会 filter 掉空串，空行要用一个空格占位。 */
  morphText: ["To You", "圣诞快乐"],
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

  /* ---- 拼字机器（2D 降级路径与 ?mode=chain 还在用）---- */
  titleWord: "圣诞快乐",
  wordGrade: "A",

  /* ---- 其它开关（§12.4）---- */
  enable: { reducedMotion: "auto" }
};
