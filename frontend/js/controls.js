"use strict";
/* [v2.54] 重播开场动画：把页面退回"树"这一页的起点，再走一遍首次打开时那套
   "底座盘铺开 → 粒子自下而上螺旋长出 → 绸带与树顶星跟上 → 相机绕树一圈归位"。
   要点是把所有会干扰的状态先清干净（照片放大、照片墙、阶段/相位/机位），
   否则生长动画会叠在星云或文字上。系统开了"减弱动态"就直接落终态，不硬播。 */
function replayIntro(){
  if (!GL || MODE.hold) return;                    // GL 还没起来 / ?morph= 取证模式不参与
  cancelGestures();
  GL.resetIntro();
  wallFocus(null);
  goStage(0);                                      // stage=0、want='tree'
  MODE.phase = 0; MODE.pan = 0; MODE.wall = 0; MODE.ret = null;   // 立刻回到"树"，不走化回过渡
  lastPulse = null;
  document.getElementById('corner').classList.remove('on');       // 祝福语跟着退场，长完再淡回
  if (reduce){ goDirect(); return; }               // §12.4：减弱动画下不硬播
  goGrow();
}
$('#replay').addEventListener('click', (e)=>{
  e.stopPropagation();
  replayIntro();
});

/* ===========================================================================
   [v2.8] 横屏全屏（手机端）：打开仍是竖屏，点「横屏」才切。
   网页不能凭空转屏——标准路径是 全屏 API + screen.orientation.lock('landscape')
   （Android Chrome / 平板可用，真横屏、真全屏）；锁不下来的（iPhone Safari、
   桌面模拟）退到 CSS 旋转兜底：body 顺时针 90°、宽高互换，视觉上同样是横屏铺满。
   =========================================================================== */
const ROT = { on:false, land:false };   // on=旋转兜底生效中；land=按钮发起的横屏会话
const de = document.documentElement;
function rawVW(){ return Math.round((window.visualViewport && visualViewport.width)  || innerWidth); }
function rawVH(){ return Math.round((window.visualViewport && visualViewport.height) || innerHeight); }
function syncRotBtn(){
  const b = $('#rotate'); if (!b) return;
  const back = ROT.on || ROT.land;
  const label = b.querySelector('.rlabel');
  /* [v2.76] 按钮已经改成图标，没有 .rlabel 了；这段保留只为兼容（_不要_退化成 b.textContent，
     否则会把内联的 svg 整个清掉）。状态改用 .land 类表达：图标转 90°。 */
  if (label) label.textContent = back ? '竖屏' : '横屏';
  b.classList.toggle('land', back);
  b.setAttribute('aria-label', back ? '切回竖屏' : '横屏全屏');
  b.title = back ? '切回竖屏' : '横屏全屏';
}
function setLandscape(active){
  ROT.land = active;
  resize(true);
  syncRotBtn();
}
async function goLandscape(){
  const request = de.requestFullscreen || de.webkitRequestFullscreen;
  let fullscreen;
  try{
    if (request && !document.fullscreenElement && !document.webkitFullscreenElement)
      fullscreen = request.call(de, { navigationUI:'hide' });
  }catch(_){}
  // 立即按横屏排版，原生转向完成后由 resize 接管。
  if (!ROT.land) setLandscape(true);
  try{ await fullscreen; }catch(_){}
  if (!ROT.land) return;
  try{
    if (screen.orientation?.lock) await screen.orientation.lock('landscape');
    else screen.lockOrientation?.('landscape');
  }catch(_){}
}
async function goPortrait(){
  setLandscape(false);
  try{ screen.orientation?.unlock?.(); }catch(_){}
  try{
    if (document.fullscreenElement) await document.exitFullscreen();
    else if (document.webkitFullscreenElement) await document.webkitExitFullscreen();
  }catch(_){}
}
let hintScheduled = false;
function scheduleRotateHint(){
  if (hintScheduled) return;
  hintScheduled = true;
  setTimeout(()=>$('#rotateHint').classList.add('on'), 5000);
}
$('#rotate').addEventListener('click', (e)=>{
  e.stopPropagation();
  if (ROT.on || ROT.land) goPortrait(); else goLandscape();
});
// 系统相册可能撤销全屏。保留横屏意图，视口恢复后由 resize 选择原生或 CSS 横屏。
let pickerActive = false, pickerTimer;
function beginPhotoPicker(){
  clearTimeout(pickerTimer);
  pickerActive = ROT.land;
}
function restoreUploadFullscreen(){
  if (ROT.land && !document.fullscreenElement && !document.webkitFullscreenElement) {
    void goLandscape();
  }
}
function finishPhotoPicker(){
  if (!pickerActive) return;
  clearTimeout(pickerTimer);
  if (ROT.land) resize(true);
  pickerTimer = setTimeout(() => { pickerActive = false; }, 800);
}
window.addEventListener('focus', finishPhotoPicker);
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) finishPhotoPicker();
});
// 输入法也可能退出全屏，焦点移到送出按钮时保留横屏选择。
let editingBlessing = false, keyboardTimer;
$('#u-body').addEventListener('focus', () => {
  clearTimeout(keyboardTimer);
  editingBlessing = ROT.land;
});
$('#u-body').addEventListener('blur', () => {
  keyboardTimer = setTimeout(() => { editingBlessing = false; }, 800);
});
function onFullscreenChange(){
  if (!ROT.land || document.fullscreenElement || document.webkitFullscreenElement) return;
  if (editingBlessing) resize();
  else if (pickerActive) resize(true);
  else goPortrait();
}
document.addEventListener('fullscreenchange', onFullscreenChange);
document.addEventListener('webkitfullscreenchange', onFullscreenChange);

/* [v2.10] 液态玻璃按钮：原生移植 React Bits GlassSurface 的 svg 路径 ——
   位移图按按钮实际尺寸现生成：黑底 + 圆角矩形红横渐变/蓝纵渐变（difference 叠出
   边缘的径向位移场），中心再盖一层高斯模糊过的 50% 灰，让中心平静、只有边缘折射；
   位移图喂给三通道 feDisplacementMap（scale -180/-170/-160 拉开色散）再 screen 混合，
   整个 SVG filter 挂到 backdrop-filter。Safari/Firefox 不能把 SVG filter 挂 backdrop，
   留在 CSS 磨砂兜底层（.glass 基础外观）。rotate 按钮宽度随「横屏/竖屏」文案变化，
   用 ResizeObserver 重建位移图。 */
(function glassButtons(){
  const ua = navigator.userAgent;
  const webkit = /AppleWebKit/.test(ua) && !/Chrome|Chromium|Edg\//.test(ua);
  if (webkit || /Firefox\//.test(ua)) return;
  const probe = document.createElement('div');
  probe.style.backdropFilter = 'url(#gf-probe)';
  if (!probe.style.backdropFilter || !CanvasRenderingContext2D.prototype.roundRect) return;
  const P = { scale:-180, offsets:[0, 10, 20], edge:0.07, blur:11, level:50, hold:0.93, displace:0.5, sat:1 };
  const mapFor = (w, h, r) => {
    const edge = Math.min(w, h) * P.edge * 0.5;
    // 由按钮尺寸生成位移场，不依赖内嵌图片或外部文件。
    const canvas = document.createElement('canvas');
    canvas.width = w; canvas.height = h;
    const g = canvas.getContext('2d');
    g.fillStyle = 'black';
    g.fillRect(0, 0, w, h);
    const red = g.createLinearGradient(w, 0, 0, 0);
    red.addColorStop(0, 'transparent'); red.addColorStop(1, 'red');
    const blue = g.createLinearGradient(0, 0, 0, h);
    blue.addColorStop(0, 'transparent'); blue.addColorStop(1, 'blue');
    g.beginPath(); g.roundRect(0, 0, w, h, r);
    g.fillStyle = red; g.fill();
    g.globalCompositeOperation = 'difference';
    g.fillStyle = blue; g.fill();
    g.globalCompositeOperation = 'source-over';
    g.filter = 'blur(' + P.blur + 'px)';
    g.fillStyle = 'hsl(0 0% ' + P.level + '% / ' + P.hold + ')';
    g.beginPath(); g.roundRect(edge, edge, w - edge * 2, h - edge * 2, r); g.fill();
    return canvas.toDataURL();
  };
  const sync = (el) => {
    const w = el.offsetWidth, h = el.offsetHeight;
    const f = document.getElementById(el.dataset.gf);
    if (!w || !h || !f) return;
    const r = parseFloat(getComputedStyle(el).borderTopLeftRadius) || 22;
    const key = w + 'x' + h + 'x' + r;
    if (el.__gk === key) return;
    el.__gk = key;
    f.querySelector('feImage').setAttribute('href', mapFor(w, h, r));
    f.querySelectorAll('feDisplacementMap').forEach((m, i) => m.setAttribute('scale', P.scale + P.offsets[i]));
    const soft = f.querySelector('feGaussianBlur');
    if (soft) soft.setAttribute('stdDeviation', P.displace);
  };
  /* ResizeObserver 合帧：软键盘弹起 / 地址栏收放 / 换档会让它连发一串事件，攒进同一帧只重建一次。
     也只是省工，不改变任何显示。 */
  const pend = new Set();
  let roRaf = 0;
  const ro = new ResizeObserver((list) => {
    for (const e of list) pend.add(e.target);
    if (roRaf) return;
    roRaf = requestAnimationFrame(() => {
      roRaf = 0;
      const batch = Array.from(pend); pend.clear();
      batch.forEach(sync);
    });
  });
  document.querySelectorAll('.glass[data-gf]').forEach((el) => {
    el.classList.add('glive');
    el.style.backdropFilter = 'url(#' + el.dataset.gf + ') saturate(' + P.sat + ')';
    sync(el);
    ro.observe(el);
  });
  /* [v2.85] 露给上传弹窗：弹窗里的表单切换会改高度（300px ↔ 带预览），
     ResizeObserver 也会自己补一次，这里只是让它能在动画开始前立刻重建。 */
  window.glassSync = sync;
})();

/* ===========================================================================
   [v2.86] SplitText —— React Bits 那个组件的纯 vanilla 移植，**只取出场那一段**。
   组件本体依赖 React + gsap + @gsap/react，这个页面是零依赖单文件，所以只把它真正在做的
   事搬过来，参数照用户给的那份用法示例：
     splitType=chars、effect=rise（from {opacity:0,y:40} → to {opacity:1,y:0}）、
     duration=1.25s、delay=50ms/字、staggerFrom=start、trigger=view（这里是"弹窗打开时"）。
   power3.out ≈ cubic-bezier(.215,.61,.355,1)。
   组件里的 hoverEffect=lift（指针靠近把字托起的弹簧，还要每帧 rAF）**没有搬**：
   用户 2026-12-10 说"只要出场动画，出场动画结束之后不要有鼠标悬浮的动画效果"。
   于是这里只剩一次 CSS 过渡，落定后连 will-change 也一起清掉，页面上没有常驻的动画循环。
   prefers-reduced-motion：直接给终态，不演（§12.4）。
   [2026-12-11] 挂载点从菜单两行文案换成表单标题 #u-title（菜单只剩图标了），所以多了 setText()。
   =========================================================================== */
const SplitText = (function(){
  const DUR = 1.25, STAG = 0.05, EASE = 'cubic-bezier(.215,.61,.355,1)';

  function chars(b){
    if (b.__chars) return b.__chars;
    const txt = b.textContent, out = [];
    b.textContent = '';
    for (const ch of Array.from(txt)){
      const el = document.createElement('span');
      el.className = 'sc';
      el.textContent = ch === ' ' ? String.fromCharCode(160) : ch;
      b.appendChild(el); out.push(el);
    }
    b.__chars = out;
    return out;
  }

  function reveal(b){
    const cs = chars(b);
    if (reduce){
      cs.forEach(el => { el.style.transition = 'none'; el.style.opacity = ''; el.style.transform = ''; });
      return;
    }
    cs.forEach(el => { el.style.transition = 'none'; el.style.opacity = '0'; el.style.transform = 'translateY(40px)'; });
    void b.offsetWidth;                       // 不强制回流，from/to 会被合并成一次，等于没动画
    cs.forEach((el, i) => {
      const d = (i * STAG).toFixed(2) + 's';
      el.style.transition = 'opacity ' + DUR + 's ' + EASE + ' ' + d + ', transform ' + DUR + 's ' + EASE + ' ' + d;
      el.style.opacity = '1';
      el.style.transform = 'translateY(0)';
    });
    clearTimeout(b.__t);
    b.__t = setTimeout(() => cs.forEach(el => { el.style.transition = ''; el.style.willChange = 'auto'; }),
                       (DUR + cs.length * STAG) * 1000 + 120);
  }

  /* 文案会变动的元素（现在是表单标题）必须走这里换字：直接赋 textContent 会把拆好的
     .sc span 全部冲掉，而 __chars 仍指着那批已离开文档的旧节点 —— 下一次 reveal 就会
     演在一堆空气上，新文字反而瞬间出现。顺手把缓存作废，让 chars() 重新拆。
     同一句话不重拆：重拆 = 那一行字会先跳一下。 */
  function setText(b, txt){
    if (b.__chars && b.textContent === txt) return b;
    b.textContent = txt;
    b.__chars = null;
    return b;
  }

  return { reveal, setText };
})();
