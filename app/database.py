from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('super_admin', 'editor', 'finance', 'reviewer')),
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL,
    ip_address TEXT,
    user_agent TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS nominations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    protocol_code TEXT NOT NULL UNIQUE,
    honoree_name TEXT NOT NULL,
    profession TEXT NOT NULL,
    city TEXT NOT NULL,
    state TEXT NOT NULL,
    institution TEXT NOT NULL,
    years_of_service TEXT NOT NULL,
    story TEXT NOT NULL,
    reason TEXT NOT NULL,
    photo_url TEXT,
    nominator_name TEXT NOT NULL,
    nominator_email TEXT NOT NULL,
    nominator_phone TEXT NOT NULL,
    lgpd_consent INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'in_review', 'approved', 'rejected')),
    review_notes TEXT,
    reviewed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS honorees (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    nomination_id INTEGER REFERENCES nominations(id) ON DELETE SET NULL,
    full_name TEXT NOT NULL,
    profession TEXT NOT NULL,
    city TEXT NOT NULL,
    state TEXT NOT NULL,
    institution TEXT NOT NULL DEFAULT '',
    years_of_service TEXT NOT NULL,
    short_bio TEXT NOT NULL,
    full_story TEXT NOT NULL,
    tribute_reason TEXT NOT NULL,
    photo_url TEXT,
    video_url TEXT,
    video_poster_url TEXT,
    video_message TEXT,
    featured_month TEXT,
    is_monthly_featured INTEGER NOT NULL DEFAULT 0,
    monthly_order INTEGER NOT NULL DEFAULT 0,
    is_weekly_featured INTEGER NOT NULL DEFAULT 0,
    is_published INTEGER NOT NULL DEFAULT 0,
    photo_consent_verified INTEGER NOT NULL DEFAULT 0,
    video_consent_verified INTEGER NOT NULL DEFAULT 0,
    consent_reference TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS campaigns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    honoree_id INTEGER NOT NULL REFERENCES honorees(id) ON DELETE RESTRICT,
    title TEXT NOT NULL,
    goal_cents INTEGER NOT NULL CHECK (goal_cents > 0),
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'open', 'closed', 'completed', 'cancelled')),
    starts_at TEXT,
    ends_at TEXT,
    closed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS contributions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tx_id TEXT NOT NULL UNIQUE,
    campaign_id INTEGER NOT NULL REFERENCES campaigns(id) ON DELETE RESTRICT,
    honoree_id INTEGER NOT NULL REFERENCES honorees(id) ON DELETE RESTRICT,
    amount_cents INTEGER NOT NULL CHECK (amount_cents IN (100, 200, 500, 1000)),
    provider TEXT NOT NULL,
    provider_charge_id TEXT,
    pix_copy_paste TEXT NOT NULL,
    qr_code_svg TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'confirmed', 'refunded', 'disputed', 'expired', 'failed')),
    supporter_note TEXT,
    idempotency_key TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL,
    confirmed_at TEXT,
    refunded_at TEXT,
    processing_fee_cents INTEGER NOT NULL DEFAULT 0,
    provider_payload_hash TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS webhook_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    provider TEXT NOT NULL,
    event_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    tx_id TEXT,
    signature_valid INTEGER NOT NULL,
    payload_json TEXT NOT NULL,
    processed_status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (provider, event_id)
);

CREATE TABLE IF NOT EXISTS transfers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id INTEGER NOT NULL REFERENCES campaigns(id) ON DELETE RESTRICT,
    honoree_id INTEGER NOT NULL REFERENCES honorees(id) ON DELETE RESTRICT,
    gross_confirmed_cents INTEGER NOT NULL,
    refunded_cents INTEGER NOT NULL DEFAULT 0,
    net_base_cents INTEGER NOT NULL,
    honoree_share_cents INTEGER NOT NULL,
    platform_share_cents INTEGER NOT NULL,
    processing_costs_cents INTEGER NOT NULL DEFAULT 0,
    transferred_cents INTEGER NOT NULL,
    masked_pix_destination TEXT NOT NULL,
    receipt_code TEXT NOT NULL UNIQUE,
    receipt_public_url TEXT,
    notes TEXT,
    transferred_at TEXT NOT NULL,
    recorded_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS delivery_videos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    honoree_id INTEGER NOT NULL REFERENCES honorees(id) ON DELETE RESTRICT,
    campaign_id INTEGER REFERENCES campaigns(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    video_url TEXT NOT NULL,
    thumbnail_url TEXT,
    transferred_cents INTEGER NOT NULL DEFAULT 0,
    delivered_at TEXT NOT NULL,
    honoree_message TEXT NOT NULL DEFAULT '',
    consent_verified INTEGER NOT NULL DEFAULT 0,
    is_published INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS site_contents (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    actor_email TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    details_json TEXT NOT NULL,
    ip_address TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sponsors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organization_name TEXT NOT NULL,
    category TEXT NOT NULL CHECK (category IN ('empresa_privada', 'prestador_servicos', 'instituicao_parceira', 'orgao_apoiador')),
    sector TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL,
    state TEXT NOT NULL,
    support_type TEXT NOT NULL CHECK (support_type IN ('patrocinio_financeiro', 'prestacao_servicos', 'apoio_institucional')),
    description TEXT NOT NULL,
    logo_url TEXT,
    website_url TEXT,
    contact_name TEXT NOT NULL DEFAULT '',
    contact_email TEXT NOT NULL DEFAULT '',
    contact_phone TEXT NOT NULL DEFAULT '',
    masked_document TEXT NOT NULL DEFAULT '',
    lgpd_consent INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    is_published INTEGER NOT NULL DEFAULT 0,
    display_order INTEGER NOT NULL DEFAULT 0,
    review_notes TEXT,
    reviewed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_honorees_published ON honorees(is_published, is_weekly_featured, is_monthly_featured);
CREATE INDEX IF NOT EXISTS idx_sponsors_published ON sponsors(is_published, status, category, display_order);
CREATE INDEX IF NOT EXISTS idx_campaigns_honoree_status ON campaigns(honoree_id, status);
CREATE INDEX IF NOT EXISTS idx_contributions_campaign_status ON contributions(campaign_id, status);
CREATE INDEX IF NOT EXISTS idx_contributions_provider_charge ON contributions(provider, provider_charge_id);
CREATE INDEX IF NOT EXISTS idx_nominations_status ON nominations(status, created_at);
CREATE INDEX IF NOT EXISTS idx_audit_created_at ON audit_logs(created_at);
"""


class Database:
    """SQLite database manager with WAL mode, foreign keys and thread-safe per-operation connections."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            yield conn
            conn.execute("COMMIT;")
        except Exception:
            conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            yield conn
        finally:
            conn.close()
