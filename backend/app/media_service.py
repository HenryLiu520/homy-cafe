from __future__ import annotations

import io
import uuid
from pathlib import Path
from typing import Any

from fastapi import HTTPException, UploadFile
from PIL import Image, ImageOps

from . import config

ALLOWED_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}


def _safe_unlink(path: Path) -> None:
    try:
        resolved = path.resolve()
        upload_root = config.UPLOAD_DIR.resolve()
        if str(resolved).startswith(str(upload_root)) and resolved.is_file():
            resolved.unlink()
    except Exception:
        pass


def _process_and_save(raw_bytes: bytes, original_filename: str, stem_override: str | None = None) -> dict[str, Any]:
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="上传的图片文件为空")
    if len(raw_bytes) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"图片大小超过限制（最大 {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB）")

    ext = Path(original_filename or "image.png").suffix.lower()
    if ext not in ALLOWED_EXTS:
        ext = ".png"

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
            width, height = img.size
            detected_format = (img.format or "PNG").lower()

            stem = stem_override or uuid.uuid4().hex
            raw_name = f"{stem}{ext}"
            webp_name = f"{stem}.webp"
            thumb_name = f"{stem}_thumb.webp"

            raw_path = config.RAW_DIR / raw_name
            webp_path = config.WEBP_DIR / webp_name
            thumb_path = config.THUMB_DIR / thumb_name

            config.ensure_directories()
            raw_path.write_bytes(raw_bytes)

            # Save main WebP (max 1600px)
            main_img = img.copy()
            main_img.thumbnail((config.WEBP_MAX_DIM, config.WEBP_MAX_DIM), Image.Resampling.LANCZOS)
            main_img.save(webp_path, format="WEBP", quality=85, method=4)

            # Save thumbnail WebP (max 360px)
            thumb_img = img.copy()
            thumb_img.thumbnail((config.THUMB_MAX_DIM, config.THUMB_MAX_DIM), Image.Resampling.LANCZOS)
            thumb_img.save(thumb_path, format="WEBP", quality=80, method=4)

            mime_map = {
                "jpeg": "image/jpeg",
                "jpg": "image/jpeg",
                "png": "image/png",
                "webp": "image/webp",
                "gif": "image/gif",
                "bmp": "image/bmp",
            }
            return {
                "original_filename": Path(original_filename or raw_name).name,
                "file_path": f"raw/{raw_name}",
                "webp_path": f"webp/{webp_name}",
                "thumb_path": f"thumbs/{thumb_name}",
                "mime_type": mime_map.get(detected_format, "image/png"),
                "width": width,
                "height": height,
                "size_bytes": len(raw_bytes),
            }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"无法解析图片文件：{exc}") from exc


async def save_uploaded_media(upload: UploadFile) -> dict[str, Any]:
    raw_bytes = await upload.read()
    return _process_and_save(raw_bytes, upload.filename or "upload.png")


async def replace_uploaded_media(upload: UploadFile, old_file: str, old_webp: str, old_thumb: str) -> dict[str, Any]:
    raw_bytes = await upload.read()
    # Save new files with a fresh stem first so failure never leaves dangling broken files
    meta = _process_and_save(raw_bytes, upload.filename or "upload.png")
    for rel in (old_file, old_webp, old_thumb):
        if rel:
            _safe_unlink(config.UPLOAD_DIR / rel)
    return meta


MEDIA_PRESETS: dict[str, tuple[int, int]] = {
    "slide": (1200, 750),     # 16:10 horizontal banner photo slot (~220x140 on 27" screen)
    "featured": (960, 640),   # 3:2 horizontal category hero card slot (~135x93 on 27" screen)
    "item": (600, 600),       # 1:1 square item thumbnail slot
}


def describe_aspect(width: int, height: int) -> str:
    if width <= 0 or height <= 0:
        return "未知尺寸"
    ratio = width / height
    if ratio >= 1.15:
        orient = "横图"
    elif ratio <= 0.87:
        orient = "竖图"
    else:
        orient = "方图"
    return f"{width}×{height}（比例 {ratio:.2f}，{orient}）"


def crop_media_to_preset(
    file_path: str,
    webp_path: str,
    thumb_path: str,
    preset: str = "featured",
    focus_y: str = "center",
) -> dict[str, Any]:
    """Re-generate webp & square thumb from untouched raw original using fixed aspect preset."""
    if preset not in MEDIA_PRESETS:
        raise ValueError(f"不支持的裁剪规格: {preset}（可选 slide / featured / item）")
    raw_full = config.UPLOAD_DIR / file_path
    webp_full = config.UPLOAD_DIR / webp_path
    thumb_full = config.UPLOAD_DIR / thumb_path
    if not raw_full.is_file():
        raise FileNotFoundError("原始图片文件不存在，无法重新裁剪")

    target_w, target_h = MEDIA_PRESETS[preset]
    cy = {"top": 0.2, "center": 0.5, "bottom": 0.8}.get(focus_y, 0.5)

    with Image.open(raw_full) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA" if "A" in img.getbands() else "RGB")

        fitted = ImageOps.fit(img, (target_w, target_h), method=Image.Resampling.LANCZOS, centering=(0.5, cy))
        fitted.save(webp_full, format="WEBP", quality=86, method=4)

        thumb_fitted = ImageOps.fit(img, (config.THUMB_MAX_DIM, config.THUMB_MAX_DIM), method=Image.Resampling.LANCZOS, centering=(0.5, cy))
        thumb_fitted.save(thumb_full, format="WEBP", quality=82, method=4)

    return {
        "preset": preset,
        "width": target_w,
        "height": target_h,
        "focus_y": focus_y,
        "aspect_label": describe_aspect(target_w, target_h),
    }


def delete_media_files(file_path: str, webp_path: str, thumb_path: str) -> None:
    for rel in (file_path, webp_path, thumb_path):
        if rel:
            _safe_unlink(config.UPLOAD_DIR / rel)


def serialize_media_row(row: Any, ref_count: int | None = None) -> dict[str, Any]:
    updated = row["updated_at"]
    ver = str(updated).replace(" ", "T")
    data: dict[str, Any] = {
        "id": row["id"],
        "title": row["title"],
        "usage_type": row["usage_type"],
        "original_filename": row["original_filename"],
        "mime_type": row["mime_type"],
        "width": row["width"],
        "height": row["height"],
        "size_bytes": row["size_bytes"],
        "raw_url": f"/uploads/{row['file_path']}?v={ver}",
        "webp_url": f"/uploads/{row['webp_path']}?v={ver}",
        "thumb_url": f"/uploads/{row['thumb_path']}?v={ver}",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    if ref_count is not None:
        data["ref_count"] = ref_count
    return data
