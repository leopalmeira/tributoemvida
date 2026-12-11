from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Optional

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

ph = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)

ROLE_PERMISSIONS = {
    "super_admin": {
        "manage_users",
        "manage_honorees",
        "manage_campaigns",
        "review_nominations",
        "view_payments",
        "record_transfers",
        "manage_videos",
        "manage_content",
        "view_audit",
        "create_backup",
    },
    "editor": {
        "manage_honorees",
        "manage_campaigns",
        "review_nominations",
        "manage_videos",
        "manage_content",
    },
    "finance": {
        "view_payments",
        "record_transfers",
        "view_audit",
    },
    "reviewer": {
        "review_nominations",
        "view_payments",
    },
}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_iso(dt: Optional[datetime] = None) -> str:
    target = dt or utc_now()
    return target.astimezone(timezone.utc).isoformat()


def hash_password(password: str) -> str:
    return ph.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return ph.verify(password_hash, password)
    except (VerifyMismatchError, Exception):
        return False


def generate_session_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(32)
    return raw, hash_token(raw)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def has_permission(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, set())


def slugify(text: str) -> str:
    import unicodedata

    normalized = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", normalized.lower()).strip("-")
    return cleaned or "homenageado"


def mask_pix_key(value: str) -> str:
    """Mask personal identifiers (CPF, CNPJ, email, phone, random key) for public transparency."""
    raw = (value or "").strip()
    if not raw:
        return "***"
    if "@" in raw:
        local, domain = raw.split("@", 1)
        prefix = local[:2] if len(local) >= 2 else local[:1]
        return f"{prefix}***@{domain}"
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 11:  # CPF or phone
        return f"***.{digits[3:6]}.{digits[6:9]}-**"
    if len(digits) == 14:  # CNPJ
        return f"**.{digits[2:5]}.{digits[5:8]}/****-{digits[12:14]}"
    if len(raw) <= 6:
        return raw[0] + "***"
    return f"{raw[:4]}...{raw[-4:]}"


def detect_image_extension(data: bytes) -> Optional[str]:
    """Validate image magic bytes (PNG, JPEG, WEBP) without trusting client filenames."""
    if len(data) < 12:
        return None
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter per client key."""

    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, max_requests: int, window_seconds: int) -> bool:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            q = self._buckets[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= max_requests:
                return False
            q.append(now)
            return True


def session_expiry_iso(ttl_hours: int) -> str:
    return utc_iso(utc_now() + timedelta(hours=ttl_hours))
