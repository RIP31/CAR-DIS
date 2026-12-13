"""Vehicle image uploads to Supabase Storage.

The file type is decided from the file's own bytes (magic numbers), never
from the client-supplied name or Content-Type. Objects are stored under a
random UUID path so names cannot collide or be guessed from user input.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Protocol

import httpx
from fastapi import HTTPException, status

from app.core.settings import get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ImageType:
    extension: str
    content_type: str


def sniff_image_type(data: bytes) -> ImageType | None:
    if data.startswith(b"\xff\xd8\xff"):
        return ImageType("jpg", "image/jpeg")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ImageType("png", "image/png")
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ImageType("webp", "image/webp")
    return None


class StorageBackend(Protocol):
    def upload(self, path: str, data: bytes, content_type: str) -> str: ...


class StorageNotConfiguredError(RuntimeError):
    pass


class SupabaseStorage:
    def __init__(self, base_url: str, service_key: str, bucket: str) -> None:
        if not base_url or not service_key:
            raise StorageNotConfiguredError("Supabase storage is not configured")
        self._base = base_url.rstrip("/")
        self._key = service_key
        self._bucket = bucket

    def upload(self, path: str, data: bytes, content_type: str) -> str:
        url = f"{self._base}/storage/v1/object/{self._bucket}/{path}"
        try:
            response = httpx.post(
                url,
                content=data,
                headers={
                    "Authorization": f"Bearer {self._key}",
                    "apikey": self._key,
                    "Content-Type": content_type,
                    "Cache-Control": "max-age=31536000",
                    "x-upsert": "false",
                },
                timeout=20,
            )
        except httpx.HTTPError as exc:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Image storage is unavailable") from exc
        if response.status_code >= 400:
            logger.error("storage_upload_failed", extra={"status": response.status_code})
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Image storage rejected the upload")
        return f"{self._base}/storage/v1/object/public/{self._bucket}/{path}"


_backend: StorageBackend | None = None


def get_storage() -> StorageBackend:
    global _backend
    if _backend is None:
        settings = get_settings()
        try:
            _backend = SupabaseStorage(
                settings.supabase_url, settings.supabase_service_role_key, settings.supabase_storage_bucket
            )
        except StorageNotConfiguredError as exc:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE, "Image uploads are not configured on this server"
            ) from exc
    return _backend


def set_storage(backend: StorageBackend | None) -> None:
    global _backend
    _backend = backend


def store_vehicle_image(data: bytes, actor_id: str) -> str:
    settings = get_settings()
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The uploaded file is empty")
    if len(data) > settings.max_image_bytes:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            f"Images must be at most {settings.max_image_bytes // (1024 * 1024)} MB",
        )
    kind = sniff_image_type(data)
    if kind is None:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Only JPEG, PNG and WebP images are allowed")
    path = f"vehicles/{uuid.uuid4().hex}.{kind.extension}"
    url = get_storage().upload(path, data, kind.content_type)
    logger.info("vehicle_image_uploaded", extra={"actor_id": actor_id, "bytes": len(data), "type": kind.extension})
    return url
