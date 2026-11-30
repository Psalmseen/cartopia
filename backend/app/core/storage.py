"""File storage. Local disk for now; an S3/Cloudinary backend can implement the same interface.

Files are private: they're only ever streamed through authorised endpoints, never by public URL.
"""

from pathlib import Path
from uuid import uuid4

from app.core.config import settings

# Allowed upload types, detected from file content (magic bytes), not the client's claim.
_SIGNATURES: list[tuple[bytes, int, str, str]] = [
    (b"\xff\xd8\xff", 0, "image/jpeg", "jpg"),
    (b"\x89PNG\r\n\x1a\n", 0, "image/png", "png"),
    (b"%PDF-", 0, "application/pdf", "pdf"),
    (b"WEBP", 8, "image/webp", "webp"),
]


class UploadRejected(ValueError):
    pass


def sniff_type(data: bytes) -> tuple[str, str]:
    for sig, offset, mime, ext in _SIGNATURES:
        if data[offset : offset + len(sig)] == sig:
            return mime, ext
    raise UploadRejected("Unsupported file type. Upload a JPG, PNG, WEBP or PDF.")


class LocalStorage:
    def __init__(self, root: str) -> None:
        self.root = Path(root).resolve()

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("Invalid storage key")
        return path

    def save(self, prefix: str, data: bytes, ext: str, name: str | None = None) -> str:
        key = f"{prefix}/{name or uuid4().hex}.{ext}"
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return key

    def path_for(self, key: str) -> Path:
        return self._path(key)

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


_VIDEO_SIGNATURES: list[tuple[bytes, int, str, str]] = [
    (b"ftypqt", 4, "video/quicktime", "mov"),
    (b"ftyp", 4, "video/mp4", "mp4"),
    (b"\x1a\x45\xdf\xa3", 0, "video/webm", "webm"),
]
# "ftyp" files that are still pictures, not videos.
_STILL_BRANDS = (b"heic", b"heix", b"mif1", b"msf1", b"avif")


def sniff_video(data: bytes) -> tuple[str, str] | None:
    """The video type of `data` from its content, or None if it isn't a supported video."""
    if data[4:8] == b"ftyp" and data[8:12] in _STILL_BRANDS:
        return None
    for sig, offset, mime, ext in _VIDEO_SIGNATURES:
        if data[offset : offset + len(sig)] == sig:
            return mime, ext
    return None


def validate_upload(data: bytes) -> tuple[str, str]:
    if not data:
        raise UploadRejected("The file is empty.")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise UploadRejected(f"Files must be {settings.max_upload_mb} MB or smaller.")
    return sniff_type(data)


# Private files (KYC documents): only streamed through authorised endpoints.
storage = LocalStorage(f"{settings.media_root}/private")
# Public files (product images): served as static files under /media.
public_storage = LocalStorage(f"{settings.media_root}/public")


def public_url(key: str) -> str:
    return f"{settings.api_public_url}/media/{key}"
