"use strict";
/* [v2.11] 三段式：0 = 树，1 = 星云照片海 + 居中字，2 = 字靠左 + 照片墙（[v2.14] 手机竖屏只有前两段）。
   每次换段都把"上一段留下的放大照片"清掉——不然会带着一张放大的照片进下一段。 */
function goStage(n){
  MODE.stage = n;
  MODE.want = n > 0 ? 'text' : 'tree';                  // 旧字段留给 __dbg 与老脚本
  prepareText(); preparePhotos();
  if (GL) GL.focusPhoto(-1);
  wallFocus(null);
  syncNextHint();
}
/* 第二页右缘那个一闪一闪的玻璃箭头：只挂/摘 .on，"要不要露出来"由 CSS 的 html.landsc 决定。
   goStage 与 resize 两处都要调 —— 转屏时 MODE.stage 不变，光靠 goStage 会漏。
   刚挂上 .on 就立刻 glassSync 一次，而且**同步的是里面那块玻璃**（.glass[data-gf]，不是按钮外壳）：
   隐藏时量出来是 0，位移图建不出来；ResizeObserver 也能补，但晚一帧，
   露出来的那一下会先看见一块没有折射的磨砂。 */
function syncNextHint(){
  const nh = document.getElementById('nextHint');
  if (!nh) return;
  const on = MODE.stage === 1;
  nh.classList.toggle('on', on);
  if (on && window.glassSync) { const g = nh.querySelector('.glass[data-gf]'); if (g) window.glassSync(g); }
}
document.addEventListener('click', (e) => {
  const nh = e.target && e.target.closest && e.target.closest('#nextHint');
  if (!nh) return;
  e.stopPropagation();
  goStage(2);                       // 和"在照片海里点空白"走的是同一个入口
}, {capture:true});
/* [v2.11] "点到字了吗"：字块的屏幕框（css px）外扩一圈。字还没拼出来（phase 太低）时不算数，
   否则刚进最后一页、在字还没成形的地方点一下就被送回树。 */
function textHit(x, y){
  /* [v2.14] 手机竖屏的最后一页就是第二页（没有墙），"点字回树"在那一页同样算数 */
  const last = MODE.stage === 2 || (MODE.stage === 1 && SPLIT && !LAND);
  if (!last || MODE.phase < 0.62) return false;
  if (!GL || !GL.screenOfText) return false;
  const t = GL.screenOfText(); if (!t) return false;
  const pad = Math.max(16, (t.b - t.t) * 0.10);
  return x >= t.l - pad && x <= t.r + pad && y >= t.t - pad && y <= t.b + pad;
}

function onTap(cx, cy){
  /* [v2.1] 优先级：放大着的照片先收回去 → 星云里点照片放大 → 换段。
     顺序不能换：照片在字的前面，先判照片才不会"点照片却把整段收回"。
     [v2.11] 换段规则：树 → 点中树才进照片海；照片海 → 点空白进最后一页；
     最后一页 → 只有点字才回树（点照片是放大，点空白什么都不做）。
     [v2.14] 手机竖屏例外：整屏都是照片海，照片优先会让"点字回树"永远点不到，
     所以竖屏第二页先判字；且竖屏没有第三页，点空白就留在照片海。 */
  if (GL && GL.focus >= 0){ GL.focusPhoto(-1); lastPulse = { photo:'unfocus' }; return; }
  const portPhone = SPLIT && !LAND;
  if (portPhone && MODE.stage === 1 && MODE.gl > 0.5 && textHit(cx, cy)){
    goStage(0); lastPulse = { text:'home' }; return;
  }
  if (GL && MODE.stage > 0 && MODE.gl > 0.5){
    const i = GL.pickPhoto(cx / (W || 1), cy / (H || 1));
    if (i >= 0){ GL.focusPhoto(i); lastPulse = { photo:i }; return; }
  }
  if (MODE.stage === 1){ if (!portPhone) goStage(2); return; }
  if (MODE.stage === 2){ if (textHit(cx, cy)) goStage(0); return; }
  if (GL && GL.pulse){                                  // 命中与否由 GL 侧射线求交决定（§4.4）
    const hit = GL.pulse(cx / (W||1), cy / (H||1));   // 先给指尖一记涟漪，再决定要不要炸开
    lastPulse = { gl:1, hit:!!hit, x:Math.round(cx), y:Math.round(cy) };
    if (hit) goStage(1);                             // 只有真点到树才炸开；点夜空仍然毫无反应（§7-⑨）
  }
}

/* ---------- 输入层：Pointer Events 优先，touch / mouse 兜底 ----------
   为什么两套都挂：某些内核（老 X5、部分 webview、以及被省电/无障碍策略干预的页面）会把
   pointer 事件整条吞掉——轨道逻辑没错，但事件根本没进来，表现就是"树转不动"。
   规则很简单：**pointer 一开张就记 pointerWorks，touch/mouse 只在它没开张时出力**。
   同一次手势里 Chromium 的顺序是 pointerdown→touchstart、pointerdown→mousedown，
   pointer 先到，所以两条路不会双触发；而老内核里 pointer 一直不来，兜底自动接管。
   另外 chain 开场期间**不再拦拖拽**：v2.0 的主交互就是拖树，没道理被开场动画挡住。 */
let pointerWorks = false;
const IN = { pointer:0, touch:0, mouse:0 };      // __dbg.in：哪条路真的收到过事件
/* [v2.85] 命中区加 #topbar（#upl 与 #upanel 都在它里面，一条覆盖全盖）。
   规则不变：落在玻璃控件里的指针绝不进轨道——否则点一下上传键会把树转走。 */
const isUI = (t)=> !!(t && t.closest && t.closest('#topbar, #dock, #wall, #wfocus, #nextHint'));

/* [v2.8] CSS 旋转兜底时把视口坐标换回页面逻辑坐标（body 顺时针 90°，见上方 rotl CSS）：
   逻辑 x 轴 = 物理 y 轴向下，逻辑 y 轴 = 物理 x 轴向左 → (x,y) → (y, VW−x)。 */
function toLocal(x, y){
  if (!ROT.on) return [x, y];
  return [y, rawVW() - x];
}
function iDown(id, x, y, touch){
  [x, y] = toLocal(x, y);
  ptr.set(id, { x0:x, y0:y, x, y, disp:0, tm:performance.now(), touch });
  if (GL && GL.setDragging) GL.setDragging(ptr.size);
  if (ptr.size === 2){                            // 第二指落下：记下捏合基准距离
    const [a,b2] = [...ptr.values()]; pinchBase = Math.hypot(a.x-b2.x, a.y-b2.y);
    a.disp = b2.disp = Infinity;
  }
}
function iMove(id, x, y){
  [x, y] = toLocal(x, y);
  const p = ptr.get(id); if (!p) return;
  const dx = x - p.x, dy = y - p.y;
  p.x = x; p.y = y;
  // 拖回起点时仍应视为拖动，避免松手误触进入照片海。
  p.disp = Math.max(p.disp, Math.hypot(x - p.x0, y - p.y0));
  if (ptr.size >= 2){                             // 双指 = 缩放，这一帧不转树（源项目也分开）
    const [a,b2] = [...ptr.values()];
    const d = Math.hypot(a.x-b2.x, a.y-b2.y);
    if (pinchBase) onZoom(pinchBase - d, 'pinch');
    pinchBase = d;
    return;
  }
  if (OB.drag !== false) onDrag(dx, dy, p.touch);
}
function iUp(id, x, y, isTap){
  [x, y] = toLocal(x, y);
  const p = ptr.get(id); if (!p) return;
  ptr.delete(id);
  if (GL && GL.setDragging) GL.setDragging(ptr.size);
  if (ptr.size < 2) pinchBase = 0;
  // tap 判据照抄源项目：位移 <7px 且 时长 <320ms（:893/:915）——拖动途中松手绝不该炸
  if (isTap && p.disp < 7 && performance.now() - p.tm < 320) onTap(x, y);
}


// 切应用、锁屏或窗口失焦可能收不到抬手事件。清理时不能触发点树。
function cancelGestures(){
  ptr.clear();
  pinchBase = 0;
  GL?.setDragging(0);
}
addEventListener('blur', cancelGestures);
addEventListener('pagehide', cancelGestures);
document.addEventListener('visibilitychange', () => {
  if (document.hidden) cancelGestures();
});

if (window.PointerEvent && Q0('noptr') === null){   // ?noptr=1 模拟吞掉 pointer 事件的内核
  addEventListener('pointerdown', (e)=>{
    if (isUI(e.target)) return;
    pointerWorks = true; IN.pointer++;
    iDown(e.pointerId, e.clientX, e.clientY, e.pointerType !== 'mouse');
  }, true);
  addEventListener('pointermove', (e)=>{
    if (!pointerWorks) return; IN.pointer++;
    iMove(e.pointerId, e.clientX, e.clientY);
  }, true);
  addEventListener('pointerup',     (e)=>{ if (pointerWorks) iUp(e.pointerId, e.clientX, e.clientY, true); }, true);
  addEventListener('pointercancel', (e)=>{ if (pointerWorks) iUp(e.pointerId, e.clientX, e.clientY, false); }, true);
}

addEventListener('touchstart', (e)=>{
  /* [v2.85] 同 pointerdown：落在玻璃控件里的一律不进气泡轨道 */
  if (pointerWorks || isUI(e.target)) return; IN.touch++;
  for (const t of e.changedTouches) iDown(t.identifier, t.clientX, t.clientY, true);
}, { passive:true, capture:true });
addEventListener('touchmove', (e)=>{
  if (pointerWorks) return; IN.touch++;
  for (const t of e.changedTouches) iMove(t.identifier, t.clientX, t.clientY);
}, { passive:true, capture:true });
addEventListener('touchend', (e)=>{
  if (pointerWorks) return; IN.touch++;
  for (const t of e.changedTouches) iUp(t.identifier, t.clientX, t.clientY, true);
}, { passive:true, capture:true });
addEventListener('touchcancel', (e)=>{
  if (pointerWorks) return;
  for (const t of e.changedTouches) iUp(t.identifier, 0, 0, false);
}, { passive:true, capture:true });

addEventListener('mousedown', (e)=>{
  if (pointerWorks || e.button !== 0 || isUI(e.target)) return; IN.mouse++;
  iDown('m', e.clientX, e.clientY, false);
}, true);
addEventListener('mousemove', (e)=>{
  if (pointerWorks || !ptr.has('m')) return; IN.mouse++;
  iMove('m', e.clientX, e.clientY);
}, true);
addEventListener('mouseup', (e)=>{
  if (pointerWorks || !ptr.has('m')) return; IN.mouse++;
  iUp('m', e.clientX, e.clientY, true);
}, true);

/* 滚轮：既要 preventDefault（页面一格都不许动）又得保持音频解锁那条 passive 监听——
   两件事分开挂，合成一条就会为了 preventDefault 改成 passive:false 而破 §9.1 的手势同步栈。
   老内核没有 wheel 的用 tap 缩放不了不影响主功能，先不叠 mousewheel 那套古董 API。 */
addEventListener('wheel', (e)=>{
  if (OB.zoom === false) return;
  e.preventDefault();
  onZoom(e.deltaY, 'wheel');
}, { passive:false });
