"use strict";
/* [v2.1] 照片在运行时里是贴图 billboard（世界系固定 → 拖树有真视差，画面永远正面朝相机）。
   2026-12-10：与它并列的那套"2D 伪相机 + 屏幕矩形"的画法随兜底删除，只剩这一条。 */
let PHOTOS = [];
/* [v2.2.2] 照片必须带版本号：pNN.webp 换内容后 **URL 不变**，浏览器就会继续端出上一批的缓存，
   占位图正是这样赖在星云里不走的。版本号由 tools/gen_assets.py --from 写进 content.js。 */
const PHOTO_V = X.assetVersion || '1';
const purl = (src) => src + (src.indexOf('?') >= 0 ? '&' : '?') + 'v=' + PHOTO_V;
function preparePhotos(){
  if (PHOTOS.length) return;
  const raw = (X.photos || []).slice(0, 96);       // 上限与运行时的 photoMax 一致；GL 在不在都一样
                                                    // （曾经写成 GL ? 96 : 24，结果 2D 降级路径只剩 24 张）
  const list = raw.map(p => (typeof p === 'string' ? { src:purl(p) }
                    : Object.assign({}, p, { src: purl(p.src || p) })));
  if (!list.length) return;
  // 布局只由 WebGL 计算。高清层保留独立元数据，换图时不改原始清单。
  PHOTOS = list.map(p => ({ src:p.src, date:p.date || '', focusX:p.focusX, aspect:0 }));
  PHOTO_LIST = list;
  pushPhotos();
  // GL 或图片清单先就绪都可以，两个场景只启动一次共享轮询。
  ROTA.start();
}
let PHOTO_LIST = [];
/* GL 是在 tryGL() 之后才有的（重试成功时 preparePhotos 早就跑完了），
   所以把"投递"单独拆一个函数，afterGL() 里再补一次，否则那批照片永远进不了显存。 */
function pushPhotos(){
  if (!GL || !PHOTO_LIST.length) return;
  try { GL.setPhotos(PHOTO_LIST); } catch (err) { if (console.warn) console.warn('[photo] 装载失败：', err && err.message); }
  /* [轮播] setPhotos 会把每一格的内容退回"本地那张"（重建记录）。掉过显卡上下文之后
     afterGL 又跑一次 pushPhotos，若不让轮播重新认领，owners 还记着旧数字 → 再也不会补第二遍。
     resync 自带 started 判断；两个调用点（preparePhotos / afterGL）都在这行脚本执行之后，不会踩 TDZ。 */
  PHOTOS.forEach((rec, i) => {
    const home = PHOTO_LIST[i];
    rec.src = home.src; rec.date = home.date || ''; rec.aspect = 0;
  });
  FOCUS_IMG.clear();
  ROTA.resync();
}

/* ================== [轮播] 访客照片进星云海 ==================
   规则（2026-12-12 与用户逐条定下）：
     · 星云按周期选图，照片墙使用同一份公开列表独立排版，不受轮播结果影响。
     · 槽位数 = content.js 里照片的张数，**位置一个不动**：GL 的格子是按序号算出来的
       （黄金角 + 半径 + spread=(n-12)/62 + sizeK=√(14/n)），张数一改整片星河重排。
       所以访客图只能"同格换内容"，绝不能"往列表里加一张"。
     · 默认每格站着自己那张本地照片；**访客图来抢格子**：
       一张访客图在某个周期里 claimed 的格子 = hash(key, 周期) % N，抢到就把那格的本地照片顶掉。
     · **被顶掉的不消失**：下一个周期哈希换一批，没被抢的格子就自己回来了（"轮播回来"）。
     · 周期 20 分钟，**按墙上时钟算** → 所有人看到同一棵（不是各浏览器自己轮）。
     · 不设外来图上限：传得多的时候格子就都被占，这是用户明确要的（他打算把内置照片删掉、
       以后都走上传）。
     · 刚上传的那张**立刻占一格**，不等周期；正在放大看的那张永远不被换掉。
   降级：拿不到接口（Pages 上没有 /api、后端没起、跨源被挡）→ 池子空 → 一格都不换，
   画面与今天完全一致。轮播是**锦上添花**，坏了不许影响看树。 */
function guestPhoto(row){
  const img = row?.image;
  if (!img?.url) return null;
  const url = path => new URL(path, new URL(API, location.href)).href;
  return { key:'sub:' + row.id, id:row.id, src:url(img.url), thumb:url(img.thumb_url || img.url),
           date:(row.created_at || '').slice(0, 10), ts:Date.parse(row.created_at || '') || 0 };
}

// 整批获取成功才替换旧列表。单页超时或异常不应导致墙上内容暂时消失。
async function fetchFeed(kind, pages){
  const rows = [];
  let before = null;
  for (let page = 0; page < pages; page++){
    const ctrl = new AbortController();
    const timeout = setTimeout(() => ctrl.abort(), 15000);
    try {
      const u = API + '/submissions?limit=100&kind=' + kind + (before ? '&before=' + before : '');
      const r = await fetch(u, { headers:{accept:'application/json'}, cache:'no-store', signal:ctrl.signal });
      if (!r.ok) throw new Error('feed ' + r.status);
      const j = await r.json();
      if (!Array.isArray(j.data)) throw new Error('invalid feed');
      rows.push(...j.data);
      before = j.meta?.next_before;
      if (!before || j.data.length < 100) break;
    } finally { clearTimeout(timeout); }
  }
  return rows;
}

const ROTA = (() => {
  const PERIOD_MS = 20 * 60 * 1000;      // 轮播周期（重新抢格子）
  const POLL_MS = 5 * 60 * 1000;         // 拉新图的间隔（周期之外也想知道有人传了）
  let revision = 0;
  const OFF = Q.get('norota') !== null || X.photoRotate === false;   // ?norota=1 关轮播（取证/排障用）
  let wallSignature = '';
  function updatePool(items){
    // 从新到旧去重，避免即时回执和分页数据在墙上生成两份。
    pool = [...new Map(items.map(it => [it.key, it])).values()];
    const signature = pool.map(it => it.key).join(',');
    if (signature !== wallSignature){
      wallSignature = signature;
      requestWallRefresh();
    }
  }
  let pool = [], owners = {}, pins = {}, timer = 0, period = -1, started = false, fetching = false;

  /* 32 位 FNV-1a：跨浏览器逐位一致（Math.random / Date 参与的话就不一致了），
     这是"所有人看到同一棵"的全部依赖。 */
  const hash = (s) => {
    let h = 0x811c9dc5;
    for (let k = 0; k < s.length; k++){
      h ^= s.charCodeAt(k);
      h = (h + (h << 1) + (h << 4) + (h << 7) + (h << 8) + (h << 24)) >>> 0;
    }
    return h >>> 0;
  };
  const nowPeriod = () => Math.floor(Date.now() / PERIOD_MS);
  const keyOf = (it) => it.key;
  /* 抢格子：同一格多个来抢时，分数高者得。分数 = 该访客图在本周期的哈希；
     **本周期内刚传的**再加一个高位，保证新东西立刻挤得进去（用户："立刻出现"）。 */
  const score = (it, P) => hash(keyOf(it) + '#' + P) + ((it.fresh ? 0x80000000 : 0) >>> 0);
  const claim = (it, P, n) => hash(keyOf(it) + '@' + P) % n;

  function plan(n){
    const P = period, best = new Array(n).fill(null);
    /* pins = 本机强插的格子（刚传完那张）。它们的分数封顶，谁也抢不走，
       但要给一个**真的属于这格的**条目，否则 apply 会以为"没人占"把它抹掉。 */
    const pinned = new Set();
    for (const k in pins){
      const s = +k;
      if (s >= 0 && s < n) { best[s] = { it:pins[k], sc:Infinity }; pinned.add(pins[k].key); }
    }
    for (const it of pool){
      if (pinned.has(it.key)) continue;
      const s = claim(it, P, n), sc = score(it, P);
      if (!best[s] || sc > best[s].sc) best[s] = { it, sc };
    }
    return best;
  }
  /* 把一格的"应该站谁"落到 GL + 页面那两份平行列表上。
     GL 侧同格换 src（不重排）；页面侧 PHOTOS[i] 与 #sky 的缓存必须一起改，
     否则会出现"星海里是这张、点开是那张"——这是本功能最容易穿帮的地方。 */
  function put(i, it){
    const home = PHOTO_LIST[i], rec = PHOTOS[i];
    const key = it?.key || '';
    const src = it?.src || home.src;
    const date = (it || home).date || '';
    if (owners[i] === key && !GL.photoAt(i)?.pending) return;
    GL.swapPhoto(i, {
      src:it?.thumb || src, date, caption:(it || home).caption || '',
      commit(){
        // GL 持有可用纹理之后，高清层才切换到对应的原图。
        owners[i] = key;
        rec.src = src; rec.date = date; rec.aspect = 0;
        FOCUS_IMG.delete(i);
      }
    });
  }
  function apply(){
    if (OFF || !GL || !PHOTO_LIST.length) return;
    plan(PHOTO_LIST.length).forEach((entry, i) => put(i, entry?.it));
  }
  /* 刚传完那张：不等周期，直接给它挑一格。优先挑**此刻不在屏幕上**的格子（看不见→不跳戏），
     全是屏幕上的就退回按哈希算出来的那一格。 */
  function announce(item){
    if (!item?.src) return;
    const n = PHOTO_LIST.length;
    revision++;
    item.fresh = true; item.key = 'sub:' + item.id;
    updatePool([item, ...pool.filter(p => p.key !== item.key)].sort((a,b) => b.id - a.id));
    if (OFF || !n) return;
    const free = (GL?.offScreenSlots?.() || []).filter(i => !pins[i]);
    const P = period;
    const slot = free.length ? free[hash(item.key + '!now') % free.length] : claim(item, P, n);
    pins[slot] = item;                             // 强插：这一格本周期归它（apply 里 owners 对齐）
    apply();
  }
  async function pull(){
    if (fetching) return;
    fetching = true;
    const version = revision;
    try {
      const rows = await fetchFeed('image', 6);
      if (version !== revision) return;
      const now = Date.now();
      updatePool(rows.map(guestPhoto).filter(Boolean));
      const publicKeys = new Set(pool.map(it => it.key));
      for (const k in pins) if (!publicKeys.has(pins[k].key)) delete pins[k];
      for (const it of pool) it.fresh = now - it.ts < PERIOD_MS;
      apply();
    } catch (_) { /* 保留上次完整快照 */ }
    finally { fetching = false; }
  }
  function tick(){
    const P = nowPeriod();
    if (P !== period){
      period = P;
      /* 周期一换，本机强插的格子交还给哈希去抢：刚传的那张若还被选中就继续站着，
         否则被别人的图顶掉——这就是"不定时轮播"，也是被顶掉的照片能回来的原因。 */
      pins = {};
      apply();
    }
    return pull();
  }
  function start(){
    if (started) return;
    started = true;
    period = nowPeriod();
    for (let i = 0; i < PHOTO_LIST.length; i++) owners[i] = '';   // 每格现在站着的是"本地那张"= 无主
    timer = setInterval(tick, POLL_MS);
    pull();
  }
  /* WebGL 上下文丢了会重建整套照片记录（pushPhotos 又跑一次 setPhotos），那批 rec 是全新的、
     内容全退回本地照片。若 owners 不改，apply() 会以为"已经换过了"而永远不再补——
     表现就是"掉过一次显卡上下文之后，访客的图再也不出现了"。所以重推之后把归属清空重来。 */
  function resync(){
    if (OFF || !started) return;
    /* owners 是普通对象、没有 length：按 PHOTO_LIST 的格数清，别写 owners.length（那样循环一次都不进） */
    for (let i = 0; i < PHOTO_LIST.length; i++) owners[i] = '';
    apply();
  }
  return { start, announce, resync, wallPhotos: () => pool,
           get poolSize(){ return pool.length; }, get on(){ return !OFF; },
           /* 仅供 headless 取证（verify_rota.py）：不接轮播的页面永远不会读这几个键。
              tick=手动走一次"周期滚动 + 拉取"，plan=只算不改，owners=每格现在站着谁。 */
           _t: { tick, plan, apply, owners: () => owners, period: () => period,
                 setPool: (v) => { pool = v.slice(); pins = {}; },   // 取证换池子时连强插一起清掉
                 setPeriod: (v) => { period = v; } } };

})();

/* ================== [v2.86] 访客祝福 → 第三页那面墙 ==================
   与云海轮播（ROTA）是两套东西：云海那张池子只管**图片**，这里管**文字**。
   文字不进 GL（粒子的 setText 一生只能装一句话、且字体是 85KB 子集，陌生人写的字必缺），
   它直接做成 DOM 墙里的拍立得文字卡，点开读全文。
   降级与 ROTA 同理：拿不到接口 / 后端没起 / ?notext=1 → 池子空 → 墙与今天一字不差。 */
const TXW = (() => {
  const OFF = Q.get('notext') !== null || X.textWall === false;
  const POLL = 5 * 60 * 1000;
  let revision = 0;
  let pool = [], sig = '', timer = 0, started = false, fetching = false;

  async function pull(){
    if (OFF || fetching) return;
    fetching = true;
    const version = revision;
    try {
      const rows = await fetchFeed('text', 3);
      if (version !== revision) return;
      const got = rows.filter(row => row?.text).map(row => ({
        txt:true, key:'txt:' + row.id, id:row.id, text:String(row.text),
        date:String(row.created_at || '').slice(0, 10).replace(/-/g, '.')
      }));
      const ns = got.map((g) => g.key).join(',');
      pool = got;
      if (ns !== sig){ sig = ns; touch(); }              // 内容真变了才重排 DOM
    } catch (_){ /* 没有后端就一张文字卡都不加 */ }
    finally { fetching = false; }
  }
  /* 刚送出的那句：不等轮询，当场进池子（用户："立刻出现"）。 */
  function announce(o){
    if (OFF || !o || !o.text) return;
    revision++;
    const key = 'txt:' + o.id;
    const it = { txt: true, key, id: o.id, text: String(o.text),
                 date: o.date || String(new Date().toISOString()).slice(0, 10).replace(/-/g, '.') };
    const at = pool.findIndex((x) => x.key === key);
    if (at >= 0) pool[at] = it; else pool.unshift(it);
    sig = pool.map((x) => x.key).join(',');
    touch();
  }
  function touch(){ if (started) requestWallRefresh(); }
  function start(){
    if (OFF || started) return;
    started = true;
    timer = setInterval(pull, POLL);
    pull();
  }
  return { start, announce, pull,
           ok: () => !OFF, size: () => pool.length,
           at: (i) => pool[i],
           /* 给墙用：整份池子（新→旧），wallBuild 按列切片穿插 */
           list: () => (OFF ? [] : pool),
           _t: { set: (v) => { pool = v.slice(); sig = pool.map((x) => x.key).join(','); },
                 rebuild: () => refreshWall(), get started_(){ return started; } } };
})();


/* 放大着的照片在屏幕上的框：绘制与命中**必须同一个口径**，否则点得着的地方画的是别的东西。
   宽度取屏幕的 0.78（封顶 330）；上一版乘 1.55 会胖到 446 > 390 屏宽，照片左右各被切掉一截。 */
/* 放大的盒子：横图吃满宽、竖图吃满高，**永远按原图比例算，一律不裁切**。
   GL 的高清层与 2D 降级路径共用这一个函数，交接时不会跳。 */
/* [v2.6] 分栏落点有两种摆法，按"哪种把照片放得更大"现算：
   A 贴着右边、左边整条留给字——竖图（ar≈0.45）走这条；
   B 整幅横过来，塞进字带**上方或下方**那块空——横图（ar≈2.2，这次 57 张里有 55 张）走这条。
   只按 A 摆的话，一张 2.2:1 的游戏截图在 390 宽的竖屏上只剩 189×86，等于没放大。
   返回值里 bw/bh/panX/panY 是给 GL 那边的同一套参数：高清层与 GL 必须落在同一块地方，
   否则交叉淡入的那半秒会看见两张照片各走各路。
   注意轴向：panX/panY 是"从屏心往右/往上多少个半屏"——世界系的 u 轴朝上，css 的 y 朝下，
   所以 panY = 1 - 2y/H 而不是 2y/H-1（写反过，实测横屏差 23px、竖屏整张跑到字下面）。 */
function splitTextBand(){
  if (GL && GL.screenOfText){ const t = GL.screenOfText(); if (t) return t; }   // [v2.16] 字号不再随第三页缩放，直接问运行时当前的字框
  return { t: Math.round(H * 0.40), b: Math.round(H * 0.58) };                        // 2D 降级没有投影可问，给个保守带
}
function splitBox(ar){
  const p = SPLITP(), E = 10;
  const wa = Math.min(W * p.box[0], H * p.box[1] * ar), ha = wa / ar;
  /* [v2.48] 竖直方向不再吃固定 cy：把"下方日期那条"先扣掉，卡片在剩下的空间里上下居中。
     原来 cy=0.45 时，长图（h≈335）顶边只剩 8px、底下却留了 47px，
     看着就是"被日期顶上去、贴着顶边"；现在上下留白相等，日期仍然在卡片外、不出屏。 */
  const dateFs = Math.round(cl(W * 0.036, 12, 17));
  const dateRow = Math.round(H * 0.016) + dateFs + Math.round(H * 0.02);
  const haFit = Math.min(ha, H - dateRow);                       // 万一大到没地方放日期，先让卡片收一点
  const waFit = haFit * ar;
  const yc = Math.round((H - dateRow) / 2);                      // 可用区间的正中
  /* [v2.50] 单张照片可以覆盖横向落点（content.js 里的 focusX），其余仍走 SPLIT_P 的 cx */
  const fi = GL ? GL.focus : -1;
  const frec = (fi >= 0 && PHOTOS[fi]) ? PHOTOS[fi] : null;
  const cx = (frec && typeof frec.focusX === 'number') ? cl(frec.focusX, 0.05, 0.95) : p.cx;
  let best = { x: W * cx, y: yc, w: waFit, h: haFit, a: waFit * haFit,
               bw: p.box[0], bh: p.box[1], panX: 2 * cx - 1, panY: 1 - 2 * yc / H, dateAbove: false };
  const tb = splitTextBand(), gap = Math.round(H * 0.025) + 14;   // 14 = 日期那行字的位子
  for (const band of [[Math.round(H * 0.055), tb.t - gap], [tb.b + gap, H - Math.round(H * 0.06)]]){
    const hAv = band[1] - band[0];
    if (hAv < H * 0.12) continue;
    const w = Math.min(W - 2 * E, hAv * ar), h = w / ar, yc = (band[0] + band[1]) / 2;
    if (w * h > best.a) best = { x: W / 2, y: yc, w, h, a: w * h, bw: w / W, bh: h / H,
                                 panX: 0, panY: 1 - yc / H * 2, dateAbove: yc < H * 0.5 };
  }
  return best;
}
function focusAR(){
  const i = GL ? GL.focus : -1;
  if (i < 0) return 0.75;
  /* 宽高比以运行时那份为准（GL 在图片解码成功时记下，没记到就退回它的默认档）。
     不能用 photoRects 反推：那是"已经按盒子 contain-fit 过"的结果，拿它当输入就成了死循环。 */
  if (GL && GL.photoAspect) return GL.photoAspect(i) || 0.75;
  const rec = PHOTOS[i];
  return (rec && rec.aspect) || 0.75;
}
function photoFocusBox(ar){
  /* 分栏（手机）：照片收到右边或字带上下；不分栏（桌面）：居中吃满画面。
     数值必须与 GL 那边 setFocusBox / setPhotoPan(Y) 传过去的同一套，否则交接会错位。 */
  ar = ar || 0.75;
  if (SPLIT && !LAND){                          // [v2.14] 手机竖屏：点照片全屏，按整屏 contain-fit
    const w = Math.min(W * 0.98, H * 0.96 * ar);
    return { x: W / 2, y: H / 2, w, h: w / ar, dateAbove: false };
  }
  if (!SPLIT) {
    const w = Math.min(W * 0.92, H * 0.70 * ar);
    return { x: W / 2, y: H * 0.44, w, h: w / ar, dateAbove: false };
  }
  const l = splitBox(ar);
  return { x: l.x, y: l.y, w: l.w, h: l.h, dateAbove: l.dateAbove };
}

/* [v2.3] GL 在跑时，放大中的照片改由这一层画：#sky 是 2×DPR 的 2D 画布，把整张原图贴上去
   就是清楚的；GL 那边同一张卡按 focusMix 淡出，两层交叉，看不出交接。
   为什么不在 GL 里画清楚——GL 的场景离屏缓冲只有画布的 medium 20% / high 35%，那是给
   25 万粒子换帧率的代价；为了一张照片去提它，§6.2 的亮度定标整个作废。 */
// 只保留最近查看的几张高清图，下载失败时继续显示 GL 小图。
const FOCUS_IMG = new Map();
function focusImg(i){
  const rec = PHOTOS[i]; if (!rec) return null;
  const cached = FOCUS_IMG.get(i);
  if (cached?.ok) return cached.img;
  if (cached && (!cached.retryAt || cached.retryAt > performance.now())) return null;
  const im = new Image(), entry = { img:im, ok:false, tries:(cached?.tries || 0) + 1 };
  FOCUS_IMG.set(i, entry);
  if (FOCUS_IMG.size > 3) FOCUS_IMG.delete(FOCUS_IMG.keys().next().value);
  im.onload = () => {
    if (FOCUS_IMG.get(i) !== entry) return;
    entry.ok = true; rec.aspect = im.naturalWidth / im.naturalHeight;
  };
  im.onerror = () => {
    entry.retryAt = performance.now() + Math.min(30000, 500 * 2 ** entry.tries);
  };
  im.src = rec.src;
  return null;
}
function drawFocusOverlay(){
  if (!GL) return;                                      // GL 没起来时这张画布上什么都没有
  const i = GL.focus; if (i < 0) return;
  const rec = PHOTOS[i]; if (!rec) return;
  const img = focusImg(i);
  const m = cl(GL.focusMix || 0, 0, 1);
  /* 交接窗口：GL 那张从 mix 起就开始指数淡出，这一层在 0.32–0.70 之间淡入，
     交叉点落在 0.5 附近——两边都只有半透明，看不出是两张图在换班。 */
  const t0 = cl((m - 0.32) / 0.38, 0, 1), vis = t0 * t0 * (3 - 2 * t0);
  if (!img || vis < 0.01) return;
  const bx = photoFocusBox(focusAR());
  /* 交接期间照着 GL 那张的**当前**框画：它是从星位飞到落点的，越飞越近，
     mix 到 1 时和落点框自然重合。要是照着落点画，中途就会看见两张照片各走各路。 */
  /* [v2.49] 定格不再硬切。原来 m≥0.995 时"跟 GL 框"直接换成"最终落点"：
     GL 那张的收敛是指数尾巴，切的那一刻实测还差 11.8px，于是飞到位之后会**突然跳一下再冻住**，
     就是用户说的"乍然卡在一个位置"。现在 0.93→1 之间把两者的框平滑插值，
     残差摊进约半秒里吃掉。GL 那张在 m>0.9 时 alpha 已 <0.002，插值期间不会出现重影。 */
  let fly = bx;
  const gr = GL.focusRect ? GL.focusRect() : null;
  if (gr && gr.w > 8){
    const k = cl((m - 0.93) / 0.07, 0, 1), kk = k * k * (3 - 2 * k);
    fly = { x: gr.x + (bx.x - gr.x) * kk, y: gr.y + (bx.y - gr.y) * kk,
            w: gr.w + (bx.w - gr.w) * kk, h: gr.h + (bx.h - gr.h) * kk };
  }
  const s = SPLIT ? 1 : (0.90 + 0.10 * m);              // 分栏不做放大回弹，直接落位
  /* [v2.53] 画出来的框对齐到整像素。收尾阶段框的变化只剩 0.1px 级，但 canvas 每帧都会
     按新的尺寸重新采样这张照片——缩放相位一变，画面就会"蠕动/发毛"，看着就是一点点卡顿感。
     取整之后相位稳定，最后一小段完全静止；飞行段 1px 的量化在 60fps 下看不出来。 */
  const w = Math.round(fly.w * s), h = Math.round(fly.h * s);
  const x = Math.round(fly.x - w / 2), y = Math.round(fly.y - h / 2);
  const rad = Math.min(w, h) * 0.055, A = 'source-over';
  /* [v2.40] 撤掉 v2.39 的拍立得卡纸，放大态回到原来的样子：
     深色卡片 + 整张 contain 进去 + 一圈暖金细边。 */
  ctx.save(); ctx.globalCompositeOperation = A; ctx.globalAlpha = vis;
  ctx.shadowColor = 'rgba(0,0,0,.6)'; ctx.shadowBlur = Math.round(26 * W / 390); ctx.shadowOffsetY = 10;
  roundPath(ctx, x, y, w, h, rad); ctx.fillStyle = 'rgb(8,10,18)'; ctx.fill();
  ctx.restore();
  ctx.save(); ctx.globalCompositeOperation = A; ctx.globalAlpha = vis;
  roundPath(ctx, x, y, w, h, rad); ctx.clip();
  ctx.drawImage(img, x, y, w, h);                       // contain：整张都在，不裁不留黑边
  ctx.restore();
  ctx.save(); ctx.globalCompositeOperation = A; ctx.globalAlpha = vis;
  roundPath(ctx, x, y, w, h, rad);
  ctx.strokeStyle = 'rgba(255,222,164,.55)'; ctx.lineWidth = 1.5; ctx.stroke();
  ctx.restore();
  /* 日期打在卡片**外面**：截图本身到处是 UI，字叠上去就成了噪点 */
  if (rec.date){
    const fs = Math.round(cl(W * 0.036, 12, 17));
    ctx.font = '600 ' + fs + 'px "XMasFlower",-apple-system,sans-serif';
    ctx.textAlign = 'center';
    ctx.fillStyle = 'rgba(255,243,230,.62)';
    /* [v2.46] 原来下方用 'alphabetic' 基线：字是从 dy 往上画的，
       而 dy 只比卡片底边低 H*0.016（≈6px），字高 17px → 字顶反而扎进卡片 11px，
       这就是"图片和下面日期重叠"。改成 top 基线，字从 dy 往下长，恒定不压卡片。
       上方那档本来就用 bottom 基线（字底在 dy），也没有重叠，保持不动。 */
    const gap = Math.round(H * 0.016);
    const dy = bx.dateAbove ? y - Math.round(H * 0.022) : y + h + gap;
    ctx.textBaseline = bx.dateAbove ? 'bottom' : 'top';
    ctx.fillText(rec.date, fly.x, dy);                   // 跟着卡片中心，不跟着整屏
    ctx.textBaseline = 'alphabetic';
  }
  ctx.restore();
  ctx.globalAlpha = 1; ctx.globalCompositeOperation = A;
}

/* 圆角矩形路径：原来的 roundRect 是随祝福语精灵一起删掉的，2D 照片又要圆角，这里补一个 */
function roundPath(g, x, y, w, h, r){
  r = Math.min(r, w / 2, h / 2);
  g.beginPath();
  g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r);
  g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath();
}
