"""图片流水线：嗅格式 → 解码 → 去元数据重编码 → 内容寻址。

同步函数，由 services 层放线程池里调（Pillow 是 CPU 密集，
直接在事件循环里跑会把并发请求全拖住）。

三条硬要求：
  1. 只留像素。exif_transpose 把方向烘进像素，重编码时不带任何元数据，
     手机原图里的 GPS / 机型 / 拍摄时间一律到不了公网站点。
  2. 一律转 WebP。格式统一，前端才好写；尺寸可预测；动画图只取首帧。
  3. sha1 取的是**编码后的字节**，所以同一内容永远同一 URL，缓存需复验可见性。
"""
from __future__ import annotations

import hashlib
import io

from PIL import Image, ImageOps, UnidentifiedImageError, features

from backend.core import errors
from backend.core.config import Settings
from backend.models.media import EncodedImage

# HEIC/HEIF 通过可选插件注册一次，AVIF 使用 Pillow 独立的解码器。
try:
    from pillow_heif import register_heif_opener
except (ImportError, OSError):
    pass
else:
    register_heif_opener()

_THUMB_WEBP_QUALITY = 72
_ACCEPTED = {"JPEG", "PNG", "WEBP", "GIF", "BMP", "HEIF", "HEIC", "AVIF"}

# 明确挡在门外：SVG 能内嵌脚本，TIFF/MPO/PDF 常被当载体
_REJECTED_HINT = {
    "SVG": "不支持 SVG（里面可以内嵌脚本）",
    "PDF": "不支持 PDF",
    "TIFF": "不支持 TIFF，请导出为 JPG / PNG",
    "MPO": "不支持多帧 MPO（手机连拍格式），请导出单张 JPG",
}

# 自己嗅魔数，而不是等 Pillow 报"格式未知"再翻译。
# 原因很实际：实测 Pillow 12 对不认识的字节会在 Image.open() 内部
# 就用猜出来的尺寸做解压炸弹检查（28 字节乱码被"算"成 6 亿像素并抛错），
# 依赖异常顺序会把"这不是图片"误报成"图片太大"。先认内容，再谈大小。
_MAGIC = [
    (b"\xff\xd8\xff", "JPEG"),
    (b"\x89PNG\r\n\x1a\n", "PNG"),
    (b"GIF87a", "GIF"),
    (b"GIF89a", "GIF"),
    (b"BM", "BMP"),
    (b"%PDF", "PDF"),
    (b"II*\x00", "TIFF"),
    (b"MM\x00*", "TIFF"),
]
_FTYP_BRANDS = {b"heic": "HEIC", b"heix": "HEIC", b"mif1": "HEIF",
                b"msf1": "HEIF", b"avif": "AVIF", b"avis": "AVIF"}


def sniff_format(raw: bytes) -> str | None:
    """返回 JPEG / PNG / WEBP / GIF / BMP / HEIC / HEIF / AVIF / SVG / PDF / TIFF / MPO，认不出给 None。"""
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "WEBP"
    head = raw[:512].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if head.startswith(b"<svg") or (head.startswith(b"<") and b"<svg" in head):
        return "SVG"
    for prefix, name in _MAGIC:
        if raw.startswith(prefix):
            # Apple 的 MPO 本质是"多帧 JPEG"，文件头跟 JPEG 一模一样
            if name == "JPEG" and b"MPF\x00" in raw[:4096]:
                return "MPO"
            return name
    if raw[4:8] == b"ftyp":
        return _FTYP_BRANDS.get(raw[8:12].lower(), "HEIF")
    return None


def configure_limits(max_pixels: int) -> None:
    """把解压炸弹上限设进 Pillow 的全局变量。进程级设一次，别每次请求都改。

    两个必须在全局层面解决的理由：
      1. Pillow 只有这一个开关（`Image.MAX_IMAGE_PIXELS`），没有 per-call 参数；
      2. 我们在 anyio 线程池里跑解码，多个请求同时改同一个全局就是数据竞争，
         A 请求的小阈值可能让 B 请求的正常图被判成炸弹（反过来也一样）。
    Pillow 在 1 倍阈值只告警、2 倍才报错，所以要设成目标值的一半，
    报错点才正好落在 IMAGE_MAX_PIXELS 上。
    """
    Image.MAX_IMAGE_PIXELS = max(1, max_pixels // 2)


def current_pixel_cap() -> int:
    """当前生效的像素上限（给 healthz / 自检用，别拿全局变量当猜测量）。"""
    return (Image.MAX_IMAGE_PIXELS or 0) * 2


def process(raw: bytes, s: Settings) -> EncodedImage:
    """校验并重编码。同步执行，调用方负责放线程池。"""
    if not raw:
        raise errors.Unprocessable("图片内容为空")
    if len(raw) > s.max_upload_bytes:
        raise errors.PayloadTooLarge(
            f"图片太大了，上限 {s.max_upload_bytes // (1024 * 1024)} MB",
            detail={"bytes": len(raw), "limit": s.max_upload_bytes},
        )

    img = _decode(raw, s)
    source_format = sniff_format(raw) or (img.format or "").upper()

    ImageOps.exif_transpose(img, in_place=True)
    if min(img.size) < s.image_min_side:
        raise errors.Unprocessable(
            f"图片太小了，最短边至少要 {s.image_min_side}px",
            detail={"size": list(img.size), "min_side": s.image_min_side},
        )

    # 同模式 convert 仍会复制整幅图。主图编码完成后复用像素缓冲继续缩小。
    has_alpha = "A" in img.getbands() or "transparency" in img.info
    mode = "RGBA" if has_alpha else "RGB"
    if img.mode != mode:
        img = img.convert(mode)
    img.thumbnail((s.image_max_side, s.image_max_side), Image.LANCZOS)
    width, height = img.size
    main_bytes = _encode(img, s.webp_quality)

    img.thumbnail((s.thumb_max_side, s.thumb_max_side), Image.LANCZOS)
    thumb_bytes = _encode(img, _THUMB_WEBP_QUALITY)

    return EncodedImage(
        sha1=hashlib.sha1(main_bytes).hexdigest(),
        main_bytes=main_bytes,
        thumb_bytes=thumb_bytes,
        width=width,
        height=height,
        thumb_width=img.width,
        thumb_height=img.height,
        source_format=source_format,
        source_bytes=len(raw),
        had_alpha=has_alpha,
    )


def _bomb_detail(s: Settings) -> dict:
    """报错里同时给"配置值"和"Pillow 实际生效值"。
    两者不一致（多半是别处调过 configure_limits）时，光看一个数会查歪。"""
    return {"max_pixels": s.image_max_pixels, "effective_cap": current_pixel_cap()}


def _decode(raw: bytes, s: Settings) -> Image.Image:
    fmt = sniff_format(raw)
    if fmt is None:
        raise errors.UnsupportedMediaType(
            "这不是一个能打开的图片文件（按内容判断，不看文件名后缀）")
    if fmt in _REJECTED_HINT:
        raise errors.UnsupportedMediaType(_REJECTED_HINT[fmt])
    if fmt not in _ACCEPTED:
        raise errors.UnsupportedMediaType(f"不支持的图片格式 {fmt}")
    if fmt == "AVIF" and not features.check("avif"):
        raise errors.UnsupportedMediaType(
            "当前服务暂不支持 AVIF，请转成 JPG 或 PNG 再上传")

    # Image.open() 自己就会做解压炸弹检查（读头部拿到尺寸以后立刻判），
    # 所以这两步都得接 DecompressionBombError——它不是 OSError 的子类，
    # 只写 except OSError 的话它会一路穿透成 500。
    try:
        img = Image.open(io.BytesIO(raw))
    except UnidentifiedImageError:
        # 部分 AVIF 也使用 mif1 容器，先让 Pillow 尝试解码再判断插件缺失。
        if fmt in ("HEIC", "HEIF") and "HEIF" not in Image.OPEN:
            raise errors.UnsupportedMediaType(
                "当前服务暂不支持 HEIC/HEIF，请转成 JPG 或 PNG 再上传")
        raise errors.UnsupportedMediaType("图片内容读不出格式，可能已损坏")
    except Image.DecompressionBombError as exc:
        raise errors.PayloadTooLarge(
            "图片像素过大，请缩小后再上传", detail=_bomb_detail(s)) from exc
    except OSError as exc:
        raise errors.Unprocessable("图片文件读不出来", detail={"why": str(exc)[:200]})

    try:
        img.load()
    except Image.DecompressionBombError as exc:
        raise errors.PayloadTooLarge(
            "图片像素过大，请缩小后再上传", detail=_bomb_detail(s)) from exc
    except OSError as exc:
        raise errors.Unprocessable("图片解码到一半失败，文件可能不完整",
                                   detail={"why": str(exc)[:200]})

    if getattr(img, "n_frames", 1) > 1:             # 动画 GIF / 动图 WebP：只取首帧
        img.seek(0)
    return img


def _encode(img: Image.Image, quality: int) -> bytes:
    buf = io.BytesIO()
    # 刻意不传 exif= / icc_profile=：Pillow 不传就不会写，元数据到此为止
    img.save(buf, format="WEBP", quality=quality, method=6)
    return buf.getvalue()
