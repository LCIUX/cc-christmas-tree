"""浏览器回归测试。安装 playwright 和 chromium 后运行 python dev/check_frontend.py。
所有页面和接口请求都在本机拦截，不连接开发库或外部服务器。
"""
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

SITE = Path(__file__).resolve().parents[1] / "frontend"
ORIGIN = "http://tree.test"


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
        if path == "/api/texts":
            public = req.request.post_data_json["text"] == "public"
            return req.fulfill(status=201 if public else 202, json={"data": {
                "id": 42, "immediately_visible": public, "message": "ok" if public else "pending"
            }})
        if path in ("/thumb.webp", "/full.webp"):
            requests.append(path)
            if len(requests) == 1:
                return req.fulfill(status=503, body="retry")
            return req.fulfill(path=SITE / "assets/photos/p01.webp", content_type="image/webp")
        if path == "/api/submissions" and "kind=image" in url.query:
            return req.fulfill(json={"data": photos, "meta": {}})
        if path.startswith("/api"):
            return req.fulfill(json={"data": [], "meta": {}})
        file = (SITE / (path.lstrip("/") or "index.html")).resolve()
        if not file.is_relative_to(SITE) or not file.is_file():
            return req.fulfill(status=404, body="")
        return req.fulfill(path=file)

    page.route("**/*", route)
    page.goto(ORIGIN + "/?mode=direct", wait_until="domcontentloaded")
    assert not errors, errors
    wait = page.wait_for_function
    js = page.evaluate
    wait("window.__dbg?.gl && GL.photoState.loaded > 10")
    assert js("SPLIT && LAND && GL.photoCount() === X.photos.length")
    js("goStage(1)")
    wait("MODE.phase > .95")
    assert page.locator("#nextHint").is_visible()

    # 仅用当前已经有纹理且在画面内的一格，模拟换图首次失败、随后成功。
    js("""() => {
      for (let id=1; id<500; id++){
        ROTA._t.setPool([{id, key:'sub:'+id, thumb:'/thumb.webp', src:'/full.webp'}]);
        const i = ROTA._t.plan(PHOTOS.length).findIndex(Boolean);
        if (i >= 0 && GL.photoAt(i).hasTex && GL.photoAt(i).onScreen){
          window.slot = i;
          ROTA._t.apply();
          return;
        }
      }
      throw Error('no visible slot');
    }""")
    wait("GL.photoAt(slot).pending === '/thumb.webp'")
    assert js("PHOTOS[slot].src === PHOTO_LIST[slot].src")
    wait("GL.photoAt(slot).src === '/thumb.webp'")
    assert requests == ["/thumb.webp", "/thumb.webp"]
    assert js("PHOTOS[slot].src === '/full.webp'")
    js("GL.focusPhoto(slot)")
    wait("!!focusImg(slot) && GL.focusMix > .8")
    assert requests[-1] == "/full.webp"
    js("ROTA._t.tick()")
    assert js("GL.photoAt(slot).src === '/thumb.webp'")
    js("GL.focusPhoto(-1)")
    wait("PHOTOS[slot].src === PHOTO_LIST[slot].src")
    js("ROTA.announce({id:900,src:'/full.webp',thumb:'/thumb.webp'})")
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
                   "image": {"url": "/full.webp", "thumb_url": "/thumb.webp"}}
                  for i in range(100, 20, -1))
    js("ROTA._t.tick()")
    wait("WALL.items.flat().filter(it=>it.thumb).length===80")
    assert js("WALL.items.map(col=>col.filter(it=>it.i!=null).map(it=>it.i))") == original
    assert js("WALL.items.every(col=>col.filter(it=>it.thumb).length===20)")
    assert page.locator("#wall .tile").count() == count
    js("ROTA.announce({id:101,src:'/full.webp',thumb:'/thumb.webp',date:'2026-12-15'})")
    wait("WALL.tileEls[2].some(t=>t.__it?.key==='sub:101')")
    assert js("""() => {
      const t=WALL.tileEls[2].find(t=>t.__it.key==='sub:101');
      const r=t.getBoundingClientRect();
      wallTap(r.left+r.width/2,r.top+r.height/2);
      return t.querySelector('img').src.endsWith('/thumb.webp') && WALL.focus===t;
    }""")
    wait("document.querySelector('#wfocus img').src.endsWith('/full.webp')")
    assert page.locator("#wfocus .cap").text_content() == "2026-12-15"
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
      const tile = WALL.tileEls[3].find(t=>{
        const r=t.getBoundingClientRect();
        return t.__it.txt && r.top > 0 && r.bottom < H;
      });
      const r=tile.getBoundingClientRect();
      const picked=wallPick(r.left+r.width/2,r.top+r.height/2);
      wallFocus(picked);
      return picked===tile && document.querySelector('#wfocus .bd').textContent===tile.__it.text;
    }""")
    page.keyboard.press("Escape")
    assert js("!WALL.focus")
    print("wall tiles", count, "elements", page.locator("#wall *").count())
    page.set_viewport_size({"width": 390, "height": 844})
    wait("!LAND && MODE.wall < .02")
    js("goStage(0)")
    wait("MODE.phase === 0")
    assert not errors, errors


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("CHROMIUM_PATH"),
            args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        try:
            check(browser.new_page(viewport={"width": 844, "height": 390},
                                   is_mobile=True, has_touch=True, device_scale_factor=2))
            print("Frontend checks passed")
        finally:
            browser.close()
