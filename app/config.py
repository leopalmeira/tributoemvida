from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_name: str = "Tributo em Vida"
    domain: str = os.getenv("TRIBUTO_DOMAIN", "https://tributoemvida.org")
    env: str = os.getenv("TRIBUTO_ENV", "development").strip().lower()
    host: str = os.getenv("HOST", "0.0.0.0")
    port: int = int(os.getenv("PORT", "8000"))

    database_path: Path = Path(
        os.getenv("TRIBUTO_DB_PATH", str(BASE_DIR / "data" / "tributoemvida.db"))
    )
    upload_dir: Path = Path(
        os.getenv("TRIBUTO_UPLOAD_DIR", str(BASE_DIR / "data" / "uploads"))
    )
    backup_dir: Path = Path(
        os.getenv("TRIBUTO_BACKUP_DIR", str(BASE_DIR / "data" / "backups"))
    )

    secret_key: str = os.getenv("TRIBUTO_SECRET_KEY", "")
    session_ttl_hours: int = int(os.getenv("TRIBUTO_SESSION_TTL_HOURS", "12"))
    bootstrap_admin_email: str = os.getenv("TRIBUTO_ADMIN_EMAIL", "")
    bootstrap_admin_password: str = os.getenv("TRIBUTO_ADMIN_PASSWORD", "")

    # Multi-PSP Pix configuration
    pix_provider: str = os.getenv("TRIBUTO_PIX_PROVIDER", "unconfigured").strip().lower()
    pix_webhook_secret: str = os.getenv("TRIBUTO_PIX_WEBHOOK_SECRET", "")
    pix_webhook_base_url: str = os.getenv(
        "TRIBUTO_WEBHOOK_BASE_URL", os.getenv("TRIBUTO_DOMAIN", "https://tributoemvida.org")
    )

    # Mercado Pago
    mp_access_token: str = os.getenv("MERCADOPAGO_ACCESS_TOKEN", "")
    mp_webhook_secret: str = os.getenv("MERCADOPAGO_WEBHOOK_SECRET", "")

    # Efí Bank (Gerencianet)
    efi_client_id: str = os.getenv("EFI_CLIENT_ID", "")
    efi_client_secret: str = os.getenv("EFI_CLIENT_SECRET", "")
    efi_pix_key: str = os.getenv("EFI_PIX_KEY", "")
    efi_cert_path: str = os.getenv("EFI_CERT_PATH", "")
    efi_sandbox: bool = _env_bool("EFI_SANDBOX", False)
    efi_webhook_hmac_secret: str = os.getenv("EFI_WEBHOOK_HMAC_SECRET", "")

    # Asaas
    asaas_api_key: str = os.getenv("ASAAS_API_KEY", "")
    asaas_webhook_token: str = os.getenv("ASAAS_WEBHOOK_TOKEN", "")
    asaas_sandbox: bool = _env_bool("ASAAS_SANDBOX", False)

    # Media storage (local / S3-compatible / Cloudflare R2 / Bunny / Mux URL)
    media_storage_mode: str = os.getenv("TRIBUTO_MEDIA_STORAGE", "local").strip().lower()
    media_public_base_url: str = os.getenv("TRIBUTO_MEDIA_PUBLIC_BASE_URL", "")
    s3_endpoint_url: str = os.getenv("TRIBUTO_S3_ENDPOINT_URL", "")
    s3_bucket: str = os.getenv("TRIBUTO_S3_BUCKET", "")
    s3_access_key: str = os.getenv("TRIBUTO_S3_ACCESS_KEY", "")
    s3_secret_key: str = os.getenv("TRIBUTO_S3_SECRET_KEY", "")

    # Rate limits & Upload caps
    rate_limit_window_sec: int = int(os.getenv("TRIBUTO_RATE_LIMIT_WINDOW_SEC", "60"))
    rate_limit_nomination_max: int = int(os.getenv("TRIBUTO_RATE_LIMIT_NOMINATION_MAX", "8"))
    rate_limit_pix_max: int = int(os.getenv("TRIBUTO_RATE_LIMIT_PIX_MAX", "20"))
    rate_limit_login_max: int = int(os.getenv("TRIBUTO_RATE_LIMIT_LOGIN_MAX", "10"))
    max_photo_bytes: int = int(os.getenv("TRIBUTO_MAX_PHOTO_BYTES", str(5 * 1024 * 1024)))

    allowed_origins: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            dict.fromkeys(
                [
                    o.strip()
                    for o in os.getenv(
                        "TRIBUTO_ALLOWED_ORIGINS",
                        "https://tributoemvida.org,https://www.tributoemvida.org,http://127.0.0.1:8000,http://localhost:8000",
                    ).split(",")
                    if o.strip()
                ]
                + ([os.getenv("RENDER_EXTERNAL_URL", "").strip()] if os.getenv("RENDER_EXTERNAL_URL", "").strip() else [])
            )
        )
    )

    @property
    def is_production(self) -> bool:
        return self.env == "production"


def load_settings() -> Settings:
    return Settings()
