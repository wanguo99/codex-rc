"""Accept only bounded in-memory raster image inputs; never accept remote URLs or paths."""

from __future__ import annotations

import base64
import io
import re

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_IMAGE = 1_000_000
MAX_PIXELS = 4_000_000
DATA_URL = re.compile(r"^data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=]+)$")


def image_inputs(values: list[str]) -> list[dict]:
    images = []
    for value in values:
        match = DATA_URL.fullmatch(value)
        if not match:
            raise ValueError("只支持 PNG、JPEG、WebP 图片数据。")
        try:
            raw = base64.b64decode(match.group(2), validate=True)
            if not raw or len(raw) > MAX_IMAGE:
                raise ValueError("图片过大。")
            with Image.open(io.BytesIO(raw)) as image:
                if (
                    image.format != {"png": "PNG", "jpeg": "JPEG", "webp": "WEBP"}[match.group(1)]
                    or image.width * image.height > MAX_PIXELS
                    or getattr(image, "n_frames", 1) != 1
                ):
                    raise ValueError("图片尺寸、类型或帧数不支持。")
                image = ImageOps.exif_transpose(image).convert("RGB")
                out = io.BytesIO()
                image.save(out, format="JPEG", quality=90, optimize=True)
                encoded = out.getvalue()
                for quality in (78, 65, 50):
                    if len(encoded) <= MAX_IMAGE:
                        break
                    out.seek(0)
                    out.truncate()
                    image.save(out, format="JPEG", quality=quality, optimize=True)
                    encoded = out.getvalue()
            if len(encoded) > MAX_IMAGE:
                raise ValueError("转换后的图片过大。")
        except (ValueError, UnidentifiedImageError, OSError, Image.DecompressionBombError):
            raise ValueError("图片无效或超过大小限制。") from None
        images.append(
            {"type": "image", "url": "data:image/jpeg;base64," + base64.b64encode(encoded).decode()}
        )
    return images
