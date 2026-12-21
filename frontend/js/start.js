"use strict";
/* ===========================================================================
   页面仅剩的一处文字：左上角标。六屏的 fillContent()/esc()/两级图片加载随正文删除。
   =========================================================================== */
function fillChrome(){
  const corner = $('#corner');
  const greeting = X.corner || 'Merry Christmas';
  const split = greeting.indexOf(' ');
  if (split < 0) {
    corner.textContent = greeting;
    return;
  }
  const rest = document.createElement('span');
  rest.className = 'blush';
  rest.textContent = greeting.slice(split + 1);
  corner.replaceChildren(greeting.slice(0, split + 1), rest);
}

/* ---------- §5.1 字体就绪门控：拼字采样必须等字体 ---------- */
function loadFonts(){
  const done = [];
  if (window.FontFace){
    try{
      const f = new FontFace('XMasTitle','url(assets/fonts/xmas-title.woff2?v=2.89)');
      done.push(f.load().then(ff=>{ document.fonts.add(ff); wordFontReady = true; }).catch(()=>{}));
    }catch(_){}
    try{
      const f2 = new FontFace('XMasFlower','url(assets/fonts/xmas-flower.woff2)');
      f2.load().then(ff=>document.fonts.add(ff)).catch(()=>{});
    }catch(_){}
    try{
      /* [v2.29] 大首字 T 的专用字体（Great Vibes）：canvas 采样不会等 CSS 惰性加载，
         必须并入 done 显式等它就绪，否则采样碰到 fallback 会画成 serif T */
      const f3 = new FontFace('GreatVibes','url(assets/fonts/great-vibes.woff2)');
      done.push(f3.load().then(ff=>document.fonts.add(ff)).catch(()=>{}));
    }catch(_){}
  }
  // Promise.race：先到者生效，超时 800ms 用系统字兜底采样（§5.1）
  return new Promise(res=>{
    let settled=false;
    const finish=()=>{ if(!settled){settled=true; res(wordFontReady);} };
    Promise.race([Promise.all(done), new Promise(r=>setTimeout(r,800))]).then(finish);
    if (document.fonts?.ready) document.fonts.ready.then(()=>{ wordFontReady = wordFontReady || document.fonts.check('16px "XMasTitle"'); });
    setTimeout(finish, 900);
  });
}



/* ---------- 启动 ---------- */
/* 调试钩子：?mode=direct 跳过生长、?morph=0~1 把相位钉死、?gldebug=1 打日志、
   ?split=1|0 强制分栏、?noptr=1 只用兜底输入。
   随 2D 兜底删掉的：?stage=（那一幕一幕是 2D 粒子链）、?grade=（2D 拼字的三档）、
   ?gl2d=（强制看 2D）、?glhold=（关掉帧率降档，本来就没有降档了）。 */
/* 两条视口监听都要**先问键盘**（kbCheck 会把 KB 置位），然后才决定要不要真的重算——
   KB 为真时 resize() 自己就不进（除非传 force）。某些安卓在
   `interactive-widget=resizes-content` 下是 window 那条先动，所以两条都得走同一路。 */
addEventListener('resize', () => { kbCheck(); resize(); });
/* iOS：地址栏收放只发 visualViewport 的 resize，window 的那条高度还是旧值 */
if (window.visualViewport){
  visualViewport.addEventListener('resize', () => { kbCheck(); resize(); });
  visualViewport.addEventListener('scroll', kbClamp);   // 键盘期间 Chrome 的 pan 也从这儿抹
}
resize();
fillChrome();
tryGL();          // 必须在 resize/各 const 都就位之后再起（afterGL 会读 MODE 与照片表）
loadFonts().then(()=>{
  const grow = INTRO_MODE === 'grow' && !reduce && !MODE.hold;
  if (grow) goGrow(); else goDirect();      // ← 打开就是这张画面（grow 时先螺旋长出来）
  if (MODE.hold){ prepareText(); preparePhotos(); }      // ?morph= 取证：直接备好字和照片
  else {
    /* [v2.73] 照片**提前到开场期**就装：原来要等生长动画播完（GROW_MS+400 ≈ 4.6 秒）才开始，
       于是照片请求到第 7 秒才发出、照片海要 9 秒多才齐。现在开场一开始就装，下载和树生长并行
       （实测照片请求从 ~7s 提前到 ~1s）。代价是开场那几秒多几次纹理上传，可能略微掉帧。
       文字采样仍然推迟——它要上传 3MB attribute，那个才是真容易卡的一步。 */
    setTimeout(preparePhotos, 120);
    setTimeout(prepareText, grow ? GROW_MS + 400 : 1400);
  }
});
resize();            // visualViewport 首帧可能还没落定，启动时再量一次
requestAnimationFrame(loop);
