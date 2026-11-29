"""Product image processing: validate, fix orientation, resize, store as WebP."""

import io
from dataclasses import dataclass
from uuid import uuid4

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.storage import UploadRejected, public_storage, storage, validate_upload

FULL_MAX = 1600
THUMB_MAX = 480
Image.MAX_IMAGE_PIXELS = 40_000_000  # refuse decompression bombs


@dataclass
class StoredImage:
    key_full: str
    key_thumb: str
    width: int
    height: int


def _webp(img: Image.Image, max_side: int, quality: int) -> tuple[bytes, Image.Image]:
    copy = img.copy()
    copy.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    copy.save(buf, "WEBP", quality=quality, method=4)
    return buf.getvalue(), copy


def process_product_image(data: bytes, prefix: str) -> StoredImage:
    content_type, _ = validate_upload(data)
    if content_type == "application/pdf":
        raise UploadRejected("Product photos must be JPG, PNG or WEBP images.")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise UploadRejected("We couldn't read that image. Try another file.") from None
    img = ImageOps.exif_transpose(img)  # phone photos come rotated via EXIF
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
    if min(img.size) < 200:
        raise UploadRejected("Images must be at least 200 by 200 pixels.")

    name = uuid4().hex
    full, full_img = _webp(img, FULL_MAX, 82)
    thumb, _ = _webp(img, THUMB_MAX, 78)
    return StoredImage(
        key_full=public_storage.save(prefix, full, "webp", name=f"{name}"),
        key_thumb=public_storage.save(prefix, thumb, "webp", name=f"{name}_thumb"),
        width=full_img.width,
        height=full_img.height,
    )


def delete_product_image(key_full: str, key_thumb: str) -> None:
    public_storage.delete(key_full)
    public_storage.delete(key_thumb)


def process_chat_image(data: bytes, prefix: str) -> str:
    """Validate and re-encode a chat photo (which also strips EXIF data such as GPS location).
    Stored privately; returns the storage key."""
    content_type, _ = validate_upload(data)
    if content_type == "application/pdf":
        raise UploadRejected("Send a JPG, PNG or WEBP photo.")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise UploadRejected("We couldn't read that image. Try another file.") from None
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
    encoded, _ = _webp(img, FULL_MAX, 80)
    return storage.save(prefix, encoded, "webp")
