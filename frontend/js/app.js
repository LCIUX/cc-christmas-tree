"use strict";
/* ===========================================================================
   页面侧的引擎（§2/§6/§13）：单 rAF + 时间插值 + 一条 GL 渲染路径。
   配色常量 COL 以前是给 2D 精灵表用的（星野/雪/树/拼字），随 2D 兜底一起删了——
   树、星云、丝带的颜色现在只在 assets/tree-gl.js 的调色板里。
   =========================================================================== */
const $ = selector => document.querySelector(selector);
const X = window.XMAS || {};
const Q = new URLSearchParams(location.search);   // 调试参数：?mode=&morph=&split=&gldebug=&noptr=
const API = (Q.get('api') || X.apiBase || '/api').replace(/\/+$/, '');
const reduce = matchMedia('(prefers-reduced-motion:reduce)').matches && X.enable?.reducedMotion !== 'force';

/* 2D 拼字的三档（GRADE/GD）随兜底一起删了：散字现在只由 GL 运行时采样，
   粗细/密度看 content.js 的 morph.step / morph.charPx / letterFit() 里的 budget。 */

/* ---------- 尺寸与 DPR（§6：DPR 锁 2） ---------- */
const cv = document.getElementById('sky'), ctx = cv.getContext('2d');
let W=0,H=0,DPR=1;
/* KB = 软键盘正开着。为真时 resize() 直接不进（见下面的 kbCheck）：
   安卓上键盘弹起会把 visualViewport.height 削掉一截，我们的 vv resize 监听于是把整幅画面按
   "矮了一个键盘"重算——树、星野、排版全被往上顶，这正是用户报的现象。 */
var KB = false;
function resize(force){
  if (KB && !force) return;   // 键盘期间冻结；force 只给"屏幕真的转了"这类必须重算的场合
  const sp0 = SPLIT; SPLIT = detectSplit();      // [v2.5] 分栏判定跟着设备状态走（TDZ：SPLIT 是下面的 let，第一次 resize 在 1400 行之后才跑）
  if (sp0 !== SPLIT && Q0('gldebug') !== null && console.warn) console.warn('[tingting] 分栏开关变了：' + sp0 + ' → ' + SPLIT);
  DPR = Math.min(2, window.devicePixelRatio||1);
  /* v2.0：不滚动了，高度必须由 visualViewport 量——iOS 微信地址栏收放时 innerHeight 会滞后，
     而 100vh 更是把"键盘/工具栏"那一段算进去，导致底部引导语被顶到横条下面。 */
  const vv = window.visualViewport;
  const w0 = Math.max(1, Math.round((vv && vv.width)  || window.innerWidth));
  const h0 = Math.max(1, Math.round((vv && vv.height) || window.innerHeight));
  /* [v2.8] CSS 旋转兜底只在"物理视口还是竖的"时成立：真机转成横的后自动退场，
     让媒体查询/原生横屏排版接管。 */
  if (ROT.on && w0 > h0){ ROT.on = false; de.classList.remove('rotl'); syncRotBtn(); }
  if (ROT.on){ document.body.style.width = h0+'px'; document.body.style.height = w0+'px'; }
  else { document.body.style.width = ''; document.body.style.height = ''; }
  W = ROT.on ? h0 : w0;
  H = ROT.on ? w0 : h0;
  /* [v2.31] 横屏放大图的尺寸上限（逻辑 px）：上限不能用 vw/vh（旋转兜底时是物理竖屏口径）。
     [v2.32] 容器 left:34% 只占右侧墙区，宽上限按剩余 66% 的 94%（≈0.62W）；高留 56px 给字幕。 */
  const wfL = Math.round(W * 0.34);
  document.documentElement.style.setProperty('--wf-maxw', Math.round((W - wfL) * 0.94) + 'px');
  document.documentElement.style.setProperty('--wf-maxh', Math.max(120, Math.round(H - 56)) + 'px');
  document.documentElement.classList.toggle('touch', SPLIT);   // [v2.8] 手机端才显示横屏按钮
  cv.width = Math.round(W*DPR); cv.height = Math.round(H*DPR);
  ctx.setTransform(DPR,0,0,DPR,0,0);
  layout();
  if (GL) { GL.setViewport(W, H); GL.resize(); const p = SPLIT ? SPLITP() : null;
            GL.setFocusBox(p ? p.box[0] : 0.92, p ? p.box[1] : 0.70); }
  /* [v2.9] 窗口尺寸变了：照片墙的列宽/张数是按旧墙算的，漂超过 60px 就重建（墙宽 = 横向带宽） */
  if (WALL.built && (Math.abs((WALL_BAND.r - WALL_BAND.l) * W - WALL.wallW) > 2 ||
                     Math.abs(H - WALL.wallH) > 16)) wallBuild(true);
}

/* ===========================================================================
   [2026-12-11] 软键盘不该把画面顶起来（用户："手机竖屏时点聊天按钮弹出键盘，键盘会把整个页面
   往上顶，能不能优化一下，别顶画面"）。

   两件事叠在一起才造成那个现象：
     ① 我们的 `resize()` 用 visualViewport 量高（v2.0 起，为了跟住 iOS 微信地址栏），
        键盘一弹起 `visualViewport.height` 少掉一大截 → 画布尺寸、相机视口、照片墙全按
        "屏幕矮了 300px"重算 → 整幅场景被压缩并往上挪；
     ② 更狠的是**微信/部分安卓 webview 会把 layout viewport 一起缩掉**：`html/body` 是
        `position:fixed;inset:0;height:100%`，视口一变矮，这些层连 `vh` 单位的排版
        （#corner 的 13vh、当年 #u-shot img 的 58vh）全跟着缩——就算 JS 不动，画面也已经被顶起来了；
     ③ Chrome 为了露出光标还会去滚 layout viewport。

   所以这次是**三层一起堵**：
     A) `<meta viewport>` 加 `interactive-widget=resizes-visual` —— 现代 Chromium 的正解：
        键盘只缩 visual viewport，layout viewport 与 vh 单位**完全不动**，② 直接消失。
     B) **聚焦即冻结**（不再等"矮过 120px"才判定）：键盘是边动画边发 resize 的，
        上一版卡在阈值上，第一批中间态（只矮几十 px）已经偷偷把画布重算了一遍，
        等真的判定成立时画面已经跳过了——这就是他"还是有"的原因。
     C) `html.kb` 期间用 JS 记下的完整高度 `--kbh` 把 `body/#gl/#sky/#wall` 顶回原高，
        多出来的一段被键盘自己盖住；A 不管用的老 webview 靠这条兜住。
   判定仍写得保守：只在触屏上、焦点必须在 textarea/文本 input（file 与按钮不算）。
   **第二版（同日，用户："页面还是会震荡一下才恢复原状"）修的是判定自己造成的两次抖**：
     D) 「宽度一变就当转屏」太敏感。键盘动画期间视口读数会抖 1px（自动放大、工具栏、
        滚动条都会），一次抖动就 `resize(true)` 把整幅场景按"矮了 300px"重排，还把 `kbH`
        一起写成矮值 → 画面跳一下、要等键盘收起才回得来。现在"转屏"必须**方向断点真翻了
        并且宽度换了一个量级**（>60px），只满足一条都不算。
     E) 解冻太早。focusout 一到就 `resize()`，而那时键盘还在往下滑，每一个过渡高度都重排
        一次 → 收起方向同样抖。现在"焦点已离开但视口还没回到满高"= **继续冻着**
        （1200ms 防呆上限，免得某些机型读数卡在矮值上把页面永久冻死），
        回到 `kbH±2` 才解冻，且只补算那一次。
   再加上 CSS 侧那批 `vh`/`dvh` 也按 `--kbh` 钉住（见上面 `html.kb` 那一段），以及
   `overflow:clip` 让文档变成**不可滚**的容器——浏览器为露光标去滚一下、我们再把它拽回 0，
   那一滚一回本身就是一种震荡，从根上取消比事后抹平更好。
   这不是"自动降档"（那条他反对过）：画面内容一个都没减，只是不在键盘期间重算尺寸。
   取证：DevTools 里看 `html.kb` 与 `--kbh`；逐帧脚本 `outputs/verify_shake.py`。
   =========================================================================== */
let kbH = 0, kbW = 0, kbLand = null, kbHold = 0;
function kbEditable(){
  const a = document.activeElement;
  if (!a) return false;
  if (a.tagName === 'TEXTAREA') return true;
  if (a.tagName !== 'INPUT') return false;
  return !/^(file|button|checkbox|radio|submit|image|hidden|range|color)$/i.test(a.type || 'text');
}
/* 顶回去的那点滚动抹平。overflow:clip 之后正常机型已经滚不动了，这条是给老 webview 的保险。 */
function kbClamp(){
  if (!KB) return;
  const se = document.scrollingElement || document.documentElement;
  if (window.scrollY || window.scrollX) window.scrollTo(0, 0);
  if (se && (se.scrollTop || se.scrollLeft)){ se.scrollTop = 0; se.scrollLeft = 0; }
}
function kbCheck(){
  if (!(matchMedia && matchMedia('(pointer:coarse)').matches)) return;   // 桌面完全不介入
  const h = rawVH(), w = rawVW();
  const land = !!(matchMedia && matchMedia('(orientation:landscape)').matches);
  const first = !kbW;
  const turned = !first && land !== kbLand && Math.abs(w - kbW) > 60;   // D) 两条都满足才算转屏
  if (first){ kbW = w; kbH = h; }                    // 第一次只是记账，不算"转了"
  else if (!KB){ kbW = w; if (h > kbH) kbH = h; }     // 键盘期间一个读数都不许改基线
  let want = kbEditable();                           // ← 聚焦即冻结（B 条）
  if (KB && !want && h < kbH - 2){                   // E) 粘住收起动画
    if (!kbHold) kbHold = Date.now();
    if (Date.now() - kbHold < 1200) want = true;
  }
  if (KB && turned){                                 // 键盘期间真转屏：以真实尺寸重来一次
    KB = false; kbHold = 0; kbW = w; kbH = h; kbLand = land;
    document.documentElement.classList.remove('kb');
    document.documentElement.style.removeProperty('--kbh');
    resize(true);
    return;
  }
  kbLand = land;
  if (want !== KB){
    KB = want;
    const root = document.documentElement;
    root.classList.toggle('kb', KB);
    if (KB){ kbH = Math.max(kbH, h); root.style.setProperty('--kbh', kbH + 'px'); }
    else { kbHold = 0; root.style.removeProperty('--kbh'); resize(); }
    return;
  }
  if (KB) kbClamp();
}
addEventListener('focusin', kbCheck);
addEventListener('focusout', () => setTimeout(kbCheck, 160));  // 等键盘开始收起再判，免得早跑一步又冻住
addEventListener('scroll', kbClamp, {passive:true});




/* ---------- 场景几何（§6.2 定标） ---------- */
let G = {};
/* [v2.5] 分栏的开关只看一件事：**这是不是手机**。不量分辨率、不量短边，
   因为"手机"这件事由输入设备说了算（触摸屏 = coarse pointer），桌面有真鼠标就是桌面。
   横过来还是竖着，只决定用哪一组**参数**，不决定要不要分栏。
   调试：?split=1 强制开、?split=0 强制关（在桌面上也能看分栏效果）。 */
function detectSplit(){
  let v = null;
  if (Q0('split') !== null) v = Q.get('split') !== '0';
  else {
    try {
      const mq = q => !!(window.matchMedia && matchMedia(q).matches);
      v = mq('(pointer: coarse)') || (!mq('(hover: hover)') && !mq('(pointer: fine)'))
          || /Mobi|Android|iPhone|iPad|iPod|HarmonyOS|Windows Phone/i.test(navigator.userAgent || '');
    } catch (e) { v = false; }
  }
  return !!v;
}
/* 是"每重量一次尺寸就重判一次"，不是启动时判一次就锁死：
   DevTools 里开/关设备模拟、手机转屏、微信里地址栏收起，都会触发 resize，
   这时候 UA 和 pointer 已经变了，锁死的话就要用户强刷才能看到分栏版。 */
let SPLIT = detectSplit();
let LAND = false;                       // 只是"当前是横着拿"的开关，用来选参数
const SPLIT_P = {
  /* dolly=机位横移(半屏宽比例) ppan=放大照片的横向位置(就是 NDC 偏移，和 cx 同一套：0.72 屏宽 → 0.44)
     box=照片盒子[宽,高]比例 cx/cy=照片中心 fx=文字缩小到多少（横屏本来就装得下，不用缩）。
     竖屏这一档是 390x844 实测出来的：字右边到卡片左边留 25px、卡片右边离屏边留 8px，
     手机圆角/状态栏不会啃到照片；cy 取 0.50 是因为 GL 那边的放大照片就在正中，
     交接（2D 高清层淡入）时两层必须压在同一块地方，不然会看见一圈鬼影。 */
  /* [v2.46] 三条一起调（用户：文本再左一点、图片放大一点、图片和下面日期重叠）：
     ① dolly 0.38 → 0.44：文本再左移 0.06 半屏宽；
     ② box 0.44×0.78 → 0.47×0.86、cx 0.71 → 0.735、cy 0.47 → 0.45：照片整体放大一档，
        同时中心右移，左缘**不会**因为变大而反压到字上；
     ③ 日期改到卡片下方 H*0.016 处用 top 基线画（见 drawFocusOverlay），不再压住卡片底边。
     只动横屏分栏这一档，桌面与竖屏不受影响。 */
  land: { dolly: 0.44, ppan: 0.44, box: [0.47, 0.86], cx: 0.68, cy: 0.45, fx: 1.00 },
  port: { dolly: 0.46, ppan: 0.44, box: [0.48, 0.72], cx: 0.72, cy: 0.50, fx: 0.50 }
};
function SPLITP(){ return SPLIT_P[LAND ? 'land' : 'port']; }   // 别叫 SP：那个名字早被精灵表占了（撞过一次花括号事故）
function layout(){
  LAND = W > H * 1.15;
  document.documentElement.classList.toggle('landsc', SPLIT && LAND);   // [v2.17] 手机横屏：墙内放大图放宽用
  syncNextHint();                                                       // 转屏也要重算右缘那个提示该不该露出来
  if (MODE.ready) applyText();              // [v2.16] 视口变了信要重排（worldWidth 按屏宽反算）
  /* §12.5：桌面横屏**不做独立排版**，而是收出一个竖屏比例的"版心"SW，
     所有横向尺寸都按 SW 算（手机上 SW === W，等于不影响竖屏）。 */
  const SW = Math.min(W, H * 0.58);
  G.SW = SW;
  /* §6.2 定标 + v1.6 修正：参考片里树的宽高比≈0.83（21%×43% 是在 16:9 画面上量的），
     我之前把它当"占屏宽 30%、占屏高 52%"直接用，竖屏上得到 0.27 的尖塔——太瘦。
     这里按"矮胖一点、但不撑破竖屏"取中：宽 = SW 的 46%，高 = H 的 46%。 */
  /* 2D 那套树/尘盘/拼字几何（treeW、treeH、treeTop、dustRx、word、star）随兜底删掉了：
     树现在只活在世界坐标 + 相机里，尺寸由 assets/tree-gl.js 定，页面不再自己算一遍。
     SW 留着——它是"版心"，分栏判定和 __dbg 都读。 */
  G.SW = SW;
}

/* ---------- 这里原来是一整段 2D 场景（2026-12-10 删除） ----------
   buildStars/drawStars、buildDust/drawDust、buildTree/drawTree/topper、buildSnow/drawSnow、
   sampleWord/wordCenter、SLEIGH_FILL/outlineTargets、对象池 P 与弹簧——
   全是"没有 WebGL 就页面自绘一棵螺旋树 + 用粒子拼字"那套兜底的零件。
   如今树、金色底座盘、星云照片、散字只有一条实现：assets/tree-gl.js 的 WebGL2 运行时。
   要看旧实现：git show 7069cf9:frontend/index.html

/* 手写标题字体是否就绪。以前它决定"拼字用真字体还是系统字体采样点阵"，
   现在采样全在运行时里做（applyText → GL.setText），这里只剩一件事：
   让 loadFonts() 知道字体到没到，好决定什么时候放行开场。 */
let wordFontReady = false;

/* ===========================================================================
   状态机（§4.1）
   2026-12-10：chain 开场（散星→雪橇→树→拼字，靠 SM.targets + 弹簧把粒子拉成字和雪橇轮廓）
   整块删除——它是纯 2D 的东西，而默认开场早就是 grow。SM 现在只记"开场演到哪一步"，
   glTick 把它翻成 uniform。
   =========================================================================== */
const SM = { state:'idle', stageStart:0 };      // idle → grow → ready

/* 直接落到终态：树已经长好，不播任何开场动画。 */
function goDirect(){
  SM.state = 'ready'; SM.stageStart = performance.now();
  document.getElementById('corner').classList.add('on');
}
/* ---------- 开场：树自底向上螺旋生长，同时相机绕树转一整圈后落回定标机位 ----------
   生长本身是着色器里现成的那套（u_intro：底座盘先铺开 → 粒子按高度自下而上显现并带螺旋
   → 绸带同一条前沿 → 树顶星最后亮），这里只负责把进度按时间推过去，外加相机偏航。
   偏航只加在取景上（setIntroYaw），不进 yaw/targetYaw，所以拖拽、自转和 §6.2 的终态机位都不受影响。 */
const GROW_MS = (X.intro?.growMs) || 4200;
const GROW_TURNS = (X.intro?.growTurns != null ? X.intro.growTurns : 1);
const GROW_SWEEP = Math.PI * 2 * GROW_TURNS;
let growP = 1;                          // 生长进度：1 = 已经长完
const sstep = (a, b, x) => { const t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
const growYaw = () => -GROW_SWEEP * (1 - sstep(0, 1, growP));     // 相机从 -SWEEP 转到 0，与松手自转同向
function goGrow(){
  SM.state = 'grow'; SM.stageStart = performance.now(); growP = 0;
}
function finishGrow(now){
  SM.state = 'ready'; SM.stageStart = now || performance.now(); growP = 1;
  if (GL) { GL.setIntro(1); if (GL.setIntroYaw) GL.setIntroYaw(0); }
  document.getElementById('corner').classList.add('on');
}
function growTick(now){
  if (SM.state !== 'grow') { growP = 1; return; }
  growP = Math.min(1, (now - SM.stageStart) / GROW_MS);
  if (growP >= 1) finishGrow(now);
}


/* ===========================================================================
   渲染
   2D 那一路（drawStars/drawDust/drawTree/drawSnow/drawPool/spring + degrade 降级计数）
   已随兜底删除；#sky 上现在只画"放大照片的高清层"（drawFocusOverlay）。
   =========================================================================== */
let last = performance.now(), fps = 60, acc=0, frames=0, dtMax=0, dbgAt=0;
/* ---------- 主循环（§13：单 rAF、时间插值、后台暂停） ---------- */
let running = true, overlayDrawn = false;
let rafId = 0, rafTag = 0;   // 在飞的回调 id + 链号（防止切标签页回来出现两条 rAF 链）
function Q0(k){ try { return new URLSearchParams(location.search).get(k); } catch(_) { return null; } }
/* 默认 **grow**：打开时树自底向上螺旋生长、相机同时绕树转一圈（约 4.2s）后落回定标机位。
   direct = 一打开就是终态（?mode=direct）。旧的 chain 开场是 2D 粒子链，随兜底一起删了。 */
const INTRO_MODE = String(Q0('mode') || X.intro?.mode || 'grow').toLowerCase() === 'direct' ? 'direct' : 'grow';

/* -------------------------------------------------------------------------
   v1.8 WebGL 星河树（refs/galaxy-christmas-tree 移植，见 assets/tree-gl.js）
   2026-12-10 改掉两条老规矩：
   ① **没有 2D 兜底了**。以前上不了 GL 就退回页面自绘的螺旋树/伪轨道/2D 照片，
      那套六百多行的东西整块删除。现在拿不到 WebGL2 就是"这页画不出东西"，
      与其给一台假树，不如把话说清楚。
   ② 失败不再"一枪判死"，改成**重试**。上下文被系统收回（切后台、休眠、驱动更新）、
      编译偶发失败、抢不到 GPU 资源，这些都是暂时的；旧规矩（killGL 之后再也回不来）
      会把一次抽风变成永久降级——用户看到的"怎么突然变成一棵扁的树"就是这么来的。
   曾经还有的"帧率不够就 high→medium→low、low 还不行就关 GL"整条阶梯也删了：
   画质只按设备定一次（见 quality），掉帧由运行时自己的离屏分辨率承担。
   ?gl2d= / ?glhold= 这两个调试参数随之作废。
   ------------------------------------------------------------------------- */
let GL = null;
let glTries = 0, glTimer = null, glGaveUp = false;
const GL_RETRY_MS = [300, 900, 2200, 5000, 11000];    // 五档退避；耗尽才落到提示条
const GL_NEED = ['nudge','zoomBy','setDragging','pulse','pick','orbitOff','setScatter','setMorphTargets','swapPhoto','setFocusReady'];

function glMsg(text){
  let el = document.getElementById('glmsg');
  if (!el){
    el = document.createElement('div');
    el.id = 'glmsg'; el.setAttribute('role','status'); el.setAttribute('aria-live','polite');
    document.body.appendChild(el);
  }
  if (text){ el.textContent = text; el.classList.add('on'); }
  else { el.classList.remove('on'); el.textContent = ''; }
}
/* 丢掉上下文的 canvas 拿不回第二个上下文（要等 webglcontextrestored，而运行时不管这事），
   所以重试前先换一张全新的 #gl 节点：id/CSS 不变，运行时当它是第一次。 */
function glCanvas(){
  const old = document.getElementById('gl');
  if (!old || !old.parentNode) return null;
  const el = document.createElement('canvas');
  el.id = 'gl'; el.setAttribute('aria-hidden','true');
  old.parentNode.replaceChild(el, old);
  return el;
}
function glRetry(why, hard){
  if (GL){ try { GL.dispose(); } catch (_) {} GL = null; }
  document.documentElement.classList.remove('hasgl');
  if (console.warn) console.warn('[tree] GL 没起来：' + why);
  if (hard || glTries >= GL_RETRY_MS.length){
    glGaveUp = true;
    glMsg(hard
      ? '页面里的 tree-gl.js 少了接口（多半是缓存了旧版）\n请强刷一次：Ctrl+F5（手机长按地址栏→重新载入）'
      : '这台设备没能开启 WebGL2\n树和照片都画在 WebGL2 上，换个新版 Chrome / Edge / Safari 再打开试试');
    return;
  }
  if (glTries >= 2) glMsg('正在打开 WebGL…');        // 前三次静默重试，别为一次抽风就弹字
  const ms = GL_RETRY_MS[glTries++];
  clearTimeout(glTimer);
  glTimer = setTimeout(tryGL, ms);
}
function tryGL(){
  glTimer = null;
  if (GL) return;
  if (!window.XmasGalaxyTree) return glRetry('assets/tree-gl.js 没加载（XmasGalaxyTree 未定义）', true);
  if (!XmasGalaxyTree.supported()) return glRetry('浏览器不提供 WebGL2');
  const el = glCanvas();
  if (!el) return glRetry('页面上找不到 #gl 画布');
  let t = null;
  try {
    const coarse = matchMedia('(pointer:coarse)').matches;
    t = XmasGalaxyTree(el, {
      mobile: coarse,
      quality: reduce ? 'medium' : (coarse ? 'medium' : 'high'),   // 只按设备定档，不再按帧率往下降
      autoSpin: !reduce,
      textCenter: (X.morph && X.morph.center) || [0, 5.45, 0],
      debug: Q0('gldebug') !== null
    });
    if (!t.ok) { try { t.dispose(); } catch (_) {} return glRetry('运行时初始化返回 not ok'); }
    /* 版本体检（v2.0.1）：相机轨道、捏合缩放、射线取点、pose 读数都在运行时里。
       浏览器给了一份**旧的** assets/tree-gl.js 时 t.ok 照样是 true，但 GL.nudge 是 undefined，
       后果是每次 pointermove 都抛 TypeError。这种重试也没用（缓存里还是那份），
       所以标成 hard：直接请人强刷。 */
    const miss = GL_NEED.filter(k => typeof t[k] !== 'function');
    if (miss.length || !t.pose) {
      try { t.dispose(); } catch (_) {}
      return glRetry('tree-gl.js 缺 ' + (miss.join(',') || 'pose'), true);
    }
    GL = t; glTries = 0; glGaveUp = false; glMsg('');
    document.documentElement.classList.add('hasgl');
    el.addEventListener('webglcontextlost', (e) => {
      e.preventDefault();
      glTries = 0;                 // 掉上下文算一次新事故，给满重试预算
      glRetry('WebGL 上下文被系统收回');
    });
    afterGL();
  } catch (err) {
    if (t){ try { t.dispose(); } catch (_) {} }
    return glRetry('构造场景抛错：' + (err && err.message ? err.message : err));
  }
}
/* GL 起来（或重新起来）之后要把"错过的那几趟投递"补上：
   setText / setPhotos 都只在第一次准备时发一次，GL 当时是 null 就白算了。 */
function afterGL(){
  GL.setViewport(W, H);
  const p = SPLIT ? SPLITP() : null;
  GL.setFocusBox(p ? p.box[0] : 0.92, p ? p.box[1] : 0.70);
  if (SM.state === 'ready') GL.setIntro(1); else GL.setIntro(reduce ? 1 : growP);
  GL.setDragging(ptr.size);
  if (MODE.ready) applyText();
  pushPhotos();
  ROTA.start();                      // [轮播] 星云和照片墙共用公开图列表
  TXW.start();                       // [v2.86] 文字上墙：开池子 + 轮询（拿不到接口就是一张都不加）
  morphTick(0);                      // 当帧就把所有 uniform 刷一遍，别等下一帧
}
function glTick(now, dt){
  const st = SM.state;
  /* 开场：idle 还没树；grow 用生长进度当 u_intro；ready 之后常驻 */
  GL.setIntro(reduce || st === 'ready' ? 1 : (st === 'grow' ? growP : 0));
  if (GL.setIntroYaw) GL.setIntroYaw(st === 'grow' ? growYaw() : 0);
  GL.setVisible(st !== 'idle');
  GL.setFloorVisible(MODE.gl < 0.55);              // v2.1：炸开时金色底座盘退掉，星云才不被抢戏
  GL.setSceneDark(1);
  GL.frame(dt * 1000);
}

function loop(now){
  if (!running) return;
  /* 只准一条链：切走再回来时，隐藏前挂起的旧回调会被浏览器续上，visibilitychange 里
     又补一条新链——多出来的链每帧 dtr≈0，白跑一整帧还把 0 喂给 GL.frame。链号让旧链
     的回调一进门就作废：不管浏览器先派事件还是先放回调，最终都只剩一条。 */
  const tag = ++rafTag;
  rafId = requestAnimationFrame((ts) => { if (tag === rafTag) loop(ts); });
  let dtr = (now-last)/1000; last = now;
  if (!(dtr > 0)) dtr = 0;                       // 回前台首帧时间戳可能倒挂，负数不能进 dt
  if (dtr > dtMax) dtMax = dtr;                  // 卡顿探针（__dbg 里 dtMax 接近 1s = 掉帧严重）
  let dt = dtr;
  if (dt>0.05) dt = 0.05;                        // 掉帧不失真
  acc += dt; frames++;
  if (acc>1){ fps = frames/acc; acc=0; frames=0; }
  growTick(now);
  morphTick(Math.min(0.25, dtr));               // 开合按**真实时间**走（掉帧时不要变慢动作）
  wallTick(Math.min(0.25, dtr));                // [v2.9] 照片墙独立计价

  if (overlayDrawn) ctx.clearRect(0, 0, cv.width / DPR, cv.height / DPR);
  overlayDrawn = !!GL && GL.focus >= 0;
  if (GL) {
    if (overlayDrawn) GL.setFocusReady(!!focusImg(GL.focus));
    glTick(now, dt);
  }
  if (overlayDrawn) drawFocusOverlay();

  /* 调试快照（CHECKLIST 1.8 / DESIGN §18 第 9 行让你抄的就是这一串）。
     以前这里还统计 2D 粒子池（alive/bad/avgDist/targets）——池随兜底删了，
     那些字段一并去掉；gl/tries 现在才是"有没有画面"的第一判据。 */
  if (now - dbgAt > 250) { dbgAt = now; window.__dbg = (()=>{
    return {state:SM.state, gl:!!GL, tries:glTries, gaveUp:glGaveUp, mode:INTRO_MODE,
            fps:Math.round(fps), dtMax:+dtMax.toFixed(3), quality:GL?GL.quality:null,
            vw:Math.round(innerWidth), vh:Math.round(innerHeight), SW:+(G.SW||0).toFixed(1),
            /* 轨道与脉冲取证：pose=画面，tgt=意图，两者之差就是阻尼欠账 */
            pose: (GL && GL.pose)
                    ? { yaw:+GL.pose.yaw.toFixed(3), pitch:+GL.pose.pitch.toFixed(3), dist:+GL.pose.distance.toFixed(2) } : null,
            tgt: (GL && GL.orbitTarget)
                    ? { yaw:+GL.orbitTarget.yaw.toFixed(3), pitch:+GL.orbitTarget.pitch.toFixed(3), dist:+GL.orbitTarget.distance.toFixed(2) } : null,
            drag: ptr.size, spin: GL ? GL.spin : 0, pulse: lastPulse,
            in: IN, pw: pointerWorks,
            photoRects: (GL && MODE.gl > 0.5) ? GL.photoRects.filter(r => r.alpha > 0.2).slice(0, 8) : null,
            photoRes: (GL && MODE.gl > 0.5) ? GL.photoState.res : null,
            photo: GL ? GL.photoState : { n: PHOTOS.length },
            morph: { want:MODE.want, stage:MODE.stage, pan:+MODE.pan.toFixed(2), land:LAND, split:SPLIT, phase:+MODE.phase.toFixed(2), gl:+MODE.gl.toFixed(2),
                     rot:+!!ROT.on, landfs:+!!ROT.land,
                     wall:+MODE.wall.toFixed(2), wallOn:WALL.built ? document.getElementById('wall').classList.contains('on') : false,
                     wallFocus: WALL.focus ? +WALL.focus.dataset.i : -1,
                     ready:MODE.ready, info: (GL && GL.textInfo) ? GL.textInfo : null } };
  })(); }
}
document.addEventListener('visibilitychange', ()=>{
  running = !document.hidden;
  /* 回到前台是"环境变了"最便宜的信号：可能是休眠回来、驱动换了、显存腾出来了。
     已经放弃过一次的话，把重试预算重新装满再来一轮。 */
  if (!document.hidden && !GL && glGaveUp){ glTries = 0; glGaveUp = false; glMsg(''); tryGL(); }
  if (running) { last = performance.now(); requestAnimationFrame(loop); }
  else cancelAnimationFrame(rafId);              // 隐藏时把在飞的回调掐掉，回来只重建一条
});

/* ===========================================================================
   交互（§4.3 相机轨道、§4.4 点树脉冲）
   输入端与源项目同构：**裸 pointer 事件 + 一个 Map 管活跃指针**。
   2026-12-10：这里原来还有一套"GL 不在时页面自绘用的伪轨道"（ORB 相位/压扁/缩放 +
   chase2D 封顶 + treeHit2D 命中 + spark2D 火花 + drawPhotos2D 的伪投影），
   它只在没有 WebGL 时看得见，随 2D 兜底一起删了。现在增量一律交给运行时自己按 camDamp 追。
   =========================================================================== */
const cl = (x, a, b) => Math.max(a, Math.min(b, x));
const OB = X.orbit || {};
const ptr = new Map();   // pointerId → {x0,y0,x,y,disp,touch,tm}
let pinchBase = 0;
function onDrag(dx, dy, touch){ if (GL && GL.nudge) GL.nudge(dx, dy, touch, false); }
function onZoom(delta, kind){ if (GL && GL.zoomBy) GL.zoomBy(delta, kind); }   // 源项目：pinch 传 (lastDist-d)、wheel 传 deltaY，都是"正=推远"
let lastPulse = null;                    // {gl, hit, x, y}：__dbg 里能看到"这一下打没打到树"
/* ---------- v2.1：点树 → 整棵树散成星云 → 星云里凝出「听听，圣诞快乐呀」→ 再点收回 ----------
   一条 phase 0↔1 双向驱动，scatter 与 text 都从它派生：
     scatter = phase 的前段，text = phase 的后段
   所以**展开时**是"先炸开、后成字"，**收回时**自动变成"字先散、树再合"——
   不需要两套时间线，也不会出现"树已经合上了字还在半空"那种打架。
   [v2.11] 中间多了一站：先照片海、再文字 + 墙。
   [v2.14] 第二页不再停在"字还没起"的相位——一路走到 phase 1，照片海里就把字凝出来（居中）；
   第三页相对第二页只多两件事：机位横移把字送去左边、照片墙接棒浮动的照片海。
   手机竖屏没有第三页：第二页就是最后一页，点照片全屏、点字回树。回树仍然一步到底。 */
const MX = Array.isArray(X.morphText) ? X.morphText : String(X.morphText || '听听，圣诞快乐呀').split('\n');
const MOPT = X.morph || {};
const MORPH_FIX = Q0('morph');
const Q_DOLLY = Q0('dolly') !== null ? cl(parseFloat(Q.get('dolly'))||0, -1, 1) : null;
const Q_PPHOTO = Q0('ppan') !== null ? cl(parseFloat(Q.get('ppan'))||0, -1, 1) : null;            // ?morph=1 = 直接定格在"字已成形"
const PH_NEB = 0.42;                     // scatter/text 的分界相位：前 42% 树→星云，后 58% 星云→字
                                         // （v2.14 起它只是动画分界，不再是某一页的落点）
const MODE = { want:'tree', stage:0, phase:0, gl:0, ready:false, t0:0, hold: Q0('morph') !== null,
               pan:0, wall:0, ret:null };     // v2.4：pan 0 = 居中（竖屏），1 = 文字靠左 / 照片靠右；v2.9：wall 0→1 = 桌面照片墙出场
                                           // v2.11：stage 0 = 树，1 = 星云照片海，2 = 文字 + 照片墙
                                           // [v2.14] 1 = 照片海 + 居中字；2 = 字靠左 + 墙（手机竖屏到不了 2）
                                           // [v2.34] ret = 回树缓动进度 {t, from}，只在 2→0 时用
/* [v2.34] 回树缓动指数。1 = 线性（旧行为）；>1 = 开头更快、越接近树越慢。
   旧行为下 phase 1→0.42 要 0.99s、0.42→0 只要 0.71s：前 1 秒几乎没动静，最后 0.7 秒
   猛地收成一棵树——这正是"点字回树那种特别怪"的来源。1.6 让文字立刻开始化开，
   而收树那一段拿到约 1.0s 并带减速尾巴，落定是缓收而不是顿收。 */
const RET_POW = 1.6;
if (MODE.hold){ MODE.stage = 2; MODE.want = 'text'; }   // ?morph=0~1：把相位钉死在某一帧，截图取证专用
function morphTick(dt){
  if (MODE.hold) MODE.phase = cl(parseFloat(MORPH_FIX) || 0, 0, 1);
  else {
    const target = MODE.stage === 0 ? 0 : 1;   // [v2.14] 第二页就把字凝出来（居中）；第三页只换机位与墙
    const dur = MOPT.seconds || 1.7;
    if (MODE.phase > target){
      /* [v2.34] 回树（最后一页点字）走缓动斜坡，不再和去程共用线性斜坡 */
      if (!MODE.ret) MODE.ret = { t:0, from:MODE.phase };
      MODE.ret.t = Math.min(1, MODE.ret.t + dt / dur);
      const k = 1 - MODE.ret.t;
      MODE.phase = target + (MODE.ret.from - target) * Math.pow(k, RET_POW);
      if (MODE.ret.t >= 1){ MODE.phase = target; MODE.ret = null; }
    } else {
      MODE.ret = null;                          // 去程（或被中途打断改去别的段）一律线性，别带着旧进度
      if (MODE.phase < target) MODE.phase = Math.min(target, MODE.phase + dt / dur);
    }
  }
  const sc = cl(MODE.phase / PH_NEB, 0, 1);                        // 前 42%：树 → 星云
  const tx = cl((MODE.phase - PH_NEB) / (1 - PH_NEB), 0, 1);      // 后 58%：星云 → 字
  MODE.gl = sc;
  /* [v2.7.1] 文字模式里花体祝福语也退场。[v2.14] 判据从"第几页"改成"字成形没有"：
     第二页现在也有字了，按页判会让祝福语和粒子字叠在一起。 */
  document.getElementById('corner').classList.toggle('hide', MODE.phase > 0.62);
  /* 每帧都刷三条 uniform（三个 float 的开销可以忽略），
     这样沙箱软渲染把 dt 夹住、相位停在原地时也不会出现"uniform 忘了更新"的假象 */
  /* 分栏是"滑过去"的，不是跳过去：照片长大的同时文字往左滑，两者用同一条缓动，看起来是一件事 */
  const isFocus = !!GL && GL.focus >= 0;
  /* [v2.14] 手机竖屏：没有第三页，点照片是"全屏看一张"，不分栏、不横移，字直接淡出让位 */
  const portPhone = SPLIT && !LAND;
  const wantPan = (SPLIT && !portPhone && isFocus) ? 1 : 0;
  MODE.pan += (wantPan - MODE.pan) * Math.min(1, dt * 4.0);
  /* [v2.9] 桌面文字态：左 2/5 是字，右 3/5 是照片墙（原生移植 React Bits DriftWall）。
     墙只在桌面、字已成形、且没在放大某张照片时出场；手机分栏继续走上面的 pan 逻辑。
     门槛 0.72 是"字基本拼完"的位置——先看到字成形，再滑到左边、墙跟着淡入。
     [v2.11] 手机**横屏**也出墙；[v2.14] 手机竖屏干脆没有第三页，wallOK 恒假只是双保险。 */
  const wallOK = !SPLIT || LAND;
  const wallWant = (wallOK && !!GL && MODE.stage === 2 && MODE.phase > 0.72 && !isFocus) ? 1 : 0;
  MODE.wall += (wallWant - MODE.wall) * Math.min(1, dt * 3.2);
  const wallP = smooth(cl(MODE.wall, 0, 1));
  if (MODE.wall > 0.02) wallBuild();                    // 第一次真正要用时才建 DOM、装图
  const wallEl = document.getElementById('wall');
  if (wallEl){
    wallEl.classList.toggle('on', MODE.wall > 0.02);
    wallEl.classList.toggle('band', !(SPLIT && !LAND));  // [v2.16] 有字带的两种屏：墙右移+遮罩右移（竖屏没墙）
    /* [v2.34] 墙的透明度逐帧跟着 wallP 走，别再只靠 .on 这个 0/1 类：
       以前 MODE.wall 掉到 0.02 以下才摘类，于是"点字回树"时**墙会整块全亮地杵在原地约 1.3s**，
       把背后正在收敛成树的粒子全挡住，最后再"啪"一下淡出——过渡因此断成两截、看着特别怪。
       内联 opacity 优先于 #wall.on{opacity:1}；同时把 CSS 的 .7s 过渡关掉，免得再叠一层滞后。
       这样墙的淡出、机位回正（dolly=0.62*wallP）、星云照片门（1-wallP）三件事共用同一条曲线。 */
    wallEl.style.transition = 'none';
    wallEl.style.opacity = String(wallP);
  }
  /* 墙出场时星云里的浮动照片退场：它们的角色由墙接棒，留着只会盖住左边新挪过去的字
     （实测 dolly 0.6 时一张贴近镜头的大卡片正好压在字上，字直接看不见了）。 */
  if (GL) GL.setPhotoGate(cl((sc - 0.35) / 0.5, 0, 1) * (1 - wallP));   // [v2.1] 照片在星云散开三四成后才浮出来
  /* 文字靠左靠的是**移动相机**（dolly +0.22 → 画面上的字与星云整体往左 22% 半屏宽），
     不是挪 u_textCenter——挪字会把字推出视轴，实测压成两条横杠。照片挂在相机上，
     所以 photoPan 直接就是"从屏幕中心往右多少个半屏宽"。 */
  if (GL){
    /* 分栏时盒子/落点每帧照 splitBox 的判定推给 GL；不分栏（桌面）仍走 v2.3 的居中 0.92×0.70，
       不能让 splitBox 的默认 ar 把桌面卡片也一起改小了。 */
    /* 不分栏（桌面）也要给 panY：高清层的落点是 H*0.44（下面留一条给日期与引导语），
       而 GL 的放大照片默认落在视轴正中——不给偏移的话，mix 到 0.995 换层那一帧会往上跳 46px。
       panY = 1 - 2y/H（u 轴朝上、css y 朝下）。 */
    const lb = portPhone ? { bw:0.98, bh:0.96, panX:0, panY:0 }      // [v2.14] 竖屏点照片 = 铺满整屏
                 : SPLIT ? splitBox(focusAR()) : { bw:0.92, bh:0.70, panX:0, panY:1 - 2 * 0.44 };
    const sp = SPLIT ? SPLITP() : { dolly:0 };
    /* [v2.16] 信在 prepareText 里就按"目标版面"一次排好（桌面/横屏 0.30W、竖屏 0.86W），
       进出第三页只横移机位、不再缩放：缩放会改点密度观感（v2.15 刚把"放大变糊"修掉，
       这里再乘系数等于把糊请回来）。旧的 wallFx/300px 封顶是给两行短字用的，信不需要。 */
    GL.setDolly(SPLIT ? Math.max(sp.dolly * MODE.pan, 0.62 * wallP) : 0.62 * wallP);   // [v2.18] 0.65→0.62：桌面字左缘别贴出画
    GL.setPhotoPan((Q_PPHOTO !== null ? Q_PPHOTO : lb.panX) * MODE.pan);
    /* 分栏的落点是"随着面板滑过去"的，所以乘 MODE.pan；桌面那 0.12 是常驻偏移，
       乘上 pan（=0）就等于没乘，换层那一帧照样跳 46px——别把两边共用一条缓动。 */
    GL.setPhotoPanY(lb.panY * (SPLIT ? MODE.pan : 1));    // [v2.6] 横图落到字带上方，需要竖向落点
    GL.setFocusBox(lb.bw, lb.bh);                         //       和高清层同一个盒子
    GL.setTextScale(1); }     // [v2.16] 字号由 letterFit 一次定好，第三页只横移机位
  if (Q_DOLLY !== null && GL) GL.setDolly(Q_DOLLY);      // ?dolly=0.22 强制机位横移，取证/调参用
  if (Q_PPHOTO !== null && GL) GL.setPhotoPan(Q_PPHOTO);  // ?ppan=0.44 强制放大照片的横向位置
  if (GL){
    GL.setScatter(smooth(sc));
    /* [v2.1] 放大某张照片时把字淡到只剩一成：
       字是粒子加法混合画在照片之上的，不淡掉就会"照片上压着一层发光的字"，两件都看不清 */
    /* 竖屏：放大照片时字几乎退净（画面只有一个主角）。
       横屏：字只是挪到左边，不该退——分栏的意思就是"话和照片同时看得见"。 */
    /* 分栏时一字不退：退到 0.84 都会让 mix 残留星云位移、字形直接散架（实测亮粒子少 38%）。
       不分栏（桌面）才让字淡掉，画面只留一个主角。 */
    const dim = 1 - (SPLIT && !portPhone ? 0 : 0.96) * cl(GL.focusMix || 0, 0, 1);
    GL.setTextAmount(smooth(tx) * dim);
    GL.setTextTwist(Math.sin(MODE.phase*Math.PI)*1.0);
  }
}
function smooth(x){ return x*x*(3-2*x); }
/* [v2.16] 信有九行（含空行占位），不能再吃 worldWidth 7.2 那份"两行字"的定标。
   [v2.18] 不再自动折行：一句话一行从左往右读（用户明确不要中途换行），字号同时受
   版宽与版高约束。空行保留诗节间隔。
   [v2.23] 用户看图要求"字不要这么大"：两行短句整体收一档（桌面 0.34W→0.25W、
   横屏 0.36W→0.28W、竖屏 0.86W→0.68W，桌面上限 720→560），仍留足机位横移的边。
   实测 pxPerWorld ≈ H/22.2（dolly=0）；worldWidth 定的是 canvas 宽（最宽行+左右各半字），
   所以要 ch*(C+1)/pxPerWorld，写成 ch*C 会把字放大 (C+1)/C 倍。 */
function letterFit(){
  /* [v2.30] 整块字缩一点点（用户："所有文本的字号小一点点"）：版宽统一 ×0.93，
     T 的字体/放大倍数不动；三种版式都走同一个系数好调 */
  const availW = (SPLIT ? (LAND ? 0.28 * W : 0.68 * W) : Math.min(0.25 * W, 560)) * 0.93;
  const availH = SPLIT ? (LAND ? 0.74 * H : 0.62 * H) : 0.72 * H;
  const ls = MX.slice();
  let C = 1; for (const l of ls) if (l.length > C) C = l.length;
  const ch = Math.min(availW / C, availH / (1.5 * ls.length));
  /* [v2.18] budget 现在是"目标点数"（sampleText 的 maxPts），不是粒子预算：字只占
     ch≈20–26px 高，36000 颗 2px 点叠上去是 ~30 倍 overdraw，笔画糊成白条；4000 又稀成
     灰点。桌面 6800 落进网格抽稀 k=3 档（≈7200 点）：点距≈1px、点径 2.6px，
     笔画连成实心白线，边界仍是硬圆盘。手机 3200 同样落 k=3（step=3 → ≈3200 点）。 */
  return { ch:ch, ls:ls, C:C, worldWidth: ch * (C + 1) * 22.2 / H, budget: SPLIT ? 3200 : 6800 };
}
function applyText(){
  if (GL){ try {
      const f = letterFit();
      GL.setText(f.ls, { charPx:MOPT.charPx||150, step:Math.min(MOPT.step||3, SPLIT ? 3 : 2),
                       worldWidth:f.worldWidth, font:MOPT.font||'"XMasTitle", serif', budget:f.budget,
                       slant:MOPT.slant ?? 10,   // [v2.24] 字形倾斜（度，斜体感；整块不转）
                       bigFirst:MOPT.bigFirst ?? 1.4,  // [v2.25] 首行首字符放大（花体首字母感）
                       leadFont:MOPT.leadFont || null, // [v2.28] 大首字单独字体（空=跟随 font）
                       /* maxPts 必须等于 budget：超出预算时 sampleText 按网格抽稀到 ≤maxPts，
                          setMorphTargets 只从 pts 里取前 budget 个——两份预算对齐，粒子和点阵
                          才能一一对应，不会出现"只铺了信的上半截"。 */
                       maxPts:f.budget });
    } catch(err){ if (console.warn) console.warn('[morph] 文字目标准备失败：', err && err.message); } }
}
/* GL 不在时这里曾走 sampleLines() 自己栅格化一份点阵；随 2D 兜底删除。 */
/* [v2.21] 矢量字面层（v2.18 的 #sky 叠字）整个摘除：用户明确"不要采用这个字体，要采用粒子的"，
   字恢复为纯粒子成形（v2.18 的平顶圆盘+统一小点径仍保留，粒子字本身是清晰的）。
   port_tree.py 里的 u_textWord 补丁留在着色器里但不调用 setWord2D，接管量恒 0。 */
/* 文字目标只算一次（要扫 25 万粒子 + 栅格化字体），首次按下前在空闲里预热 */
function prepareText(){
  if (MODE.ready) return;
  MODE.ready = true;
  applyText();
}
