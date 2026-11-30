"""File storage: the local disk, or an S3-compatible bucket with the disk as a cache.

The calls block, so request handlers run them with `asyncio.to_thread`. Private files are only
ever streamed through authorised endpoints; the bucket itself is never public.
"""

import os
from functools import lru_cache
from pathlib import Path
from typing import Any
from uuid import uuid4

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from fastapi.staticfiles import StaticFiles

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


@lru_cache
def s3_client() -> Any:
    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint_url,
        region_name=settings.s3_region or None,
        aws_access_key_id=settings.s3_access_key_id,
        aws_secret_access_key=settings.s3_secret_access_key.get_secret_value(),
        config=Config(
            signature_version="s3v4",
            connect_timeout=10,
            read_timeout=60,
            retries={"max_attempts": 3, "mode": "standard"},
            # Several S3-compatible providers reject the newer optional checksums.
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )


class S3Storage(LocalStorage):
    """Keeps every file in the bucket. The local copy can vanish at any time (a restart) and is
    fetched again when next needed."""

    def __init__(self, root: str, namespace: str) -> None:
        super().__init__(root)
        self.namespace = namespace

    def _object(self, key: str) -> str:
        return f"{self.namespace}/{self._path(key).relative_to(self.root).as_posix()}"

    def save(self, prefix: str, data: bytes, ext: str, name: str | None = None) -> str:
        key = super().save(prefix, data, ext, name)
        try:
            s3_client().put_object(Bucket=settings.s3_bucket, Key=self._object(key), Body=data)
        except Exception:
            super().delete(key)  # never keep a file that would disappear later
            raise
        return key

    def path_for(self, key: str) -> Path:
        """The local copy, downloaded first if needed. A missing file is left missing."""
        path = self._path(key)
        if path.is_file() or path == self.root:
            return path
        try:
            body = s3_client().get_object(Bucket=settings.s3_bucket, Key=self._object(key))["Body"]
            data = body.read()
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
                return path
            raise
        path.parent.mkdir(parents=True, exist_ok=True)
        # Written aside and moved into place, so nobody reads half a file.
        partial = path.with_name(f".{path.name}.{uuid4().hex}")
        partial.write_bytes(data)
        partial.replace(path)
        return path

    def delete(self, key: str) -> None:
        s3_client().delete_object(Bucket=settings.s3_bucket, Key=self._object(key))
        super().delete(key)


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


class StoredFiles(StaticFiles):
    """Serves a storage's files, first fetching any that are only in the bucket."""

    def __init__(self, source: LocalStorage) -> None:
        super().__init__(directory=source.root)
        self.source = source

    def lookup_path(self, path: str) -> tuple[str, os.stat_result | None]:
        # Runs in a worker thread. Hidden names are never real files (half-written copies are).
        if path and not any(part.startswith(".") for part in path.split("/")):
            try:
                self.source.path_for(path)
            except ValueError:
                return "", None
        return super().lookup_path(path)


def _storage(namespace: str) -> LocalStorage:
    root = f"{settings.media_root}/{namespace}"
    if settings.storage_backend == "s3":
        return S3Storage(root, namespace)
    return LocalStorage(root)


# Private files (KYC documents): only streamed through authorised endpoints.
storage = _storage("private")
# Public files (product images): served by the API under /media.
public_storage = _storage("public")


def public_url(key: str) -> str:
    return f"{settings.api_public_url}/media/{key}"
