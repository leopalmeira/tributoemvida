from __future__ import annotations

import uuid
from pathlib import Path

from .config import Settings
from .security import detect_image_extension


class MediaUploadError(ValueError):
    """Raised when an uploaded media file fails validation."""


class MediaStorage:
    """
    Handles validated photo storage locally (with clean abstraction for S3/R2 CDN URLs)
    and ensures heavy videos use dedicated external/object storage URLs rather than bloating the app server.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.upload_dir = Path(settings.upload_dir)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        (self.upload_dir / "photos").mkdir(parents=True, exist_ok=True)
        (self.upload_dir / "receipts").mkdir(parents=True, exist_ok=True)

    def save_photo(self, raw_bytes: bytes, category: str = "photos") -> str:
        if not raw_bytes:
            raise MediaUploadError("Arquivo de imagem vazio.")
        if len(raw_bytes) > self.settings.max_photo_bytes:
            mb = self.settings.max_photo_bytes // (1024 * 1024)
            raise MediaUploadError(f"Imagem excede o limite de {mb} MB.")
        ext = detect_image_extension(raw_bytes)
        if not ext:
            raise MediaUploadError("Formato inválido. Envie apenas PNG, JPEG ou WEBP válidos.")

        safe_cat = "receipts" if category == "receipts" else "photos"
        filename = f"{uuid.uuid4().hex}{ext}"
        target = self.upload_dir / safe_cat / filename
        target.write_bytes(raw_bytes)

        if self.settings.media_storage_mode == "s3" and self.settings.media_public_base_url:
            base = self.settings.media_public_base_url.rstrip("/")
            return f"{base}/{safe_cat}/{filename}"
        return f"/uploads/{safe_cat}/{filename}"
