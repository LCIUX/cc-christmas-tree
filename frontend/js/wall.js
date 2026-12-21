"use strict";
/* ===========================================================================
   [v2.9] 文字态照片墙（主体在右 3/5，左边越界进文字区）：原生移植 React Bits DriftWall
   - 多列竖直漂移，相邻列反向；透视倾斜 + 指针视差；悬停列暂停、该块浮起去暗；
   - 边缘用遮罩溶进星云；照片 URL 与 GL 共用 purl（?v=）缓存，不重复下载；
   - 只在桌面 / 手机横屏且 GL 在跑时出场（2D 降级没有相机横移，墙会压住居中的字）；
   - 动画不自己开 rAF，跟着主循环的 wallTick 走（多一条链 = 多一个冻结假死的坑）。
   [v2.11] 三处改动：
     1) 容器铺满全屏、平面中心 62%，左边几列靠遮罩渐隐——不再有一刀切的分割线；
     2) 图片全部预加载 + 同步解码（原来 lazy + async 会让新进视野的瓦片先露出 #0b0b12
        的底色，看起来就是"放着放着一块突然黑了"）；
     3) 瓦片可点：点在右边放大展示（#wfocus），点在字上才回树。
   [v2.19] 最右一列恢复可见：4 列按屏幕横向带（31.5%→99.5%）精确等分，基准倾角收到 2°，
     右缘遮罩只在最后 1% 溶边。
   =========================================================================== */
/* [v2.19] 墙在屏幕上占的横向带（W 的比例）：左缘叠着字带右半，右缘留 0.5% 给遮罩溶边。
   4 列在这条带里等分；CSS 的 .plane left / perspective-origin 取带中心 65.5%。 */
const WALL_BAND = { l: 0.315, r: 0.995 };
const WALL = {
  built:false, wallW:0, wallH:0, gap:16, tileH:0, unit:0, colW:0, columns:0,
  tracks:[], tileEls:[], copyH:[], offsets:[], vels:[], base:[], items:[], starts:[],
  hoverCol:-1, active:null, tpx:0, tpy:0, px:0, py:0,
  tilt:2,                         // [v2.33] 整面墙在屏幕平面内顺时针倾斜的角度（deg，正=顺时针）
  focus:null                      // [v2.11] 正在放大的那张（瓦片元素），null = 没放大
};
/* ================== [v2.86] 文字卡（墙上的拍立得） ==================
   两个都必须记住的点：
   ① 倾斜角与贴纸参数**全部来自 hash(key)**，不用 Math.random —— 否则每人看到的墙都不一样，
      而且每次重建 DOM 纸就换个姿势。取高位一定要 `>>>`（无符号）：`>>` 在 h ≥ 2³¹ 时是负数，
      拿来当数组下标会静默变 undefined（我在样张里就这么炸过一次）。
   ② 文本一律 textContent 写入。全站零 innerHTML 是既有事实，别为了省事破掉它。 */
const hash32 = (s) => {
  let h = 0x811c9dc5;
  for (let k = 0; k < s.length; k++){
    h ^= s.charCodeAt(k);
    h = (h + (h << 1) + (h << 4) + (h << 7) + (h << 8) + (h << 24)) >>> 0;
  }
  return h >>> 0;
};
const POLA_AR = 1.31;                     // 参考图实测 532×405
const POLA_SHRINK = 0.85;                 // [v2.86] 纸占格子的比例（0.90→0.85，他说"再小一点点"）
const POLA_ANG = [-5, 22, 58, 128, -32, 66, 104];   // 90° 已删（他 2026-12-13："把 90° 的删掉"）
/* 贴纸。**只许出现在卡片上方**（他 2026-12-12 定的），所以一律沿上边贴：中心压在上边缘上，
   向上探出 oh、向下伸进纸里 bh-oh。角度决定它看起来是横着、斜压角还是竖着挂下来。 */
/* 横向轨道。第一档是**左上角**（他 2026-12-13 一路点出来的：
   "左上角的位置也要贴纸" → "为什么那么短，而且太左边了" → "再往右移动一些" →
   "93% 这一排不要了，然后 18% 百分比的角度全部都要"）。
   所以现在是四轨 [.18, .55, .68, .81]，**93% 已删**；
   左上角**不再限定浅角**（`POLA_CORNER_ANG` 整块删掉），七档角度与别的轨道一样。
   代价（量过，不是猜）：58° 往上那几档是竖着压下来的，外接框**竖向盖掉日期框约 92%**，
   日期整条在胶带底下（alpha .60 半透明，透得过去但确实被压）。正文安全：
   最狠一档伸进纸里 24.2px，正文从 32.1px 起。带子左缘最多探出纸外约 12px，
   仍在"内缩 14 + 列间距 16"里。 */
const POLA_LANE = [0.18, 0.55, 0.68, 0.81];
/* 颜色：他 2026-12-13 先砍到三支（"我只要蓝色 白色 粉色"），再一句
   "**颜色要亮一点，比如天蓝色，然后纯白啊什么的**" → 三支全部提亮提饱和。
   注意"亮"改的是**色相/饱和度**，不是透明度：40% 透（alpha .60 → .40）一个数没动。
   压在暗背景上会发光，压在白纸上仍然是淡淡的一层（白那支在纸上近乎看不见，这是纯白的物理结果）。
   元素上没有 opacity，下面写的就是最终 alpha。 */
const POLA_TAPES = [['rgba(96,196,255,.60)', 'rgba(64,168,235,.40)'],    // 天蓝
                    ['rgba(255,255,255,.60)', 'rgba(235,242,250,.40)'],  // 纯白
                    ['rgba(255,150,196,.60)', 'rgba(240,120,172,.40)']]; // 亮粉
function polaGeom(it, boxW, boxH){
  const cw = Math.round(Math.min(boxW * POLA_SHRINK, boxH * POLA_SHRINK * POLA_AR));
  const ch = Math.round(cw / POLA_AR);
  const h = hash32(it.key || String(it.id || ''));
  return { cw, ch, h,
           rot: ((((h >>> 7) % 401) - 200) / 100).toFixed(2),   // −2°…+2°
           pfs: Math.max(10, Math.round(cw * 0.050)),           // 日期比正文小一档
           tfs: Math.max(12, Math.round(cw * 0.068)) };   // 正文（他 2026-12-13："字也可以再大一点点"）
}
/* 贴纸定位。**只沿上边贴，且一半悬在纸外一半贴在纸里**（他一路点出来的定稿：
   "贴纸只允许在卡片的上方" → "都往上一点" → "各一半就好了，现在又太外来"）。
   做法：把条子旋转后的**外接框中心**放在纸的上边缘上（top = -t/2），于是上下各占 bh/2。
   必须按外接框算：贴纸是绕自己中心转的，只看 left/top 不知道它最后占多大——
   旧版因此既被瓦片 overflow:hidden 切掉一截（"被挡住挡死"），又会压住正文。
   上探 bh/2 最多约 24px（66°/128° 那两档），落在"纸顶→瓦片顶 13.5px 内缩 + 16px 列间距"的空隙里，
   而同一列上面那块是前一个兄弟节点、绘制在下 → 看得见也不会被裁。
   与纸高无关，所以不再需要 ch 参数。 */
function tapeCSS(h, cw){
  const ang = POLA_ANG[(h >>> 3) % POLA_ANG.length];
  const pair = POLA_TAPES[(h >>> 9) % POLA_TAPES.length];
  const w = Math.max(16, Math.round(cw * 0.22));
  const t = Math.max(8, Math.round(cw * 0.10));
  const rad = ang * Math.PI / 180;
  const bw = w * Math.abs(Math.cos(rad)) + t * Math.abs(Math.sin(rad));
  const cx = Math.min(POLA_LANE[(h >>> 12) % POLA_LANE.length] * cw, cw + (bw - w) / 2);
  return 'left:' + (cx - w / 2).toFixed(1) + 'px;top:' + (-t / 2).toFixed(1) + 'px;' +
         'width:' + w + 'px;height:' + t + 'px;transform:rotate(' + ang + 'deg);' +
         'background:linear-gradient(180deg,' + pair[0] + ',' + pair[1] + ')';
}
/* 造一张纸（瓦片与展开态共用，保证"取下来还是那张纸"） */
function polaEl(it, g){
  const el = document.createElement('div');
  el.className = 'pola';
  el.style.setProperty('--pw', g.cw + 'px');
  el.style.setProperty('--ph', g.ch + 'px');
  el.style.setProperty('--rot', g.rot + 'deg');
  el.style.setProperty('--pfs', g.pfs + 'px');
  el.style.setProperty('--tfs', g.tfs + 'px');
  const dt = document.createElement('span'); dt.className = 'dt'; dt.textContent = it.date || '';
  const bd = document.createElement('div'); bd.className = 'bd'; bd.textContent = it.text || '';
  const tp = document.createElement('span'); tp.className = 'tp';
  tp.style.cssText = tapeCSS(g.h, g.cw);              // cssText 里只有我们自己算出来的数值
  el.appendChild(dt); el.appendChild(bd); el.appendChild(tp);
  return el;
}
// 两种投稿共享一次更新。放大期间保留当前卡片，收起时再刷新。
let wallRefreshTimer = 0, wallDirty = false;
function requestWallRefresh(){
  if (!WALL.built) return;
  wallDirty = true;
  if (!wallRefreshTimer) wallRefreshTimer = setTimeout(refreshWall, 150);
}
function refreshWall(){
  clearTimeout(wallRefreshTimer);
  wallRefreshTimer = 0;
  if (!WALL.focus) wallBuild(true);
}

// 每次打开页面从空墙开始。重建时保留已有卡片的顺序，只给新增内容抽签。
function wallColumns(groups, columns, previous){
  const key = it => it.key || it.src;
  const pending = new Map(groups.flat().map(it => [key(it), it]));
  const cols = Array.from({length:columns}, (_, c) => {
    const kept = [];
    for (const old of previous[c] || []){
      const id = key(old);
      if (pending.has(id)){
        kept.push(pending.get(id));
        pending.delete(id);
      }
    }
    return kept;
  });
  for (const group of groups){
    const ids = new Set(group.map(key));
    const counts = cols.map(col => col.filter(it => ids.has(key(it))).length);
    // 同类数量优先均分，再选总数较少的列，平局随机。
    for (const it of group){
      if (!pending.delete(key(it))) continue;
      const min = Math.min(...counts);
      const choices = counts.map((_, c) => c).filter(c => counts[c] === min);
      const shortest = Math.min(...choices.map(c => cols[c].length));
      const ties = choices.filter(c => cols[c].length === shortest);
      const c = ties[Math.floor(Math.random() * ties.length)];
      const col = cols[c];
      col.splice(Math.floor(Math.random() * (col.length + 1)), 0, it);
      counts[c]++;
    }
  }
  return cols;
}

function wallBuild(force){
  const el = document.getElementById('wall');
  const plane = el && el.querySelector('.plane');
  if (!plane || (WALL.built && !force)) return;
  /* [v2.19] 列宽不再按 wallW*1.3 放大：4 列按屏幕上的横向带精确等分，整面墙（含最右一列）
     都落在屏内。旧算法 1.3 倍 × scale(1.18) 把右列甩出右缘，再被右缘 88%→100% 的遮罩
     吃干净——最右那列等于不存在。 */
  const wallW = Math.round((WALL_BAND.r - WALL_BAND.l) * W);
  const wallH = el.clientHeight || H;
  if (wallW < 40 || wallH < 40) return;
  const gap = 16;
  const columns = 4;
  const tileW = Math.max(96, Math.floor(wallW / columns) - gap);
  const tileH = Math.round(tileW * 0.72);
  const unit = tileH + gap;
  // 轨道只铺满视口和两侧预取区域，额外留出倾角和一行滚动余量。
  const need = wallH * 1.8;
  const rows = Math.ceil(need / unit) + 4;
  const raw = (X.photos || []);
  const photos = raw.map((p, i) => ({
    src:purl(typeof p === 'string' ? p : p?.src || p), i
  })).filter(p => !!p.src);
  const visitors = ROTA.wallPhotos();
  const empty = !photos.length && !visitors.length && !TXW.size();
  el.classList.toggle('empty', empty);
  if (empty && !WALL.built) return;
  wallDirty = false;
  const cols = wallColumns([photos, visitors, TXW.list()], columns, WALL.items);
  const newest = visitors[0];
  const reveal = newest && WALL.built && !WALL.items.some(col => col.some(it => it.key === newest.key));
  // 沿用原来长轨道的初始居中位置，使首屏照片顺序不随虚拟窗口大小改变。
  const oldHeight = Math.max(...cols.map(col => {
    const h = Math.max(unit, col.length * unit);
    return (Math.ceil(need / h) + 2) * h;
  }));
  const reuse = WALL.unit === unit && WALL.colW === tileW + gap && WALL.rows === rows;
  if (!reuse) {
    plane.replaceChildren();
    WALL.tracks = []; WALL.tileEls = [];
    for (let c = 0; c < columns; c++){
      const col = document.createElement('div'), track = document.createElement('div');
      col.className = 'col'; col.style.width = (tileW + gap) + 'px';
      track.className = 'track';
      const list = [];
      for (let i = 0; i < rows; i++){
        const tile = document.createElement('div');
        tile.className = 'tile'; tile.dataset.col = c;
        tile.style.height = unit + 'px';
        track.appendChild(tile); list.push(tile);
      }
      col.appendChild(track); plane.appendChild(col);
      WALL.tracks.push(track); WALL.tileEls.push(list);
    }
  }
  el.style.setProperty('--wg', gap + 'px');
  WALL.built = true; WALL.wallW = wallW; WALL.wallH = wallH;
  WALL.gap = gap; WALL.unit = unit; WALL.tileH = tileH;
  WALL.colW = tileW + gap; WALL.columns = columns; WALL.rows = rows;
  WALL.items = cols;
  setWallActive(null);
  cols.forEach((col, c) => {
    const copyH = Math.max(unit, col.length * unit);
    const off0 = copyH * ((c * 0.37) % 1);
    const offset = reuse ? WALL.offsets[c] : off0 + (oldHeight - rows * unit) / 2;
    WALL.copyH[c] = copyH;
    WALL.offsets[c] = (offset % copyH + copyH) % copyH;
    // 新照片在抽到的那列立即可见。
    if (reveal && col.includes(newest)){
      const center = Math.floor(WALL.offsets[c] / unit + rows / 2) % col.length;
      col.splice(col.indexOf(newest), 1);
      col.splice(center, 0, newest);
    }
    WALL.vels[c] = reuse ? WALL.vels[c] : 0;
    const pseudo = ((c * 0.6180339887 + 0.35) % 1) * 2 - 1;
    WALL.base[c] = reduce ? 0 : 46 * (1 + 0.45 * pseudo) * (c % 2 === 0 ? 1 : -1);
    WALL.starts[c] = -1;
    renderTrack(c);
  });
  /* 重建会把正在放大的那张瓦片一起换掉：浮层与压暗状态跟着收掉，别留一个指着旧节点的 focus */
  WALL.focus = null; WALL.active = null; WALL.hoverCol = -1;
  const fbox = document.getElementById('wfocus');
  if (fbox){ fbox.inert = true; fbox.classList.remove('on','tx'); }
  el.classList.remove('dim');
  el.classList.toggle('on', MODE.wall > 0.02);
}
function fillTile(tile, ph){
  const key = ph && (ph.key || ph.src);
  if (tile.__key === key) { tile.__it = ph; return; }
  tile.__key = key;
  tile.__it = ph;
  tile.replaceChildren();
  tile.className = ph?.txt ? 'tile txt' : 'tile';
  if (!ph) return;
  tile.dataset.i = ph.i ?? ph.id;
  const inner = document.createElement('span');
  inner.className = 'in';
  if (ph.txt){
    inner.appendChild(polaEl(ph, polaGeom(ph, WALL.colW, WALL.unit)));
  } else {
    const img = new Image();
    img.alt = ''; img.decoding = 'sync'; img.draggable = false;
    const preview = ph.thumb || ph.src;
    let tries = 0;
    img.onerror = () => {
      if (++tries > 4) return;
      setTimeout(() => {
        if (img.isConnected) img.src = preview + (preview.includes('?') ? '&' : '?') + 'r=' + tries;
      }, 400 * tries);
    };
    img.src = preview;
    const shade = document.createElement('span');
    shade.className = 'sh';
    inner.append(img, shade);
  }
  tile.appendChild(inner);
}

function renderTrack(c){
  const track = WALL.tracks[c], list = WALL.tileEls[c], col = WALL.items[c];
  const start = Math.floor(WALL.offsets[c] / WALL.unit), prev = WALL.starts[c];
  const n = col.length;
  if (start !== prev){
    // 跨过整行时只把离开的一格移到轨道另一端，反向滚动和首尾衔接同样处理。
    if (prev >= 0 && start === (prev+1) % n){
      const tile = list.shift();
      track.appendChild(tile); list.push(tile);
      fillTile(tile, col[(start + list.length - 1) % n]);
    } else if (prev >= 0 && start === (prev+n-1) % n){
      const tile = list.pop();
      track.prepend(tile); list.unshift(tile);
      fillTile(tile, col[start]);
    } else {
      list.forEach((tile, i) => fillTile(tile, col[(start+i) % n]));
    }
    WALL.starts[c] = start;
  }
  track.style.transform = 'translate3d(0,' + (-(WALL.offsets[c] % WALL.unit)) + 'px,0)';
}

function setWallActive(tile){
  if (tile === WALL.active) return;
  WALL.active = tile;
  const el = document.getElementById('wall');
  if (el) el.querySelectorAll('.tile.on').forEach(t => t.classList.remove('on'));
  if (tile){ tile.classList.add('on'); WALL.hoverCol = +tile.dataset.col; }
  else WALL.hoverCol = -1;
}
/* [v2.11] 瓦片命中**不能靠 elementFromPoint**：Chromium 给 preserve-3d 瓦片的命中区域是碎的
   （实测一张瓦片自己的方框里只有六成点能命中它，其余落到 track / col / plane 上；把瓦片改成
   transform-style:flat 立刻变成整块命中，可那样悬停的 translateZ 浮起就被压平了）。
   所以这里自己算：屏幕点 → 平面局部坐标。链条是
     盒子坐标 →(transform-origin 平移)→ 平面变换 M →(平移到 .stage 坐标)→ perspective 投影 → 屏幕
   平面上的点局部 z 恒为 0，投影后是 x、y 的分式线性变换，交叉相乘就是一个 2×2 线性方程组。 */
function wallPick(px, py){
  const el = document.getElementById('wall');
  const plane = el && el.querySelector('.plane');
  const stage = el && el.querySelector('.stage');
  if (!plane || !stage || !WALL.built || !WALL.tileEls.length) return null;
  const [sx, sy] = toLocal(px, py);                 // CSS 旋转兜底时先把物理坐标换回逻辑坐标
  const scs = getComputedStyle(stage), pcs = getComputedStyle(plane);
  const d = parseFloat(scs.perspective) || 0;
  if (!(d > 0)) return null;
  const [ox, oy] = scs.perspectiveOrigin.split(' ').map(parseFloat);
  const [tox, toy] = pcs.transformOrigin.split(' ').map(parseFloat);
  if (![ox, oy, tox, toy].every(Number.isFinite)) return null;
  /* DOMMatrix 的 m_rc 是"第 r 列第 r 行"（m41 就是平移 x），所以 CSS perspective(d) 的
     那个 -1/d 在 m34；列向量取法也是按列拿：第 1 列 (m11..m14)、第 2 列 (m21..m24)、平移列 (m41..m44)。
     顺序别漏了 transform-origin：盒子坐标 →(−origin)→ 平面矩阵 →(+origin)→ 盒子在 .stage 里的位置。 */
  const A = new DOMMatrix()
    .translate(ox, oy)
    .multiply(new DOMMatrix([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, -1 / d, 0, 0, 0, 1]))
    .translate(-ox, -oy)
    .translate(plane.offsetLeft, plane.offsetTop)
    .translate(tox, toy)
    .multiply(new DOMMatrix(pcs.transform))
    .translate(-tox, -toy);
  const a = [A.m11, A.m12, A.m13, A.m14], b = [A.m21, A.m22, A.m23, A.m24], c = [A.m41, A.m42, A.m43, A.m44];
  const r1x = a[0] - sx * a[3], r1y = b[0] - sx * b[3], r1c = sx * c[3] - c[0];
  const r2x = a[1] - sy * a[3], r2y = b[1] - sy * b[3], r2c = sy * c[3] - c[1];
  const det = r1x * r2y - r1y * r2x;
  if (Math.abs(det) < 1e-9) return null;
  const x = (r1c * r2y - r1y * r2c) / det, y = (r1x * r2c - r1c * r2x) / det;
  const col = Math.floor(x / WALL.colW);
  if (col < 0 || col >= WALL.columns) return null;
  const yt = y + WALL.offsets[col] % WALL.unit;    // 整行位移已经由节点轮换实现
  const idx = Math.floor(yt / WALL.unit);
  const list = WALL.tileEls[col];
  if (!list || idx < 0 || idx >= list.length) return null;
  const h = WALL.gap / 2, tx = x - col * WALL.colW, ty = yt - idx * WALL.unit;
  if (tx < h || tx > WALL.colW - h || ty < h || ty > WALL.unit - h) return null;   // 点在缝里，不算命中
  return list[idx];
}
// 每次页面加载生成一个匿名标记。只在打开卡片、点赞或取消时请求总数。
const showWallLike = (() => {
  const chip = document.getElementById('wall-like');
  const heart = chip.querySelector('input'), count = chip.querySelector('span');
  const token = Array.from(crypto.getRandomValues(new Uint8Array(16)),
    n => n.toString(16).padStart(2, '0')).join('');
  const pending = new Map();
  let current;

  async function sync(state, liked){
    heart.disabled = true;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 10000);
    try {
      const response = await fetch(API + '/submissions/' + state.id + '/likes', {
        method:'POST', headers:{'Content-Type':'application/json'},
        body:JSON.stringify({token, liked}), signal:controller.signal
      });
      if (!response.ok) throw new Error();
      const {data} = await response.json();
      if (!Number.isInteger(data?.count) || typeof data.liked !== 'boolean') throw new Error();
      if (current !== state) return;
      state.liked = heart.checked = data.liked;
      count.textContent = String(data.count);
      chip.title = data.liked ? '取消点赞' : '点赞';
    } catch {
      if (current !== state) return;
      heart.checked = state.liked;
      count.textContent = '重试';
      chip.title = '连接失败，点击重试';
    } finally {
      clearTimeout(timer);
      if (current === state) heart.disabled = false;
    }
  }

  heart.addEventListener('change', () => {
    const state = current;
    const request = sync(state, heart.checked);
    pending.set(state.id, request);
    request.finally(() => pending.delete(state.id));
  });
  return async (parent, item) => {
    const state = current = {id:item.id, liked:false};
    chip.hidden = !state.id;
    if (chip.hidden) return;
    parent.appendChild(chip);
    heart.disabled = true;
    heart.checked = false;
    count.textContent = '…';
    chip.title = '点赞';
    // 迅速关闭再打开同一张时，先等上一笔操作完成。
    if (pending.has(state.id)) await pending.get(state.id);
    if (current === state) await sync(state);
  };
})();

/* [v2.11] 放大 / 收回墙里的某一张：浮层 #wfocus 在右 3/5 里居中展示，墙整体压暗并停漂，
   左边的字完全不动（不走 GL 的 focusPhoto，那条路会把字淡掉）。 */
function wallFocus(tile){
  const box = document.getElementById('wfocus');
  const wallEl = document.getElementById('wall');
  if (!box || !wallEl) return;
  if (!tile){
    if (WALL.focus === null) return;
    WALL.focus = null;
    box.inert = true;
    if (wallDirty) refreshWall();
    box.classList.remove('on'); box.classList.remove('tx'); wallEl.classList.remove('dim');
    return;
  }
  if (tile.classList.contains('txt')){
    /* [v2.86] 文字卡的展开态：同一张纸（同 hash → 同倾斜同贴纸）拉长，全文写进滚动区。
       必须 textContent；另外每次打开把滚动位置归零，别留着上一张读到的地方。 */
    const it = tile.__it; if (!it) return;
    const pola = box.querySelector('.pap .pola');
    const dt = pola && pola.querySelector('.dt'), bd = pola && pola.querySelector('.bd');
    const tp = pola && pola.querySelector('.tp');
    const g = polaGeom(it, Math.min(430, W * 0.84), H * 0.8);
    if (pola){
      pola.style.setProperty('--rot', g.rot + 'deg');
      pola.style.setProperty('--pfs', g.pfs + 'px');
    }
    if (dt) dt.textContent = it.date || '';
    if (bd){ bd.textContent = it.text || ''; bd.scrollTop = 0; }
    WALL.focus = tile;
    box.inert = false;
    showWallLike(pola, it);
    box.classList.add('tx'); box.classList.add('on');
    /* 贴纸按**这块纸真正铺出来的宽度**定位（.pap 的宽度是 min(84%,430px)，从 W 反推不出来），
       所以要等它挂上 .on 之后再量——一次强制回流换一张尺寸对的贴纸。 */
    if (pola && tp){
      tp.style.cssText = tapeCSS(g.h, pola.offsetWidth || Math.min(430, W * 0.84));
    }
    wallEl.classList.add('dim');
    setWallActive(null);
    return;
  }
  const img = tile.querySelector('img'); if (!img) return;
  const item = tile.__it;
  const big = box.querySelector('img');
  if (big){
    const ratio = item.aspect || img.naturalWidth / img.naturalHeight || 1;
    big.style.setProperty('--photo-ar', ratio);
    big.src = img.currentSrc || img.src;
    if (item.thumb && item.src !== item.thumb){
      // 高清图准备好之前保持预览；离开或换卡后忽略旧请求。
      const full = new Image();
      full.onload = () => {
        if (WALL.focus === tile && tile.__it === item) big.src = full.src;
      };
      full.src = item.src;
    }
  }
  WALL.focus = tile;
  box.inert = false;
  showWallLike(big.parentElement, item);
  box.classList.remove('tx');                       // [v2.86] 从文字卡切回照片时要把信纸收掉
  box.classList.add('on'); wallEl.classList.add('dim');
  setWallActive(null);
}
/* [v2.11] 最后一页的点击（墙铺满全屏后，所有点击都落到这里）：
   放大着 → 点字回树、点别处收回；没放大 → 点瓦片放大、点字回树、点空白什么都不做。
   坐标要分两套：elementFromPoint 吃的是**物理**视口坐标，textHit 吃的是页面逻辑坐标
   （CSS 旋转兜底时 body 整体转了 90°，两者正好差一个 toLocal）。 */
function wallTap(px, py){
  if (MODE.stage !== 2) return;                     // 墙只在最后一页出现
  const [lx, ly] = toLocal(px, py);
  const onText = textHit(lx, ly);
  if (WALL.focus){
    /* [v2.31] 手机横屏的放大图是近全屏的、会盖住字：这时点图上任意处只收起。
       否则点在字框内会被当成"点字回树"，一碰大图就闪回树上。 */
    if (onText && !(SPLIT && LAND)){ wallFocus(null); goStage(0); return; }
    wallFocus(null);
    return;
  }
  if (onText){ goStage(0); return; }
  const tile = wallPick(px, py);
  if (tile) wallFocus(tile);
}
(function wireWall(){
  const el = document.getElementById('wall');
  if (!el) return;
  let down = null;
  el.addEventListener('pointerdown', (e) => { down = { x:e.clientX, y:e.clientY, id:e.pointerId }; });
  el.addEventListener('pointerup', (e) => {
    const d = down; down = null;
    if (!d || d.id !== e.pointerId) return;
    if (Math.hypot(e.clientX - d.x, e.clientY - d.y) > 12) return;   // 拖动不算点
    wallTap(e.clientX, e.clientY);
  });
  el.addEventListener('pointercancel', () => { down = null; });
  /* [v2.86] 信纸打开时键盘用户的退路（墙上原本没有 Esc）：只收浮层，不换段。 */
  addEventListener('keydown', (e) => { if (e.key === 'Escape' && WALL.focus) wallFocus(null); });
  el.addEventListener('pointermove', (e) => {
    const [lx, ly] = toLocal(e.clientX, e.clientY);
    const cw = el.clientWidth, ch = el.clientHeight;
    if (cw && ch){
      WALL.tpx = (lx / cw - 0.5) * 1.2;   // [v2.19] 视差收到 ±1.2°：4 列已排满带宽，再大右缘就甩出屏
      WALL.tpy = -(ly / ch - 0.5) * 1.2;
    }
    /* 指针压在字上时不浮瓦片：越界的瓦片只按遮罩里的两三成不透明度飘着，
       一浮起就变成整块不透明的照片盖在字上。 */
    if (WALL.focus || textHit(lx, ly)){ setWallActive(null); return; }
    setWallActive(wallPick(e.clientX, e.clientY));
  });
  el.addEventListener('pointerleave', () => {
    WALL.tpx = 0; WALL.tpy = 0;
    setWallActive(null);
  });
})();
function wallTick(dt){
  if (!WALL.built) return;
  const el = document.getElementById('wall');
  const plane = el && el.querySelector('.plane');
  if (!plane) return;
  const vis = MODE.wall > 0.02;
  /* 视差：阻尼时间常数 0.12s，同源组件；墙退场后慢慢回正 */
  if (vis || Math.abs(WALL.px) + Math.abs(WALL.py) > 0.01){
    const damp = 1 - Math.exp(-dt / 0.12);
    WALL.px += (WALL.tpx - WALL.px) * damp;
    WALL.py += (WALL.tpy - WALL.py) * damp;
    /* [v2.19] 基准倾角从 rotateX 14° / rotateY -12° 收到 2°；1.18 放大与后推 120px 一起去掉——
       列宽已按屏幕带宽精确等分，再放大/转狠一点都会把最右一列甩出屏幕。
       [v2.33] 整面墙再顺时针倾斜 2°（rotate 正角 = 顺时针）：放在 translate 之后、3D 倾角之前，
       这 2° 是屏幕平面内的真实角度，不被 rotateX/Y 的前缩吃掉。命中判定走 wallPick 读
       getComputedStyle 的完整矩阵，这条 rotate 会被 DOMMatrix 一并解析，不用另改。 */
    plane.style.transform = 'translate(-50%,-50%) rotate(' + WALL.tilt + 'deg) ' +
      'rotateX(' + (2 + WALL.py) + 'deg) rotateY(' + (2 + WALL.px) + 'deg)';
  }
  if (!vis) return;
  const hold = !!WALL.focus;                                   // [v2.11] 放大某张时整面墙停漂
  for (let c = 0; c < WALL.tracks.length; c++){
    if (hold) continue;
    const target = WALL.hoverCol === c ? 0 : WALL.base[c];   // 悬停列暂停（源组件 hoveredCol 逻辑）
    const ease = 1 - Math.exp(-dt / (target === 0 ? 0.16 : 0.35));
    WALL.vels[c] += (target - WALL.vels[c]) * ease;
    let next = (WALL.offsets[c] + WALL.vels[c] * dt) % WALL.copyH[c];
    if (next < 0) next += WALL.copyH[c];
    WALL.offsets[c] = next;
    renderTrack(c);
  }
}
