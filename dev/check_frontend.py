"""浏览器回归测试。安装 playwright 和 chromium 后运行 python dev/check_frontend.py。
所有页面和接口请求都在本机拦截，不连接开发库或外部服务器。
"""
import struct
import zlib
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import sync_playwright

SITE = Path(__file__).resolve().parents[1] / "frontend"
ORIGIN = "http://tree.test"


# 纯色测试图，仅用于浏览器拦截请求。
def sample_png():
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    header = struct.pack(">IIBBBBB", 128, 128, 8, 2, 0, 0, 0)
    pixels = (bytes(1) + bytes([237, 176, 102]) * 128) * 128
    return bytes([137,80,78,71,13,10,26,10]) + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b"")


SAMPLE = sample_png()


def static_file(req):
    url = urlsplit(req.request.url)
    file = (SITE / (url.path.lstrip("/") or "index.html")).resolve()
    if url.hostname != "tree.test" or not file.is_relative_to(SITE) or not file.is_file():
        return req.fulfill(status=404, body="")
    return req.fulfill(path=file)


def check_like(page, parent):
    chip = page.locator("#wall-like")
    heart = chip.locator("input")
    page.wait_for_function("document.querySelector('#wall-like-count').textContent === '7'")
    assert chip.evaluate("""(el, selector) => {
      const p = el.parentElement;
      return p.matches(selector) && Math.abs(p.clientWidth-el.offsetLeft-el.offsetWidth-6)<=1
        && Math.abs(p.clientHeight-el.offsetTop-el.offsetHeight-5)<=1;
    }""", parent)
    heart.click()
    page.wait_for_function("document.querySelector('#wall-like-count').textContent === '8'")
    assert heart.is_checked()
    chip.locator(".like-filled").wait_for(state="visible", timeout=3000)
    page.evaluate("wallFocus(null)")
    page.evaluate("wallFocus(window.testLikeTile)")
    page.wait_for_function("document.querySelector('#wall-like-count').textContent === '8'")
    assert heart.is_checked()
    heart.click()
    page.wait_for_function("document.querySelector('#wall-like-count').textContent === '7'")
    assert not heart.is_checked() and page.evaluate("!!WALL.focus")


def mock_likes(page):
    likes = set()
    def route(req):
        data = req.request.post_data_json
        key = (req.request.url, data["token"])
        if "liked" in data:
            (likes.add if data["liked"] else likes.discard)(key)
        return req.fulfill(json={"data": {"liked": key in likes, "count": 7 + int(key in likes)}})
    page.route("**/api/submissions/*/likes", route)


def check(page):
    errors = []
    requests = []
    photos = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))

    def route(req):
        url = urlsplit(req.request.url)
        if url.hostname != "tree.test":
            return req.abort()
        path = url.path
        if path == "/content.js":
            return req.fulfill(content_type="application/javascript", body=(
                (SITE / "content.js").read_text(encoding="utf-8") +
                "\nwindow.XMAS.photos = Array.from({length:57}, (_,i)=>({src:'/fixture/'+i+'.png'}));"))
        if path.startswith("/fixture/"):
            return req.fulfill(body=SAMPLE, content_type="image/png")
        if path == "/api/texts":
            public = req.request.post_data_json["text"] == "public"
            return req.fulfill(status=201 if public else 202, json={"data": {
                "id": 42, "immediately_visible": public, "message": "ok" if public else "pending"
            }})
        if path in ("/thumb.png", "/full.png"):
            requests.append(path)
            if len(requests) == 1:
                return req.fulfill(status=503, body="retry")
            return req.fulfill(body=SAMPLE, content_type="image/png")
        if path == "/api/submissions" and "kind=image" in url.query:
            return req.fulfill(json={"data": photos, "meta": {}})
        if path.startswith("/api"):
            return req.fulfill(json={"data": [], "meta": {}})
        return static_file(req)

    page.route("**/*", route)
    page.goto(ORIGIN + "/?mode=direct", wait_until="domcontentloaded")
    assert not errors, errors
    wait = page.wait_for_function
    js = page.evaluate
    # 直接检查初始主题，避免等到下一轮自动换色才通过。
    wait("window.__dbg?.gl && GL.star.intro === 1")
    assert js("GL.iceMix === 1")
    page.mouse.move(420, 200)
    page.mouse.down()
    wait("GL.photoState.loaded > 10")
    assert js("GL.photoState.loaded + GL.photoState.pending <= 12")
    assert js("SPLIT && LAND && GL.photoCount() === X.photos.length")
    # 短滑即可完整切换。手指停住时，蓝粉爱心继续过渡到金色星星。
    page.mouse.move(456, 200)
    wait("GL.iceMix > .2 && GL.iceMix < .8")
    wait("GL.iceMix === 0")
    # 同一次手势来回移动仍只切换一次，回到起点松手也不触发点击。
    page.mouse.move(360, 200, steps=4)
    page.mouse.move(420, 200, steps=4)
    page.mouse.up()
    assert js("GL.iceMix === 0 && MODE.stage === 0 && GL.dragging === 0")
    # 丢失抬手事件时，失焦也应恢复旋转，下一次单指滑动仍能切色。
    page.mouse.down()
    js("window.dispatchEvent(new Event('blur'))")
    assert js("!ptr.size && GL.dragging === 0 && pinchBase === 0")
    page.mouse.up()
    # 第二次纵向短滑后立即松手，颜色应自行恢复到蓝粉。
    page.mouse.down()
    page.mouse.move(420, 164)
    page.mouse.up()
    wait("GL.iceMix > .2 && GL.iceMix < .8", timeout=6000)
    wait("GL.iceMix === 1")
    assert js("MODE.stage === 0 && GL.dragging === 0")
    # 点击树身进入照片星云，进入后仍保持蓝粉主题。
    page.mouse.click(422, 195)
    assert js("MODE.stage === 1")
    wait("MODE.phase > .95")
    assert js("GL.iceMix === 1")
    assert page.locator("#nextHint").is_visible()

    # 仅用当前已经有纹理且在画面内的一格，模拟换图首次失败、随后成功。
    js("""() => {
      for (let id=1; id<500; id++){
        ROTA._t.setPool([{id, key:'sub:'+id, thumb:'/thumb.png', src:'/full.png'}]);
        const i = ROTA._t.plan(PHOTOS.length).findIndex(Boolean);
        if (i >= 0 && GL.photoAt(i).hasTex && GL.photoAt(i).onScreen){
          window.slot = i;
          ROTA._t.apply();
          return;
        }
      }
      throw Error('no visible slot');
    }""")
    wait("GL.photoAt(slot).pending === '/thumb.png'")
    assert js("PHOTOS[slot].src === PHOTO_LIST[slot].src")
    wait("GL.photoAt(slot).src === '/thumb.png'")
    assert requests == ["/thumb.png", "/thumb.png"]
    assert js("PHOTOS[slot].src === '/full.png'")
    js("GL.focusPhoto(slot)")
    wait("!!focusImg(slot) && GL.focusMix > .8")
    assert requests[-1] == "/full.png"
    js("ROTA._t.tick()")
    assert js("GL.photoAt(slot).src === '/thumb.png'")
    js("GL.focusPhoto(-1)")
    wait("PHOTOS[slot].src === PHOTO_LIST[slot].src")
    js("ROTA.announce({id:900,src:'/full.png',thumb:'/thumb.png'})")
    assert js("ROTA._t.plan(PHOTOS.length).filter(Boolean).length === 1")
    js("ROTA._t.tick()")
    assert js("ROTA._t.plan(PHOTOS.length).every(x=>!x)")

    page.locator("#upl").click()
    page.locator("#u-text").click()
    box = page.locator("#u-body")
    box.fill("pending")
    page.locator("#u-send").click()
    wait("document.querySelector('#u-note').textContent === 'pending'")
    assert js("TXW.size()") == 0
    box.fill("public")
    page.locator("#u-send").click()
    wait("TXW.size() === 1")
    box.fill("unsent draft")
    page.wait_for_timeout(2700)
    assert box.input_value() == "unsent draft" and box.is_visible()
    page.locator("#upl").click()

    js("goStage(2)")
    wait("WALL.built && MODE.wall > .95")
    count = page.locator("#wall .tile").count()
    original = js("WALL.items.map(col=>col.filter(it=>it.i!=null).map(it=>it.i))")
    photos.extend({"id": i, "created_at": "2026-12-14T01:02:00Z",
                   "image": {"url": "/full.png", "thumb_url": "/thumb.png"}}
                  for i in range(100, 20, -1))
    js("ROTA._t.tick()")
    wait("WALL.items.flat().filter(it=>it.thumb).length===80")
    assert js("WALL.items.map(col=>col.filter(it=>it.i!=null).map(it=>it.i))") == original
    assert js("WALL.items.every(col=>col.filter(it=>it.thumb).length===20)")
    assert page.locator("#wall .tile").count() == count
    js("ROTA.announce({id:101,src:'/full.png',thumb:'/thumb.png',date:'2026-12-15'})")
    wait("WALL.tileEls.flat().some(t=>t.__it?.key==='sub:101')")
    assert js("""() => {
      const t=WALL.tileEls.flat().find(t=>t.__it?.key==='sub:101');
      const r=t.getBoundingClientRect();
      wallTap(r.left+r.width/2,r.top+r.height/2);
      return t.querySelector('img').src.endsWith('/thumb.png') && WALL.focus===t;
    }""")
    wait("document.querySelector('#wfocus img').src.endsWith('/full.png')")
    assert not page.locator("#wfocus .cap").count()
    mock_likes(page)
    js("window.testLikeTile = WALL.focus; wallFocus(null); wallFocus(window.testLikeTile)")
    check_like(page, ".pic")
    photos.clear()
    js("ROTA._t.tick()")
    page.wait_for_timeout(250)
    assert js("WALL.focus?.__it.key === 'sub:101'")
    page.keyboard.press("Escape")
    wait("!WALL.items.flat().some(it=>it.thumb)")

    js("""TXW._t.set(Array.from({length:300}, (_,i)=>({
       txt:true, text:'test '+i, date:'2026.12.14', key:'txt:'+i, id:i
    }))); wallBuild(true)""")
    assert page.locator("#wall .tile").count() == count < 100
    assert js("""() => {
      const dates = [...document.querySelectorAll('#wall .pola .dt')];
      return dates.length > 0 && dates.every(dt =>
        dt.offsetTop === dt.offsetLeft &&
        dt.offsetTop + dt.offsetHeight <= dt.nextElementSibling.offsetTop);
    }""")
    assert js("""() => WALL.items.every((col,c)=>{
      for (const dir of [1,-1]) for(let j=0;j<=col.length;j++){
        const k=(j*dir+col.length)%col.length;
        WALL.offsets[c]=k*WALL.unit+1;
        renderTrack(c);
        if (!WALL.tileEls[c].every((tile,i)=>tile.__it===col[(k+i)%col.length])) return false;
      }
      return true;
    })""")
    assert js("""() => {
      const tile = WALL.tileEls.flat().find(t=>{
        const r=t.getBoundingClientRect();
        return t.__it.txt && r.top > 0 && r.bottom < H;
      });
      const r=tile.getBoundingClientRect();
      const picked=wallPick(r.left+r.width/2,r.top+r.height/2);
      wallFocus(picked);
      return picked===tile && document.querySelector('#wfocus .bd').textContent===tile.__it.text;
    }""")
    assert page.locator("#wfocus .dt").evaluate("dt => dt.offsetTop === dt.offsetLeft && dt.offsetTop > 0")
    js("window.testLikeTile = WALL.focus;")
    check_like(page, ".pola")
    page.keyboard.press("Escape")
    assert js("!WALL.focus")
    print("wall tiles", count, "elements", page.locator("#wall *").count())
    page.set_viewport_size({"width": 390, "height": 844})
    wait("!LAND && MODE.wall < .02")
    js("goStage(0)")
    wait("MODE.phase === 0")
    # 从粉金主题重播，第一帧就应恢复蓝粉，不能等下一次自动轮换。
    page.mouse.move(190, 440)
    page.mouse.down()
    page.mouse.move(235, 440)
    page.mouse.up()
    wait("GL.iceMix === 0", timeout=6000)
    page.locator("#replay").click()
    wait("GL.star.intro > 0 && GL.star.intro < .8")
    assert js("GL.iceMix === 1 && GL.dragging === 0 && GL.photoState.gate === 0")
    wait("GL.star.intro === 1")
    assert js("GL.iceMix === 1 && GL.errors.length === 0")
    assert not errors, errors


def check_guest_album(page):
    """无内置图片、上传回执、历史分页和增量刷新。"""
    errors, details, posts, pages = [], [], [], []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    counts = {"image": 0, "text": 0}

    def row(kind, i):
        if kind == "text":
            return {"id": i, "text": f"祝福 {i}"}
        return {"id": i, "image": {"url": f"/sample.png?id={i}"}}

    def route(req):
        url = urlsplit(req.request.url)
        if url.path == "/sample.png":
            return req.fulfill(body=SAMPLE, content_type="image/png")
        if url.path == "/api/uploads":
            posts.append(req.request.method)
            return req.fulfill(status=201, json={"data": {
                "id": 1, "immediately_visible": True, "submission": row("image", 1)}})
        if url.path == "/api/submissions/2":
            details.append(req.request.method)
            if len(details) == 1:
                return req.fulfill(status=503, body="retry")
            return req.fulfill(json={"data": row("image", 2)})
        if url.path == "/api/submissions":
            query = parse_qs(url.query)
            kind = query["kind"][0]
            before = int(query["before"][0]) if "before" in query else counts[kind]+1
            pages.append((kind, before))
            rows = [row(kind, i) for i in range(before-1, max(before-101, 0), -1)]
            return req.fulfill(json={"data": rows, "meta": {
                "next_before": rows[-1]["id"] if len(rows) == 100 else None}})
        return static_file(req)

    page.route("**/*", route)
    page.goto(ORIGIN + "/?mode=direct", wait_until="domcontentloaded")
    wait, js = page.wait_for_function, page.evaluate
    wait("window.__dbg?.gl && GL.star.intro === 1")
    assert js("GUEST_ONLY && !GL.photoCount() && !ROTA.wallPhotos().length && !TXW.size()")
    js("goStage(2)")
    wait("MODE.wall > .95 && document.querySelector('#wall.empty')")
    assert js("getComputedStyle(document.querySelector('#wall'), '::after').content.includes('祝福')")
    assert not js("performance.getEntriesByType('resource').some(r=>r.name.includes('/assets/photos/'))")
    js("goStage(0)")
    wait("MODE.wall < .02")
    page.locator("#upl").click()
    page.locator("#ufile").set_input_files({"name":"sample.png", "mimeType":"image/png", "buffer":SAMPLE})
    wait("!document.querySelector('#u-send').disabled")
    assert js("""() => {
      const send = XMLHttpRequest.prototype.send;
      const labels = [];
      XMLHttpRequest.prototype.send = function(data) {
        const read = () => labels.push(document.querySelector('#u-send-t').textContent);
        read();
        for (const loaded of [250, 999, 1000]) {
          this.upload.dispatchEvent(new ProgressEvent('progress', {lengthComputable:true, loaded, total:1000}));
          read();
        }
        this.upload.dispatchEvent(new ProgressEvent('progress'));
        read();
        this.upload.dispatchEvent(new ProgressEvent('load'));
        read();
        send.call(this, data);
      };
      try { document.querySelector('#u-send').click(); }
      finally { XMLHttpRequest.prototype.send = send; }
      return labels;
    }""") == ["上传中", "25%", "99%", "即将展示", "上传中", "即将展示"]
    wait("ROTA.poolSize === 1 && GL.photoState.loaded === 1")
    assert js("GL.photoAt(0).onScreen && ROTA.wallPhotos()[0].id === 1")
    js("goStage(1)")
    wait("MODE.phase > .98")
    js("GL.focusPhoto(0)")
    wait("GL.focusMix > .99 && MODE.pan > .99")
    assert js("""() => {
      const t = GL.screenOfText(), b = photoFocusBox(2);
      return GL.textAmount > .98 && t.l > 0 && t.r < b.x - b.w / 2;
    }""")
    js("GL.focusPhoto(-1)")
    assert posts == ["POST"] and not details
    js("ROTA.receive({id:2, immediately_visible:true})")
    wait("ROTA.poolSize === 2 && GL.photoCount() === 2")
    assert details == ["GET", "GET"] and len(posts) == 1
    counts.update(image=601, text=301)
    js("Promise.all([ROTA._t.tick(), TXW.pull()])")
    assert js("ROTA.poolSize === 601 && TXW.size() === 301 && GL.photoCount() <= GL.photoState.budget")
    wait("""GL.photoCount() === 60 && GL.photoRects.some(r => r.on && r.sx < innerWidth * .18)
         && GL.photoRects.some(r => r.on && r.sx > innerWidth * .82)""")
    pages.clear()
    counts.update(image=602, text=302)
    js("Promise.all([ROTA._t.tick(), TXW.pull()])")
    assert len(pages) == 2 and js("ROTA.poolSize === 602 && TXW.size() === 302")
    js("goStage(2)")
    wait("WALL.built && MODE.wall > .95")
    assert js("WALL.items.flat().filter(it=>it.thumb).length === 602")
    assert js("WALL.items.flat().filter(it=>it.txt).length === 302")
    order = "WALL.items.map(col=>col.map(it=>it.key))"
    layout = js(order)
    assert len({key for col in layout for key in col}) == 904
    assert all(len(col) == 226 for col in layout)
    js("wallBuild(true)")
    assert js(order) == layout
    assert js("""() => {
      const all = WALL.items.flat();
      const next = wallColumns([all.filter(it=>it.thumb), all.filter(it=>it.txt)], 4, []);
      return ['thumb','txt'].every(kind=>next.some((col,c)=>col.some(it=>
        it[kind] && !WALL.items[c].includes(it))));
    }""")
    assert js("""async () => {
      wallFocus(WALL.tileEls.flat().find(t=>t.__it?.thumb && t.querySelector('img').naturalWidth));
      const img = document.querySelector('#wfocus img');
      await img.decode();
      const size = [img.offsetWidth,img.offsetHeight];
      const canvas = document.createElement('canvas');
      canvas.width = canvas.height = 1200;
      img.src = canvas.toDataURL();
      await img.decode();
      const stable = size[0] > 256 && size[0] === img.offsetWidth && size[1] === img.offsetHeight;
      wallFocus(null);
      return stable;
    }""")
    assert page.locator("#wall .tile").count() < 100
    mock_likes(page)
    js("wallFocus(null); window.testLikeTile = WALL.tileEls.flat().find(t=>t.__it.thumb); wallFocus(window.testLikeTile)")
    check_like(page, ".pic")
    assert not errors, errors


def check_rotation(page):
    page.route("**/*", static_file)
    page.goto(ORIGIN + "/?mode=direct")
    page.wait_for_function("SM.state === 'ready'")
    page.evaluate("""() => {
        document.documentElement.requestFullscreen = () => new Promise(() => {});
    }""")
    button = page.locator("#rotate")
    button.tap()
    assert page.evaluate("ROT.on && LAND && W > H")
    button.tap()
    assert page.evaluate("!ROT.on && !LAND && W < H")
    page.evaluate("""() => {
        document.documentElement.requestFullscreen = async () => {};
        screen.orientation.lock = () => new Promise(() => {});
    }""")
    button.tap()
    assert page.evaluate("ROT.on && LAND")
    page.locator("#upl").tap()
    with page.expect_file_chooser() as chooser:
        page.locator("#u-photo").tap()
    page.evaluate("document.dispatchEvent(new Event('fullscreenchange'))")
    assert page.evaluate("ROT.on && ROT.land && LAND")
    chooser.value.set_files({"name":"large.png", "mimeType":"image/png",
                             "buffer": SAMPLE + bytes(13 * 1024 * 1024)})
    page.wait_for_function("document.querySelector('#u-shot img')?.naturalWidth > 0")
    assert page.evaluate("ROT.on && LAND && !document.querySelector('#u-send').disabled")
    page.route("**/api/uploads", lambda req: req.fulfill(status=202, json={
        "data": {"id": 1, "immediately_visible": False, "message": "pending"}}))
    page.evaluate("delete document.documentElement.requestFullscreen")
    page.locator("#u-send").tap()
    page.wait_for_function("!!document.fullscreenElement && LAND", timeout=5000)
    page.wait_for_function("document.querySelector('#u-note').textContent === 'pending'")
    page.wait_for_function("!document.querySelector('#upl').classList.contains('open')")
    page.route("**/api/texts", lambda req: req.fulfill(status=202, json={
        "data": {"id": 2, "immediately_visible": False, "message": "text received"}}))
    page.locator("#upl").tap()
    page.locator("#u-text").tap()
    page.locator("#u-body").fill("圣诞快乐")
    page.evaluate("document.exitFullscreen()")
    page.wait_for_timeout(300)
    assert page.evaluate("!document.fullscreenElement && ROT.land && LAND")
    page.locator("#u-send").tap()
    page.wait_for_function("!!document.fullscreenElement && LAND", timeout=5000)
    page.wait_for_function("document.querySelector('#u-note').textContent === 'text received'")
    page.wait_for_timeout(900)
    page.set_viewport_size({"width": 844, "height": 390})
    page.wait_for_function("!ROT.on && ROT.land && LAND")
    page.evaluate("document.exitFullscreen()")
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_function("!ROT.land && !ROT.on && !LAND")


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("CHROMIUM_PATH"),
            args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        try:
            portrait = browser.new_page(viewport={"width": 390, "height": 844},
                                        is_mobile=True, has_touch=True)
            check_rotation(portrait)
            portrait.close()
            mobile = browser.new_page(viewport={"width": 844, "height": 390},
                                      is_mobile=True, has_touch=True, device_scale_factor=2)
            check(mobile)
            mobile.close()
            check_guest_album(browser.new_page(viewport={"width": 1080, "height": 720}))
            print("Frontend checks passed")
        finally:
            browser.close()
