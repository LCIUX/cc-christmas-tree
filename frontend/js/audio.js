"use strict";
/* §9.1 硬约束不变：audio.play() 必须落在**手势的同步调用栈**里。
   [v2.22] 进站必须自动播放，策略改成"失败不放弃、逐级兜底"（v2.20 的"只补一次"有坑：
   首个手势若是滚轮/滑动这类不算浏览器激活的事件、或那次 play() 被拒，闩锁已置位，之后
   永远不再试——这就是"有时候进站不放"的根因）：
   1) 加载即试有声播放（媒体参与度够 / 本机放行的直接响）；
   2) 被拒立刻退到静音自动播放（绝大多数浏览器放行静音播放）——歌在走，只差声音；
   3) 之后**每一次**真手势（pointerdown/touchend/keydown/click；用 navigator.userActivation
      判别，滚轮不解锁——Chrome 对非激活上下文的解静音会反手暂停）都再试：
      静音就解静音、暂停就 play，直到真的出声为止；
   4) 兜底：每 0.3s（页面可见时）自动重试 + 页面重新可见/元数据就绪时再试——用户明确
      "不需要靠点击来重试"：点按不再是必要条件，只是策略要求手势时的最快通道。 */
const audio = { el:new Audio(), want:true };   // want = 播放意图：默认要放（自动播放/手势补放都看它）
function isAudible(a){ return !a.paused && !a.muted; }
function playCatch(){
  const a = audio.el;
  try { return a.play().then(()=>true, ()=>false); } catch(_){ return Promise.resolve(false); }
}
let retryId = 0;
function stopRetry(){ if (retryId){ clearInterval(retryId); retryId = 0; } }
function armRetry(){
  if (retryId) return;
  /* [v2.33] 只在真的停着时才轮询：静音兜底播放中再 play() 是空转，解静音只能靠手势 */
  retryId = setInterval(()=>{ if (!document.hidden && audio.el.paused) attemptPlay(false); }, 300);
}
function attemptPlay(fromGesture){
  const a = audio.el;
  if (!audio.want) return;
  if (!fromGesture && !a.paused) return;        // 已在走（含静音兜底）：等手势，不空转 play()
  if (fromGesture) a.muted = false;             // 手势里解静音是允许的
  playCatch().then(ok=>{
    if (ok){ if (isAudible(a)) stopRetry(); return; }
    if (!audio.want || !a.paused) return;
    a.muted = true;                             // 有声被拒 → 静音自动播放兜底（绝大多数浏览器放行）
    playCatch().then(ok2=>{ if (!ok2 && a.paused){ setMusicUI(false); armRetry(); } });  // 兜底也被拒：图标如实暂停，保持 0.3s 轮询
  });
}
function gestureKick(e){
  /* 点音乐键本身是它的开关：别在 pointerdown 阶段抢先补放，不然单击会出现"响半拍再停" */
  if (e && e.target && e.target.closest && e.target.closest('#music')) return;
  const a = audio.el;
  if (!audio.want) return;
  const ua = navigator.userActivation;
  if (ua && !ua.isActive) return;               // 滚轮 / 滑动末端不算激活，别乱解静音
  if (isAudible(a)) { stopRetry(); return; }
  if (!a.paused){ a.muted = false; playCatch(); setMusicUI(true); stopRetry(); return; }  // 静音兜底在走 → 就地出声（iOS 需同栈再 play 一次）
  attemptPlay(true);
}
let gestureArmed = false;
function armGestureUnlock(){
  if (gestureArmed) return; gestureArmed = true;
  /* [v2.33] 多挂几种手势：老 Safari 没有 navigator.userActivation，靠 touchstart/mousedown 兜底
     （有 userActivation 的新浏览器里这两种不是激活事件，会被 gestureKick 的门禁挡掉，不会误触发） */
  ['pointerdown','pointerup','touchend','touchstart','mousedown','keydown','click'].forEach(tp =>
    addEventListener(tp, gestureKick, { passive:true, capture:true }));
  document.addEventListener('visibilitychange', ()=>{ if (!document.hidden && audio.want) attemptPlay(false); });
  addEventListener('pageshow', ()=>{ if (audio.want) attemptPlay(false); });
  armRetry();
}

/* 音乐开关（§9）[v2.26] 图标颜色即状态：播放白色高亮、暂停变灰（#music.muted），不再画斜线 */
function setMusicUI(on){
  const btn = $('#music'); if (!btn) return;
  btn.classList.toggle('muted', !on);
  btn.setAttribute('aria-label', on ? '暂停背景音乐' : '播放背景音乐');
}
function tryAutoplay(){
  if (!audio.want) return;
  attemptPlay(false);
}
(function initAudio(){
  const a = audio.el;
  a.src = X.audio?.src || 'assets/audio/changan-v2.mp3';
  a.loop = false;
  /* [v2.79 / v2.84] preload='auto'：整首预缓冲，播的时候不会卡。
     v2.72 试过流式（'metadata'），慢网下"一阵一阵"断续；
     v2.82 试过拆两段做带宽调度，接缝听感更差——都回滚了，现在就是单文件整首播放。 */
  a.preload = 'auto';
  a.playsInline = true; a.setAttribute('playsinline','');
  a.volume = X.audio?.volume ?? 0.5;
  /* [v2.33] 必须挂进 DOM：微信 X5 / iOS WKWebView 里游离的 Audio 对象常常不出声，
     官方示例也都是拿页面里的 <audio> 去 play */
  a.id = 'bgm';
  a.style.cssText = 'position:fixed;width:1px;height:1px;opacity:0;pointer-events:none;left:-2px;bottom:0';
  document.body.appendChild(a);
  /* 播完从头再来（整首循环） */
  a.addEventListener('ended', ()=>{ fadeTo(0, ()=>{ a.currentTime=0; if (audio.want) attemptPlay(false); fadeTo(X.audio?.volume??0.5); }); });
  /* UI 只在真的出声时算"开"：静音兜底期间图标保持灰色，单击/首次手势才转白 */
  a.addEventListener('play', ()=> setMusicUI(!a.muted));
  a.addEventListener('pause', ()=> setMusicUI(false));
  a.addEventListener('canplay', ()=>{ if (audio.want) attemptPlay(false); });
  a.addEventListener('loadeddata', ()=>{ if (audio.want) attemptPlay(false); });
  armGestureUnlock();                         // [v2.33] 立刻挂手势：别等字体加载完（此前最多漏 900ms 内的第一下）
  tryAutoplay();                              // [v2.22] 进站即播：有声优先，静音兜底
  armWeixinAutoplay();                        // [v2.33] 微信内走桥接，可无手势直接出声
})();
/* [v2.33] 微信内置浏览器：WeixinJSBridge 就绪后 play() 不被自动播放策略拦（iOS/安卓微信都吃这条，
   这也是"微信 H5 免手势放 BGM"的通行做法）。它只是**多条通道之一**，不替代前面的手势补放与静音兜底。 */
function armWeixinAutoplay(){
  const kick = ()=>{
    if (!audio.want) return;
    const a = audio.el;
    a.muted = false;                                  // 桥接就绪时不需静音，直接按有声试
    playCatch().then(ok=>{
      if (ok){ setMusicUI(true); stopRetry(); return; }
      if (!a.paused) return;                          // 静音兜底已在走，别打断它
      a.muted = true; playCatch();                    // 兜底：无声通道也要让歌往前走
    });
  };
  if (window.WeixinJSBridge) { kick(); return; }
  document.addEventListener('WeixinJSBridgeReady', kick, false);
  /* 安卓 X5 偶发不派发 WeixinJSBridgeReady：用 getNetworkType 空调用把它叫醒，再补一次 */
  if (/MicroMessenger/i.test(navigator.userAgent)){
    const poke = ()=>{ try{ window.WeixinJSBridge && WeixinJSBridge.invoke('getNetworkType', {}, kick); }catch(_){} };
    setTimeout(poke, 0);
    setTimeout(kick, 300); setTimeout(kick, 1200); setTimeout(kick, 2500);
  }
}
function fadeTo(v, cb){
  const a = audio.el; let cur = a.volume, step = (v-cur)/12;
  clearInterval(a.__fx);
  a.__fx = setInterval(()=>{ cur += step; a.volume = Math.max(0,Math.min(1,cur));
    if (Math.abs(cur-v)<Math.abs(step)) { clearInterval(a.__fx); a.volume=v; cb&&cb(); } }, 40);
}
$('#music').addEventListener('click', (e)=>{
  e.stopPropagation();
  const a = audio.el;
  /* [v2.22] 开态判据 = 真的在出声（want && 播着 && 没静音）：被策略挡住时图标是斜线，
     单击即开声；淡出途中再点则把音量淡回来，而不是先切成暂停。 */
  const on = audio.want && !a.paused && !a.muted;
  audio.want = !on;
  if (audio.want){
    if (!a.paused) fadeTo(X.audio?.volume ?? 0.5);     // 淡出途中又点亮：音量淡回来
    attemptPlay(true);
  } else {
    fadeTo(0, ()=>{ if (audio.want) return;            // 淡出途中又被点亮：取消暂停
                    a.pause(); a.volume = X.audio?.volume ?? 0.5; });
  }
  setMusicUI(audio.want);
});
