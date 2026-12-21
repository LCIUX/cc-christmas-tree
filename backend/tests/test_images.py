"""图片流水线的单元测试（不起 HTTP、不连库）。

这些用例是整套里最值钱的：它们直接钉住"元数据必须被剥掉"和
"格式校验按内容而不是扩展名"这两条承诺，而这两条一旦回退，
公开站点上就会出现别人的定位信息。
"""
from __future__ import annotations

import io

import pytest
from PIL import Image, features

from backend.core import errors
from backend.core.config import Settings
from backend.tests import helpers
from backend.utils import images


@pytest.fixture(autouse=True)
def _默认像素上限():
    """Image.MAX_IMAGE_PIXELS 是进程级全局（Pillow 只有这一个开关）。

    上一个用例改了它不会自己复原，所以每条用例前后都拨回配置默认值，
    否则会出现"单跑一条绿、整跑一条红"这种最难查的现象。
    """
    images.configure_limits(Settings().image_max_pixels)
    yield
    images.configure_limits(Settings().image_max_pixels)


def test_重编码为_webp_且长边受限():
    out = helpers.images_process(helpers.make_image(3000, 1200), Settings(image_max_side=1600))
    assert max(out.width, out.height) == 1600
    assert out.source_format == "JPEG"
    img = Image.open(io.BytesIO(out.main_bytes))
    assert img.format == "WEBP"


def test_默认大图与缩略图的尺寸和质量(monkeypatch):
    from backend.core.config import load_settings

    for key in ("IMAGE_MAX_SIDE", "WEBP_QUALITY", "THUMB_MAX_SIDE"):
        monkeypatch.delenv(key, raising=False)
    calls = []
    encode = images._encode

    def record(img, quality):
        calls.append((img.size, quality))
        return encode(img, quality)

    monkeypatch.setattr(images, "_encode", record)
    images.process(helpers.make_image(2400, 1800), load_settings())
    assert calls == [((1920, 1440), 85), ((480, 360), 72)]


def test_sha1_是内容哈希_同内容同哈希():
    raw = helpers.make_image(700, 500, fmt="PNG")
    a = helpers.images_process(raw, Settings())
    b = helpers.images_process(raw, Settings())
    assert a.sha1 == b.sha1 and len(a.sha1) == 40
    assert a.thumb_bytes != a.main_bytes


def test_缩略图不超过设定尺寸_且比主图小():
    out = helpers.images_process(helpers.make_image(1200, 900), Settings(thumb_max_side=240))
    assert max(out.thumb_width, out.thumb_height) <= 240
    assert out.thumb_size < out.main_size


def test_重编码不留身份信息():
    """测试图带 Model/Software/DateTime；服务端重编码时不传 exif，输出就该是干净的。

    只验"标签没了"这一件事——具体是机型还是 GPS 走的是同一条代码路径。
    """
    raw = helpers.make_image(800, 600, metadata=True, salt=1)
    # 先确认样本本身真的带着那些东西，否则这条测试等于没测
    probe = Image.open(io.BytesIO(raw))
    assert str(probe.getexif().get(0x0110)).startswith("Should-Be-Gone")

    out = helpers.images_process(raw, Settings())
    assert helpers.metadata_leak(out.main_bytes) == []
    assert helpers.metadata_leak(out.thumb_bytes) == []


def test_exif_方向被烘进像素():
    """竖着拍但 EXIF 标了 rotate 的图：输出尺寸必须已经转好，前端不用再猜。"""
    raw = helpers.make_rotated_jpeg(400, 200, orientation=6)
    out = helpers.images_process(raw, Settings(image_min_side=64, thumb_max_side=160))
    assert (out.width, out.height) == (200, 400)
    assert (out.thumb_width, out.thumb_height) == (80, 160)
    for encoded in (out.main_bytes, out.thumb_bytes):
        img = Image.open(io.BytesIO(encoded))
        assert 0x0112 not in img.getexif()
        assert img.getpixel((10, 10))[0] > 200
        assert img.getpixel((10, img.height - 10))[0] < 20


def test_透明通道保留():
    out = helpers.images_process(helpers.make_transparent_png(), Settings(thumb_max_side=160))
    for encoded in (out.main_bytes, out.thumb_bytes):
        assert Image.open(io.BytesIO(encoded)).mode == "RGBA"
    assert out.had_alpha is True


def test_png_透明色键在缩放后仍透明():
    img = Image.new("RGB", (500, 300), "white")
    img.paste("blue", (250, 0, 500, 300))
    buf = io.BytesIO()
    img.save(buf, format="PNG", transparency=(255, 255, 255))
    out = images.process(buf.getvalue(), Settings(image_max_side=400, thumb_max_side=200))
    assert out.had_alpha
    for encoded in (out.main_bytes, out.thumb_bytes):
        img = Image.open(io.BytesIO(encoded))
        assert img.getpixel((10, 10))[3] == 0
        assert img.getpixel((img.width - 10, 10))[3] == 255


@pytest.mark.skipif(not features.check("avif"), reason="当前 Pillow 缺少 AVIF 编解码器")
def test_avif_可由_pillow_直接转为_webp():
    raw = helpers.make_image(320, 240, fmt="AVIF")
    out = images.process(raw, Settings(thumb_max_side=160))
    assert out.source_format == "AVIF"
    assert Image.open(io.BytesIO(out.main_bytes)).size == (320, 240)
    assert Image.open(io.BytesIO(out.thumb_bytes)).size == (160, 120)


def test_avif_不可用时提示正确格式(monkeypatch):
    monkeypatch.setattr(features, "check", lambda name: False)
    with pytest.raises(errors.UnsupportedMediaType) as exc:
        images.process(b"\x00\x00\x00\x18ftypavif\x00\x00\x00\x00", Settings())
    assert "AVIF" in exc.value.message and "HEIC" not in exc.value.message


def test_动图只取第一帧():
    gif = helpers.make_animated_gif()
    out = helpers.images_process(gif, Settings())
    img = Image.open(io.BytesIO(out.main_bytes))
    assert getattr(img, "n_frames", 1) == 1


def test_按内容判断格式_扩展名不算数():
    with pytest.raises(errors.UnsupportedMediaType):
        helpers.images_process(b"\x00\x01\x02 definitely not an image", Settings())


def test_魔数嗅探各自的归属():
    cases = {
        helpers.make_image(200, 200): "JPEG",
        helpers.make_transparent_png(200): "PNG",
        helpers.make_animated_gif(2, 200): "GIF",
        b"RIFF\x00\x00\x00\x00WEBPVP8 ": "WEBP",
        b"<svg xmlns='x'><script/></svg>": "SVG",
        b"%PDF-1.4\n": "PDF",
        b"II*\x00\x00\x00": "TIFF",
        b"\x00\x00\x00\x18ftypavif\x00\x00\x00\x00": "AVIF",
        b"random junk": None,
    }
    for raw, expected in cases.items():
        assert images.sniff_format(raw) == expected, (raw[:16], expected)


def test_svg_明确拒绝_并且说清为什么():
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    with pytest.raises(errors.UnsupportedMediaType) as exc:
        helpers.images_process(svg, Settings())
    assert "SVG" in exc.value.message


def test_small_image_keeps_original_size():
    out = helpers.images_process(helpers.make_image(64, 40), Settings())
    assert (out.width, out.height) == (64, 40)


def test_太小的图拒收_并给人话提示():
    with pytest.raises(errors.Unprocessable) as exc:
        helpers.images_process(helpers.make_image(64, 40), Settings(image_min_side=128))
    assert "128" in exc.value.message


def test_字节超限在解码前就挡掉():
    raw = helpers.make_image(600, 400) + b"\x00" * 5000
    with pytest.raises(errors.PayloadTooLarge):
        helpers.images_process(raw, Settings(max_upload_bytes=4096))


def test_像素超限算解压炸弹():
    raw = helpers.make_image(1200, 1000)
    # 阈值是进程级全局，只能这样显式设；autouse 夹具负责之后拨回去
    images.configure_limits(200_000)
    try:
        with pytest.raises(errors.PayloadTooLarge):
            helpers.images_process(raw, Settings(image_max_pixels=200_000))
    finally:
        images.configure_limits(Settings().image_max_pixels)
