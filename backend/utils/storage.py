"""
utils/storage.py —— 图片本地存储 + 类型/大小校验

设计：存储层抽象为「存文件 -> 返回可访问 URL」，将来换 OSS/S3 只改这个文件。
校验用「扩展名 + content-type + 文件头魔数 + Pillow 二次验证」多重保险，
满足 SRS 的「图片上传类型校验」安全要求。
"""
import io
import os
import uuid

from PIL import Image

import config


class ImageValidationError(Exception):
    """图片校验失败。"""
    pass


# 文件头魔数（magic number）
_MAGIC = {
    b"\xff\xd8\xff": ".jpg",            # JPEG
    b"\x89PNG\r\n\x1a\n": ".png",       # PNG
}


def _sniff_ext(data: bytes):
    for magic, ext in _MAGIC.items():
        if data.startswith(magic):
            return ext
    return None


def validate_image(filename: str, content_type: str, data: bytes):
    """
    校验单张图片，不通过则抛 ImageValidationError。
    返回规范化扩展名（.jpg / .png）。
    """
    # 1. 大小校验（先做，避免对超大文件做后续处理）
    if len(data) > config.MAX_IMAGE_SIZE:
        raise ImageValidationError(
            f"图片超过 {config.MAX_IMAGE_SIZE // (1024*1024)}MB 限制"
        )
    if len(data) == 0:
        raise ImageValidationError("图片内容为空")

    # 2. 扩展名校验
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in config.ALLOWED_IMAGE_EXTS:
        raise ImageValidationError("仅支持 .jpg / .png 格式")

    # 3. content-type 校验
    if content_type and content_type not in config.ALLOWED_IMAGE_MIME:
        raise ImageValidationError(f"不支持的图片类型：{content_type}")

    # 4. 文件头魔数校验
    sniffed = _sniff_ext(data)
    if sniffed is None:
        raise ImageValidationError("文件内容不是有效的 JPG/PNG 图片")

    # 5. Pillow 二次验证（确认能被正常解码）
    try:
        img = Image.open(io.BytesIO(data))
        img.verify()
    except Exception:
        raise ImageValidationError("图片已损坏或格式非法")

    # 统一 .jpeg -> .jpg
    return ".jpg" if sniffed == ".jpg" else sniffed


def save_image(data: bytes, ext: str) -> str:
    """
    保存图片到本地 uploads/，返回可通过 HTTP 访问的 URL 路径。
    URL 形如 /uploads/xxxx.jpg
    """
    fname = f"{uuid.uuid4().hex}{ext}"
    path = os.path.join(config.UPLOAD_DIR, fname)
    with open(path, "wb") as f:
        f.write(data)
    return f"/uploads/{fname}"


def delete_image(url: str):
    """根据 URL 删除本地图片文件（用于修改商品时替换旧图）。"""
    if not url or not url.startswith("/uploads/"):
        return
    fname = os.path.basename(url)
    if fname == "placeholder.png":   # 占位图不删
        return
    path = os.path.join(config.UPLOAD_DIR, fname)
    if os.path.exists(path):
        try:
            os.remove(path)
        except OSError:
            pass
