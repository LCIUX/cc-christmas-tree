"""测试用的造数据工具。"""
from __future__ import annotations

import io

from PIL import Image
from PIL.Image import Exif


def make_image(width: int = 640, height: int = 400, *, metadata: bool = False,
               fmt: str = "JPEG", quality: int = 90, salt: int = 0) -> bytes:
    """造一张带条纹的测试图。

    不用纯色：纯色会被判成"没有内容"的嫌疑图，而且压缩后字节数太稳定。

    salt 决定条纹相位。**为什么需要它**：服务端算的是"重编码后的内容哈希"，
    两张只差 EXIF 的图会得到同一个 sha1（元数据本来就要被剥掉，这是设计使然）。
    测试里如果到处用同一张默认图，去重逻辑就会让后面的用例莫名其妙撞上前面用例
    已经通过的图——那不是 bug，是测试自己没把内容区分开。
    """
    img = Image.new("RGB", (width, height))
    px = img.load()
    for y in range(height):
        for x in range(0, width, 4):
            px[x, y] = ((x * 7 + y * 3 + salt * 11) % 256,
                        (x * 3 + salt * 5) % 256,
                        (y * 5 + salt * 7) % 256)
    buf = io.BytesIO()
    if metadata:
        img.save(buf, format=fmt, quality=quality, exif=_sample_exif(salt))
    else:
        img.save(buf, format=fmt, quality=quality)
    return buf.getvalue()


_SEQ = {"n": 0}


def unique_image(*args, **kw) -> bytes:
    """内容每次都不同的图，给"这只是一张普通图"的用例用。

    必须允许位置参数（width, height），否则调用点从 make_image 换过来就得全改写。
    """
    _SEQ["n"] += 1
    kw.setdefault("salt", _SEQ["n"])
    return make_image(*args, **kw)


def make_transparent_png(size: int = 400) -> bytes:
    img = Image.new("RGBA", (size, size), (255, 0, 0, 0))
    px = img.load()
    for y in range(size):
        for x in range(0, size, 3):
            px[x, y] = (0, 120, 255, 255)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _sample_exif(salt: int = 0) -> Exif:
    """带一点身份信息（机型、软件、时间）的 JPEG。

    只要证明"重编码不会把 EXIF 带过去"就够了，所以用最普通的字符串标签——
    不折腾 GPS IFD：要构造合法的 GPS Rational 得引 IFDRational，
    而它证明的行为和机型标签是同一条代码路径（save 时不传 exif）。
    """
    exif = Exif()
    exif[0x0110] = f"Should-Be-Gone Model {salt}"     # Model
    exif[0x0131] = "Should-Be-Gone Software"          # Software
    exif[0x0132] = f"2026:12:10 08:00:{salt % 60:02d}"  # DateTime
    return exif


def images_process(raw: bytes, settings):
    """直接调 utils 层的流水线（单元测试用，绕开 HTTP 与数据库）。"""
    from backend.utils import images
    return images.process(raw, settings)


def make_rotated_jpeg(width: int = 400, height: int = 200, *, orientation: int = 6) -> bytes:
    """带 Orientation 标记的 JPEG：orientation=6 = "把它右转 90° 才是正的"。

    手机竖拍的照片十有八九长这样，所以这条不是偏门用例——
    方向必须烘进像素，否则前端拿到的图是躺着的。
    """
    img = Image.new("RGB", (width, height))
    px = img.load()
    for y in range(height):
        for x in range(width):
            px[x, y] = (255 if x < width // 2 else 0, 0, 0)      # 左半白，转完能看出方向
    exif = Exif()
    exif[0x0112] = orientation                                    # 0x0112 = Orientation
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif)
    return buf.getvalue()


def make_animated_gif(frames: int = 3, size: int = 300) -> bytes:
    imgs = []
    for i in range(frames):
        img = Image.new("RGB", (size, size), (i * 60 % 256, 90, 150))
        px = img.load()
        for y in range(0, size, 6):
            px[(y + i * 20) % size, y] = (255, 255, 255)
        imgs.append(img)
    buf = io.BytesIO()
    imgs[0].save(buf, format="GIF", save_all=True, append_images=imgs[1:],
                 duration=200, loop=0)
    return buf.getvalue()


def metadata_leak(webp_bytes: bytes) -> list[str]:
    """打开重编码结果，看还有哪些身份信息没剥掉。"""
    img = Image.open(io.BytesIO(webp_bytes))
    exif = img.getexif()
    leaks = []
    for tag in (0x010F, 0x0110, 0x0131, 0x0132):     # Make/Model/Software/DateTime
        if exif.get(tag):
            leaks.append(f"ifd:{tag}")
    if img.info.get("icc_profile"):
        leaks.append("icc_profile")
    return leaks


def upload_image(client, *, image: bytes | None = b"", nickname: str | None = None,
                 headers: dict | None = None, filename: str = "p.jpg",
                 content_type: str = "image/jpeg"):
    """POST /api/uploads（multipart）。image=None 表示"这个字段不带"。"""
    data = {"nickname": nickname} if nickname is not None else None
    files = {"image": (filename, image, content_type)} if image is not None else None
    return client.post("/api/uploads", data=data, files=files, headers=headers)


def upload_text(client, *, text: str | None = "圣诞快乐", nickname: str | None = None,
                headers: dict | None = None, raw: dict | None = None):
    """POST /api/texts（JSON）。传 raw 可以故意发一个不合法的 body。"""
    body = raw if raw is not None else {
        k: v for k, v in (("text", text), ("nickname", nickname)) if v is not None
    }
    return client.post("/api/texts", json=body, headers=headers)


def approve(client, admin, item_id: int) -> dict:
    resp = client.post(f"/api/admin/submissions/{item_id}/approve", headers=admin)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def reject(client, admin, item_id: int, reason: str | None = None) -> dict:
    resp = client.post(f"/api/admin/submissions/{item_id}/reject", headers=admin,
                       json={"reason": reason} if reason else None)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def sha1_from_url(url: str) -> str:
    tail = url.rsplit("/", 1)[1]
    return tail.split(".")[0]
