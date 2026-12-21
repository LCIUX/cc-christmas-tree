"use strict";
/* ===========================================================================
   [v2.85] 上传弹窗的接线
   后端（../backend）只有两个写入口，形态不同所以分成两条：
       POST /api/uploads   multipart（image 必填、nickname 选填）→ 201 当场公开
       POST /api/texts     JSON    （text 必填、nickname 选填）→ 201 当场公开
   错误一律是 {"error":{"code","message","detail"}}，所以提示直接抄服务端那句话
   （"图片无法解码" 这种）——它比前端猜的准，也不会有两套文案。
   限额不在这里写死：GET /api 的 limits 里有 max_upload_bytes / text_max_len /
   nickname_max_len，读到之前先用 input 上的保守 maxlength 兜着。
   地址同源部署用默认 /api；本地前后端分开跑时在 content.js 写 apiBase，
   或临时用 ?api=http://127.0.0.1:8000/api 覆盖。
   =========================================================================== */
(function uploadUI(){
  const upl = document.getElementById('upl'), panel = document.getElementById('upanel');
  if (!upl || !panel) return;            // markup 被删掉时整块静默退出，别拖垮主流程
  const $ = (id) => document.getElementById(id);
  const menu = $('umenu'), form = $('uform'), title = $('u-title');
  const bodyEl = $('u-body'), shot = $('u-shot'), shotImg = $('u-shot-img');
  const note = $('u-note');
  const fileEl = $('ufile'), send = $('u-send'), sendTxt = $('u-send-t'), back = $('u-back');
  /* 菜单两行的 .lab b 已经删掉（这一屏只剩图标），所以原来这里的
     photoLab / textLab 两个引用一起去掉——留着就是 querySelector 拿到 null，
     再传进 SplitText.reveal 直接把 open() 抛死。 */

  let kind = null, picked = null, busy = false, limits = null, shotUrl = '';
  /* 送成功之后"提示停一会儿再自动收窗"那个定时器。存成句柄是为了**能被撤销**：
     busy 在 finally 里就复位了，所以这几秒里人是能动的（按返回、点飞机、再点一次送出），
     旧的定时器等点还会照着走到 close()/wipe()——那一下会把新屏上的字/刚选的图抹掉。
     停 2.5 秒之后这个窗口比原来的 1.2 秒长一倍多，不记句柄不行。 */
  let okTimer = 0;
  const clearOk = () => { if (okTimer){ clearTimeout(okTimer); okTimer = 0; } };
  let draftVersion = 0;
  bodyEl.addEventListener('input', () => {
    draftVersion++;
    clearOk();
    if (!busy) { say(''); prog('送出'); }
  });   // 手一动，提示就让位给字

  /* 只有一处可以说话：写入框里那一格 #u-note。它带 role=status，读屏也会念。
     空着的时候不占位（absolute 在框内底部），所以按钮下面再没有第二条区域。
     （原来这里还留着一个 `const box = .ubox`，是给 glassSync(box) 用的；
       2026-12-11 框不再是玻璃，两处 sync 都改指 panel，这个引用就删了。） */
  /* 图片档里框内不写字——那张预览图就是全部内容，字压在它上面只会碍事。
     真要用到字只剩一种情况：报错。报错时先把图撤下来（dropShot），
     让文字独占那一格：图都没送出去，留着它也没有意义。 */
  function dropShot(){
    if (shotUrl){ URL.revokeObjectURL(shotUrl); shotUrl = ''; }
    picked = null; fileEl.value = '';
    shotImg.removeAttribute('src'); shot.classList.remove('on');
  }
  const say = (msg, tone) => {
    /* 图片档那一格本来住着预览图，普通提示（"正在传……"这种）压上去只会挡图 → 吞掉。
       两类例外：**报错**（图都没送出去，留着没意义，撤图换字）和**送成功的回执**
       （2026-12-11 末他"图片上传完之后，跟聊天一样有一个提示……字面改成：星星收到你的分享啦"，
         选项里挑的是"撤掉预览，只留提示"）。这两类都会走下一行的 dropShot，字独占那一格。 */
    if (kind === 'image' && msg && tone !== 'tone-bad' && tone !== 'tone-ok') msg = '';
    if (kind === 'image' && msg) dropShot();
    note.textContent = msg || '';
    note.className = tone || '';                    // :empty 自己负责"没话就消失"
    /* 有话说 = 提示盖住写入区（见 CSS 里 #u-note 那段）。挂在这**唯一一处**出口，
       所以 bad()/prog()/close()/input 清提示这些路径全都自动跟着摘。 */
    form.classList.toggle('hasnote', !!note.textContent);
    if (window.glassSync) window.glassSync(panel);    // 框的高度变了会带动**弹窗外壳**变高，位移图跟着重算
  };
  const bad = (msg) => { say(msg, 'tone-bad'); };
  // 百分比仅表示请求体已发送的字节比例，提交结果以服务端回执为准。
  let label = '送出';
  const prog = (txt) => { if (txt != null) label = txt; sendTxt.textContent = label; };

  /* ---- 开合 ---- */
  const isOpen = () => panel.classList.contains('open');
  function open(){
    panel.classList.add('open'); upl.classList.add('open');
    upl.setAttribute('aria-expanded', 'true');
    showMenu();
    /* 这一屏的进场整个交给 CSS：两个图标按钮各自淡入 + 上浮、左右错开 80ms
       （#umenu .urow 那条 transition + no-preference 里的初始态）。
       原来在这里调 SplitText.reveal(两行文案)，文案搬走后挪到 showForm 的标题上。 */
    if (window.glassSync) window.glassSync(panel);   // 动画开始前按当前尺寸把位移图坐实
    readLimits();
  }
  /* 传输中不关（除非 force）：关了以后"到底送出去没有"就看不见了，
     那比弹窗多挡一会儿视野糟糕得多。 */
  function close(force){
    if (busy && !force){ say('正在传，稍等一下下……'); return; }
    panel.classList.remove('open'); upl.classList.remove('open');
    upl.setAttribute('aria-expanded', 'false');
    showMenu(); say('');
    /* 只收起、不清字段：误点外面不该把人写了一半的祝福抹掉。清空只在送成功之后（wipe）。 */
  }
  function wipe(){
    if (kind === 'image') dropShot();
    kind = null;
  }
  /* 面板宽度两态：菜单是 88 的胶囊，点进去要 200 才塞得下写入区。挂摘只写在这一处，
     于是 open()/close()/u-back 这些回菜单的路径自动跟着回落到 101。
     宽度一变 → ResizeObserver → sync() 按新的 w×h×r 重建位移图，材质不会失配。 */
  function showMenu(){ clearOk(); form.classList.remove('on'); menu.style.display = ''; panel.classList.remove('wide'); }
  function showForm(k){
    /* fresh = 这一次是"从菜单走进来"。逐字进场只在走进来时演，
       报错之类的重复调用（已经在这一屏里再 showForm 一次）不重演，不然字会跳。 */
    clearOk();                      // 人已经换屏了，上一条"送成功→稍后收窗"的定时器等点别再执行
    const fresh = !form.classList.contains('on');
    kind = k;
    menu.style.display = 'none'; form.classList.add('on'); panel.classList.add('wide');
    const t = k === 'image' ? '分享一张照片' : '写一段祝福';
    const changed = title.textContent !== t;          // 要在 setText 之前问
    SplitText.setText(title, t);
    if (fresh || changed) SplitText.reveal(title);
    bodyEl.style.display = k === 'image' ? 'none' : '';
    /* 修一个 bug：预览图以前只由 "选完图那一刻" 加 .on，切到文字档时没人摘掉它，
       于是"选了图没送 → 再点写一段祝福"框里还挂着那张图。
       现在预览显示与否由**当前是哪一档**决定：只有图片档且真有已选文件才亮。 */
    shot.classList.toggle('on', k === 'image' && !!picked);
    /* 图片档另挂 imgmode：把 .ubox 的上下内缩让给预览图（见 CSS 里 #uform.imgmode 那两条）。
       和上一行同一个判断、同一处写，所以切到文字档 / 回菜单时自动摘掉，不会有第三种状态。 */
    form.classList.toggle('imgmode', k === 'image');
    prog('送出'); say('');
    /* 写入区/预览图换了档，弹窗外壳的高度跟着变 → 同步**外壳**的位移图。
       （2026-12-11 之前这里是 sync(.ubox)，因为那时框自己就是一块玻璃。） */
    if (window.glassSync) window.glassSync(panel);
  }

  upl.addEventListener('click', (e) => { e.stopPropagation(); isOpen() ? close() : open(); });
  upl.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' '){ e.preventDefault(); isOpen() ? close() : open(); }
  });
  /* [2026-12-11 末] **不再"点外面就收起"**（用户："点击屏幕上面板外的区域时，不要自动关闭这个
     面板，要保留，直到用户再次点击飞机那个按钮才关闭"）。原来这里是一个捕获阶段的
     document pointerdown：`isOpen() && !e.target.closest('#topbar')` 就 close()。
     整条删掉，于是关闭只剩三条路：再点飞机键（toggle）、按 Esc（键盘用户的退路，屏幕上
     点不到东西也能关，不影响他要的"点画面不关"）、以及送出成功后由上传流程自己收。
     副作用要说清：面板开着时点树/点照片，底下那层照常响应——**弹窗不再挡事**，
     这正是他要的（写着写着想看图），但也意味着不会再有"点一下别处就当关掉"的习惯动作。 */
  addEventListener('keydown', (e) => { if (e.key === 'Escape' && isOpen()) close(); });

  /* ---- 两个选项 ---- */
  const photo = $('u-photo'), text = $('u-text');
  photo.addEventListener('click', () => { fileEl.value = ''; beginPhotoPicker(); fileEl.click(); });
  fileEl.addEventListener('cancel', () => {
    finishPhotoPicker();
    if (navigator.userActivation?.isActive) restoreUploadFullscreen();
  });
  text.addEventListener('click', () => { showForm('text'); bodyEl.focus(); });
  [photo, text].forEach((el) => el.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' '){ e.preventDefault(); el.click(); }
  }));
  back.addEventListener('click', () => { if (!busy) showMenu(); });
  /* ---- 选图：先本地看一眼再送，取消选择就退回菜单 ---- */
  async function preparePhoto(file){
    const maxBytes = limits?.max_upload_bytes || 12 * 1024 * 1024;
    const maxPixels = limits?.image_max_pixels || 40000000;
    const side = limits?.image_max_side || 1920;
    const img = new Image();
    const url = URL.createObjectURL(file);
    try {
      await new Promise((resolve, reject) => {
        img.onload = resolve;
        img.onerror = () => reject(new Error('手机无法读取这张照片，请换成 JPG 或 PNG'));
        img.src = url;
      });
      const w = img.naturalWidth, h = img.naturalHeight;
      const convert = file.size > maxBytes || w*h > maxPixels ||
        /^image\/hei[cf]/i.test(file.type);
      if (!convert && Math.max(w,h) <= 1200) return {upload:file, preview:file};
      const canvas = document.createElement('canvas');
      const scale = Math.min(1, (convert ? Math.min(side, Math.sqrt(maxPixels)) : 1200) / Math.max(w,h));
      canvas.width = Math.max(1, Math.round(w * scale));
      canvas.height = Math.max(1, Math.round(h * scale));
      const ctx = canvas.getContext('2d');
      ctx.imageSmoothingQuality = 'high';
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
      const encode = (mime, q) => new Promise(resolve => canvas.toBlob(resolve, mime, q));
      let blob = await encode('image/webp', convert ? .95 : .85);
      if (!convert) return {upload:file, preview:blob || file};
      if (!blob || blob.size > maxBytes) {
        ctx.globalCompositeOperation = 'destination-over';
        ctx.fillStyle = '#fff';
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        blob = await encode('image/jpeg', .92);
      }
      if (!blob || blob.size > maxBytes) throw new Error('照片处理失败，请换一张照片');
      const ext = blob.type === 'image/png' ? 'png' : blob.type === 'image/webp' ? 'webp' : 'jpg';
      return {upload:new File([blob], 'photo.' + ext, {type:blob.type}), preview:blob};
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  fileEl.addEventListener('change', async () => {
    finishPhotoPicker();
    if (navigator.userActivation?.isActive) restoreUploadFullscreen();
    const f = fileEl.files?.[0];
    if (!f) return;
    dropShot();
    showForm('image');
    if (!/^image\//i.test(f.type) || f.type === 'image/svg+xml') {
      bad('请选择照片文件'); return;
    }
    busy = true;
    send.disabled = true;
    prog('处理中…');
    try {
      const {upload, preview} = await preparePhoto(f);
      picked = upload;
      shotUrl = URL.createObjectURL(preview);
      shotImg.src = shotUrl;
      shot.classList.add('on');
    } catch (err) {
      bad(err.message || '无法处理照片，请换一张试试');
    } finally {
      busy = false;
      send.disabled = false;
      prog('送出');
    }
  });

  /* ---- 限额：服务端给了正数才套 maxlength，给 0（不限）就主动摘掉 ----
     摘而不是"什么都不做"，是因为这一屏的 HTML 可能被缓存成带 maxlength="300" 的旧版；
     真值只由后端说了算。 */
  function readLimits(){
    if (limits) return;
    fetch(API, { headers:{ accept:'application/json' } })
      .then((r) => (r.ok ? r.json() : null))
      .then((j) => {
        const L = j && j.data && j.data.limits; if (!L) return;
        limits = L;
        if (L.text_max_len > 0) bodyEl.setAttribute('maxlength', L.text_max_len);
        else bodyEl.removeAttribute('maxlength');
      })
      .catch(() => {});           // 后端没起来也不该影响看树
  }

  /* ---- 发送：用 XHR 而不是 fetch，只为了 onprogress —— 手机上几 MB 的图得有个进度 ---- */
  function sendReq(path, data, json){
    return new Promise((resolve, reject) => {
      const x = new XMLHttpRequest();
      x.open('POST', API + path, true);
      x.timeout = 90000;                 // 90 秒没回话就算失败：不能让人对着进度条干等
      if (json) x.setRequestHeader('Content-Type', 'application/json');
      if (!json) {
        x.upload.addEventListener('progress', e => {
          if (e.lengthComputable && e.total > 0) {
            prog(e.loaded >= e.total ? '即将展示' : Math.floor(100 * e.loaded / e.total) + '%');
          } else prog('上传中');
        });
        x.upload.addEventListener('load', () => prog('即将展示'));
      }
      x.addEventListener('load', () => {
        let j = null; try { j = JSON.parse(x.responseText); } catch(_){}
        if (x.status >= 200 && x.status < 300) resolve(j || {}); else reject(apiErr(x, j));
      });
      x.addEventListener('error', () => reject({ message:'没传上去：网络断了，或者后端还没上线' }));
      x.addEventListener('timeout', () => reject({ message:'传超时了，再试一次' }));
      x.addEventListener('abort', () => reject({ message:'已取消' }));
      x.send(data);
    });
  }
  function apiErr(x, j){
    const e = (j && j.error) || null, code = e ? e.code : 'http' + x.status, m = e && e.message;
    const by = { 400:'什么都没填呀', 409:'这张图已经在墙上了', 413:'文件太大，超了上限',
                 415:'这个格式不支持，换 jpg / png / webp', 422:'内容不合格，看看提示',
                 429:'今天传得有点多，歇一会儿再传', 503:'服务暂时没就绪，过一会儿再试' };
    return { message: m || by[x.status] || ('没传上去（' + code + '）') };
  }

  async function doSend(){
    if (busy || okTimer) return;
    const isImg = (kind === 'image'), version = draftVersion;
    let path, data, json = false, sent = '';
    if (kind === 'image'){
      if (!picked) { bad('选一张照片分享下吧'); return; }
      const fd = new FormData();
      fd.append('image', picked, picked.name || 'photo.jpg');
      path = '/uploads'; data = fd;
    } else {
      const t = (bodyEl.value || '').trim();
      if (!t){ bad('哪怕只写一句「圣诞快乐」呢'); bodyEl.focus(); return; }   // 提示落在框里
      path = '/texts'; json = true; data = JSON.stringify({ text:t });
      sent = t;              // [v2.86] 送出去的那句要留着，稍后 announce 用（t 是块内的，出了 else 就没了）
    }
    // 在本次点击内收起键盘并恢复全屏，不等网络回执。
    if (!isImg) bodyEl.blur();
    restoreUploadFullscreen();
    busy = true; send.disabled = true; prog(isImg ? '上传中' : '发送中'); say('正在传……');
    try {
      const j = await sendReq(path, data, json);
      const d = j && j.data;
      if (!d?.id) throw new Error('没有收到有效的提交回执，请稍后确认');
      if (d.immediately_visible){
        if (isImg) {
          ROTA.receive(d).catch(() => {}); // 已保存，展示区的同步失败不会要求用户再次上传
        } else {
          TXW.announce({ id:d.id, text:sent, date:String(d.created_at || '').slice(0,10).replace(/-/g,'.') });
        }
      }
      if (!isImg && draftVersion !== version) { say(''); prog('送出'); return; }
      say(isImg && d?.immediately_visible ? '星星收到你的分享啦' : (d?.message || '收到啦'), 'tone-ok');
      prog('已送出');
      if (!isImg) bodyEl.value = '';
      /* 两档都停 2.5 秒（先只给了图片档，同日末他"聊天的也要保持停止 2.5 秒，跟图片一样"）。
         收窗那一下由 okTimer 记着句柄，期间换屏/重送都会 clearOk() 掉，不会抹掉新屏。 */
      okTimer = setTimeout(() => { okTimer = 0; close(); wipe(); prog('送出'); }, 2500);
    } catch(err){
      bad(err && err.message ? err.message : '传失败了'); prog('送出');
    } finally {
      busy = false; send.disabled = false;
    }
  }
  send.addEventListener('click', doSend);
})();
