from __future__ import annotations

import hashlib
import json
import secrets
import shutil
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .config import Settings
from .database import Database
from .finance import build_financial_summary, compute_split_95_5
from .models import (
    TIER_METADATA,
    AdminUserCreate,
    CampaignUpsert,
    DeliveryVideoCreate,
    HonoreeUpsert,
    NominationCreate,
    NominationReview,
    PixContributionRequest,
    SiteContentUpdate,
    SponsorApply,
    SponsorReview,
    SponsorUpsert,
    TransferRecordCreate,
)
from .pix_providers import BasePixProvider, PixConfigurationError, PixProviderRequestError
from .security import (
    generate_session_token,
    has_permission,
    hash_password,
    hash_token,
    mask_pix_key,
    session_expiry_iso,
    slugify,
    utc_iso,
    verify_password,
)


class AppError(Exception):
    def __init__(self, status_code: int, message: str, details: Optional[dict[str, Any]] = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.details = details or {}


DEFAULT_SITE_CONTENTS = {
    "hero_title": "UMA VIDA INTEIRA SERVINDO. AGORA É A NOSSA VEZ DE AGRADECER.",
    "hero_subtitle": (
        "Existem pessoas que passam décadas cuidando, ensinando, protegendo e ajudando outras pessoas. "
        "O Tributo em Vida nasceu para reconhecer essas histórias e transformar gratidão em uma homenagem coletiva."
    ),
    "manifesto_primary": (
        "Não espere uma despedida para reconhecer uma história. "
        "Homenageie em vida quem dedicou a vida a servir."
    ),
    "manifesto_categories": (
        "Um professor pode transformar milhares de vidas. Um bombeiro pode proteger uma comunidade inteira. "
        "Um profissional da saúde pode dedicar décadas cuidando de pessoas. Um gari pode trabalhar todos os dias "
        "para tornar nossas cidades melhores. Todos têm histórias que merecem reconhecimento."
    ),
    "manifesto_closing": "Uma pequena contribuição pode fazer parte de uma grande homenagem.",
}


class TributoService:
    def __init__(self, settings: Settings, db: Database, pix_provider: BasePixProvider) -> None:
        self.settings = settings
        self.db = db
        self.pix_provider = pix_provider
        self._seed_defaults()

    def _seed_defaults(self) -> None:
        now = utc_iso()
        with self.db.transaction() as conn:
            for key, val in DEFAULT_SITE_CONTENTS.items():
                conn.execute(
                    "INSERT OR IGNORE INTO site_contents (key, value, updated_at) VALUES (?, ?, ?)",
                    (key, val, now),
                )
            if self.settings.bootstrap_admin_email and self.settings.bootstrap_admin_password:
                email = self.settings.bootstrap_admin_email.strip().lower()
                existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
                if not existing:
                    conn.execute(
                        """
                        INSERT INTO users (name, email, password_hash, role, is_active, created_at, updated_at)
                        VALUES (?, ?, ?, 'super_admin', 1, ?, ?)
                        """,
                        ("Administrador Principal", email, hash_password(self.settings.bootstrap_admin_password), now, now),
                    )

    def _audit(
        self,
        conn: sqlite3.Connection,
        *,
        actor_user_id: Optional[int],
        actor_email: str,
        action: str,
        entity_type: str,
        entity_id: str,
        details: dict[str, Any],
        ip_address: Optional[str] = None,
    ) -> None:
        conn.execute(
            """
            INSERT INTO audit_logs (actor_user_id, actor_email, action, entity_type, entity_id, details_json, ip_address, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                actor_user_id,
                actor_email,
                action,
                entity_type,
                str(entity_id),
                json.dumps(details, ensure_ascii=False),
                ip_address,
                utc_iso(),
            ),
        )

    # ---------- Auth & RBAC ----------
    def login(self, email: str, password: str, ip_address: Optional[str], user_agent: Optional[str]) -> dict[str, Any]:
        norm_email = email.strip().lower()
        with self.db.read() as conn:
            user = conn.execute("SELECT * FROM users WHERE email = ?", (norm_email,)).fetchone()
        if not user or not user["is_active"] or not verify_password(password, user["password_hash"]):
            raise AppError(401, "E-mail ou senha inválidos.")

        raw_token, token_digest = generate_session_token()
        expires_at = session_expiry_iso(self.settings.session_ttl_hours)
        now = utc_iso()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO sessions (user_id, token_hash, expires_at, ip_address, user_agent, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user["id"], token_digest, expires_at, ip_address, (user_agent or "")[:240], now),
            )
            self._audit(
                conn,
                actor_user_id=user["id"],
                actor_email=user["email"],
                action="admin_login",
                entity_type="user",
                entity_id=str(user["id"]),
                details={"role": user["role"]},
                ip_address=ip_address,
            )
        return {
            "token": raw_token,
            "expires_at": expires_at,
            "user": {
                "id": user["id"],
                "name": user["name"],
                "email": user["email"],
                "role": user["role"],
            },
        }

    def logout(self, raw_token: str) -> None:
        digest = hash_token(raw_token)
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (digest,))

    def authenticate_session(self, raw_token: Optional[str]) -> dict[str, Any]:
        if not raw_token:
            raise AppError(401, "Autenticação necessária.")
        digest = hash_token(raw_token)
        now = utc_iso()
        with self.db.read() as conn:
            row = conn.execute(
                """
                SELECT u.id, u.name, u.email, u.role, u.is_active, s.expires_at
                FROM sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token_hash = ?
                """,
                (digest,),
            ).fetchone()
        if not row or not row["is_active"] or row["expires_at"] <= now:
            raise AppError(401, "Sessão expirada ou inválida.")
        return {
            "id": row["id"],
            "name": row["name"],
            "email": row["email"],
            "role": row["role"],
        }

    def require_permission(self, user: dict[str, Any], permission: str) -> None:
        if not has_permission(user["role"], permission):
            raise AppError(403, "Seu perfil administrativo não possui permissão para esta operação.")

    def create_admin_user(self, actor: dict[str, Any], payload: AdminUserCreate, ip_address: Optional[str]) -> dict[str, Any]:
        self.require_permission(actor, "manage_users")
        now = utc_iso()
        email = payload.email.strip().lower()
        with self.db.transaction() as conn:
            exists = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
            if exists:
                raise AppError(409, "Já existe um usuário administrativo com este e-mail.")
            cur = conn.execute(
                """
                INSERT INTO users (name, email, password_hash, role, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, 1, ?, ?)
                """,
                (payload.name.strip(), email, hash_password(payload.password), payload.role, now, now),
            )
            uid = cur.lastrowid
            self._audit(
                conn,
                actor_user_id=actor["id"],
                actor_email=actor["email"],
                action="create_admin_user",
                entity_type="user",
                entity_id=str(uid),
                details={"email": email, "role": payload.role},
                ip_address=ip_address,
            )
        return {"id": uid, "name": payload.name.strip(), "email": email, "role": payload.role, "is_active": True}

    def list_admin_users(self, actor: dict[str, Any]) -> list[dict[str, Any]]:
        self.require_permission(actor, "manage_users")
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT id, name, email, role, is_active, created_at, updated_at FROM users ORDER BY id ASC"
            ).fetchall()
        return [dict(r) for r in rows]

    # ---------- Financial Aggregation ----------
    def _campaign_summary_from_conn(self, conn: sqlite3.Connection, campaign_row: sqlite3.Row) -> dict[str, Any]:
        cid = campaign_row["id"]
        agg = conn.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN status = 'confirmed' THEN amount_cents ELSE 0 END), 0) AS confirmed_cents,
                COALESCE(SUM(CASE WHEN status = 'confirmed' THEN 1 ELSE 0 END), 0) AS confirmed_count,
                COALESCE(SUM(CASE WHEN status IN ('refunded', 'disputed') THEN amount_cents ELSE 0 END), 0) AS refunded_cents,
                COALESCE(SUM(CASE WHEN status IN ('refunded', 'disputed') THEN 1 ELSE 0 END), 0) AS refunded_count,
                COALESCE(SUM(CASE WHEN status IN ('confirmed', 'refunded', 'disputed') THEN processing_fee_cents ELSE 0 END), 0) AS fee_cents
            FROM contributions
            WHERE campaign_id = ?
            """,
            (cid,),
        ).fetchone()
        tr_agg = conn.execute(
            """
            SELECT
                COALESCE(SUM(transferred_cents), 0) AS transferred_cents,
                COALESCE(SUM(processing_costs_cents), 0) AS manual_costs_cents
            FROM transfers
            WHERE campaign_id = ?
            """,
            (cid,),
        ).fetchone()

        summary = build_financial_summary(
            campaign_id=cid,
            goal_cents=campaign_row["goal_cents"],
            confirmed_cents=agg["confirmed_cents"],
            confirmed_count=agg["confirmed_count"],
            refunded_cents=agg["refunded_cents"],
            refunded_count=agg["refunded_count"],
            processing_costs_cents=max(agg["fee_cents"], tr_agg["manual_costs_cents"]),
            transferred_cents=tr_agg["transferred_cents"],
        )
        return {
            "id": cid,
            "honoree_id": campaign_row["honoree_id"],
            "title": campaign_row["title"],
            "status": campaign_row["status"],
            "starts_at": campaign_row["starts_at"],
            "ends_at": campaign_row["ends_at"],
            "closed_at": campaign_row["closed_at"],
            "goal_cents": summary.goal_cents,
            "confirmed_count": summary.confirmed_count,
            "refunded_count": summary.refunded_count,
            "gross_confirmed_cents": summary.gross_confirmed_cents,
            "refunded_cents": summary.refunded_cents,
            "net_base_cents": summary.net_base_cents,
            "honoree_share_cents": summary.honoree_share_cents,
            "platform_share_cents": summary.platform_share_cents,
            "processing_costs_cents": summary.processing_costs_cents,
            "transferred_cents": summary.transferred_cents,
            "pending_transfer_cents": summary.pending_transfer_cents,
            "percent_achieved": summary.percent_achieved,
        }

    def _enrich_honoree(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        h = dict(row)
        camp = conn.execute(
            """
            SELECT * FROM campaigns
            WHERE honoree_id = ?
            ORDER BY CASE status WHEN 'open' THEN 0 WHEN 'completed' THEN 1 WHEN 'closed' THEN 2 ELSE 3 END, id DESC
            LIMIT 1
            """,
            (h["id"],),
        ).fetchone()
        h["campaign"] = self._campaign_summary_from_conn(conn, camp) if camp else None
        return h

    # ---------- Public Queries ----------
    def get_site_contents(self) -> dict[str, str]:
        with self.db.read() as conn:
            rows = conn.execute("SELECT key, value FROM site_contents").fetchall()
        result = dict(DEFAULT_SITE_CONTENTS)
        for r in rows:
            result[r["key"]] = r["value"]
        return result

    def get_public_home_data(self) -> dict[str, Any]:
        with self.db.read() as conn:
            published = conn.execute(
                "SELECT * FROM honorees WHERE is_published = 1 ORDER BY id DESC"
            ).fetchall()
            floating_pool = [
                {
                    "slug": r["slug"],
                    "full_name": r["full_name"],
                    "profession": r["profession"],
                    "city": r["city"],
                    "state": r["state"],
                    "photo_url": r["photo_url"],
                }
                for r in published
                if r["photo_url"] and r["photo_consent_verified"]
            ]
            monthly_rows = conn.execute(
                """
                SELECT * FROM honorees
                WHERE is_published = 1 AND is_monthly_featured = 1
                ORDER BY monthly_order ASC, id DESC
                LIMIT 12
                """
            ).fetchall()
            weekly_row = conn.execute(
                """
                SELECT * FROM honorees
                WHERE is_published = 1 AND is_weekly_featured = 1
                ORDER BY updated_at DESC
                LIMIT 1
                """
            ).fetchone()
            monthly = [self._enrich_honoree(conn, r) for r in monthly_rows]
            weekly = self._enrich_honoree(conn, weekly_row) if weekly_row else None
            sponsor_rows = conn.execute(
                """
                SELECT id, organization_name, category, sector, city, state, support_type,
                       description, logo_url, website_url, display_order
                FROM sponsors
                WHERE is_published = 1 AND status = 'approved'
                ORDER BY display_order ASC, id DESC
                LIMIT 12
                """
            ).fetchall()

        pix_ready, missing_vars = self.pix_provider.is_configured()
        return {
            "contents": self.get_site_contents(),
            "floating_honorees": floating_pool[:12],
            "monthly_honorees": monthly,
            "weekly_honoree": weekly,
            "sponsors": [dict(s) for s in sponsor_rows],
            "pix_ready": pix_ready,
            "pix_provider": self.pix_provider.name,
            "pix_missing_env": missing_vars,
            "contribution_tiers": [
                {"amount_cents": k, **v} for k, v in TIER_METADATA.items()
            ],
        }

    def list_published_honorees(
        self,
        *,
        profession: Optional[str] = None,
        state: Optional[str] = None,
        city: Optional[str] = None,
        monthly_only: bool = False,
        completed_only: bool = False,
    ) -> list[dict[str, Any]]:
        clauses = ["is_published = 1"]
        params: list[Any] = []
        if profession:
            clauses.append("LOWER(profession) LIKE ?")
            params.append(f"%{profession.strip().lower()}%")
        if state:
            clauses.append("UPPER(state) = ?")
            params.append(state.strip().upper())
        if city:
            clauses.append("LOWER(city) LIKE ?")
            params.append(f"%{city.strip().lower()}%")
        if monthly_only:
            clauses.append("is_monthly_featured = 1")

        where_sql = " AND ".join(clauses)
        with self.db.read() as conn:
            rows = conn.execute(
                f"SELECT * FROM honorees WHERE {where_sql} ORDER BY monthly_order ASC, id DESC",
                params,
            ).fetchall()
            items = [self._enrich_honoree(conn, r) for r in rows]
        if completed_only:
            items = [
                item for item in items
                if item.get("campaign") and item["campaign"]["status"] in {"closed", "completed"}
            ]
        return items

    def get_honoree_by_slug(self, slug: str) -> dict[str, Any]:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM honorees WHERE slug = ? AND is_published = 1",
                (slug,),
            ).fetchone()
            if not row:
                raise AppError(404, "Homenageado não encontrado ou ainda não publicado.")
            enriched = self._enrich_honoree(conn, row)
            videos = conn.execute(
                """
                SELECT id, title, video_url, thumbnail_url, transferred_cents, delivered_at, honoree_message
                FROM delivery_videos
                WHERE honoree_id = ? AND is_published = 1 AND consent_verified = 1
                ORDER BY delivered_at DESC
                """,
                (row["id"],),
            ).fetchall()
            enriched["videos"] = [dict(v) for v in videos]
        return enriched

    def get_weekly_honoree(self) -> Optional[dict[str, Any]]:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM honorees WHERE is_published = 1 AND is_weekly_featured = 1 ORDER BY updated_at DESC LIMIT 1"
            ).fetchone()
            return self._enrich_honoree(conn, row) if row else None

    def list_published_videos(self) -> list[dict[str, Any]]:
        with self.db.read() as conn:
            rows = conn.execute(
                """
                SELECT dv.*, h.full_name, h.profession, h.city, h.state, h.slug
                FROM delivery_videos dv
                JOIN honorees h ON h.id = dv.honoree_id
                WHERE dv.is_published = 1 AND dv.consent_verified = 1 AND h.is_published = 1
                ORDER BY dv.delivered_at DESC, dv.id DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def get_transparency_report(self) -> dict[str, Any]:
        with self.db.read() as conn:
            totals = conn.execute(
                """
                SELECT
                    COALESCE(SUM(CASE WHEN status = 'confirmed' THEN amount_cents ELSE 0 END), 0) AS net_collected_cents,
                    COALESCE(SUM(CASE WHEN status = 'confirmed' THEN 1 ELSE 0 END), 0) AS confirmed_contributions,
                    COALESCE(SUM(CASE WHEN status IN ('refunded', 'disputed') THEN amount_cents ELSE 0 END), 0) AS refunded_cents
                FROM contributions
                """
            ).fetchone()
            tr_totals = conn.execute(
                """
                SELECT
                    COALESCE(SUM(transferred_cents), 0) AS total_transferred_cents,
                    COUNT(*) AS transfer_count
                FROM transfers
                """
            ).fetchone()
            camp_rows = conn.execute(
                """
                SELECT c.*, h.full_name, h.profession, h.city, h.state, h.slug
                FROM campaigns c
                JOIN honorees h ON h.id = c.honoree_id
                WHERE h.is_published = 1 AND c.status != 'draft'
                ORDER BY c.id DESC
                """
            ).fetchall()
            campaigns = []
            open_count = 0
            closed_count = 0
            total_honoree_share = 0
            total_platform_share = 0
            for c in camp_rows:
                cs = self._campaign_summary_from_conn(conn, c)
                cs["honoree_name"] = c["full_name"]
                cs["profession"] = c["profession"]
                cs["city"] = c["city"]
                cs["state"] = c["state"]
                cs["honoree_slug"] = c["slug"]
                if c["status"] == "open":
                    open_count += 1
                elif c["status"] in {"closed", "completed"}:
                    closed_count += 1
                total_honoree_share += cs["honoree_share_cents"]
                total_platform_share += cs["platform_share_cents"]
                campaigns.append(cs)

            transfer_rows = conn.execute(
                """
                SELECT t.id, t.campaign_id, t.honoree_id, t.net_base_cents, t.honoree_share_cents,
                       t.platform_share_cents, t.processing_costs_cents, t.transferred_cents,
                       t.masked_pix_destination, t.receipt_code, t.receipt_public_url, t.transferred_at,
                       h.full_name AS honoree_name, h.profession, h.slug AS honoree_slug
                FROM transfers t
                JOIN honorees h ON h.id = t.honoree_id
                ORDER BY t.transferred_at DESC, t.id DESC
                LIMIT 100
                """
            ).fetchall()

        return {
            "total_collected_cents": totals["net_collected_cents"],
            "total_refunded_cents": totals["refunded_cents"],
            "total_transferred_cents": tr_totals["total_transferred_cents"],
            "honorees_recognized_count": tr_totals["transfer_count"],
            "confirmed_contributions_count": totals["confirmed_contributions"],
            "open_campaigns_count": open_count,
            "closed_campaigns_count": closed_count,
            "honoree_reserved_cents": total_honoree_share,
            "platform_maintenance_cents": total_platform_share,
            "campaigns": campaigns,
            "transfers": [dict(r) for r in transfer_rows],
        }

    # ---------- Nominations (Public Submission -> Pending Review) ----------
    def create_nomination(self, payload: NominationCreate, ip_address: Optional[str]) -> dict[str, Any]:
        if payload.website_trap.strip():
            raise AppError(400, "Submissão rejeitada pela validação anti-spam.")

        protocol_code = f"TEV-{datetime.now(timezone.utc).strftime('%Y%m')}-{secrets.token_hex(3).upper()}"
        now = utc_iso()
        with self.db.transaction() as conn:
            cur = conn.execute(
                """
                INSERT INTO nominations (
                    protocol_code, honoree_name, profession, city, state, institution,
                    years_of_service, story, reason, photo_url,
                    nominator_name, nominator_email, nominator_phone,
                    lgpd_consent, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'pending', ?)
                """,
                (
                    protocol_code,
                    payload.honoree_name.strip(),
                    payload.profession.strip(),
                    payload.city.strip(),
                    payload.state,
                    payload.institution.strip(),
                    payload.years_of_service.strip(),
                    payload.story.strip(),
                    payload.reason.strip(),
                    payload.photo_url,
                    payload.nominator_name.strip(),
                    payload.nominator_email,
                    payload.nominator_phone.strip(),
                    now,
                ),
            )
            nid = cur.lastrowid
            self._audit(
                conn,
                actor_user_id=None,
                actor_email="public_form",
                action="nomination_submitted",
                entity_type="nomination",
                entity_id=str(nid),
                details={"protocol_code": protocol_code, "state": payload.state},
                ip_address=ip_address,
            )
        return {
            "id": nid,
            "protocol_code": protocol_code,
            "status": "pending",
            "message": (
                "Indicação recebida com sucesso. Nossa equipe analisará a história e buscará "
                "autorização formal do profissional antes de qualquer publicação."
            ),
        }

    # ---------- Pix Contributions & Webhooks ----------
    def create_pix_contribution(self, payload: PixContributionRequest, ip_address: Optional[str]) -> dict[str, Any]:
        with self.db.read() as conn:
            camp = conn.execute(
                """
                SELECT c.*, h.full_name, h.profession, h.photo_url, h.is_published, h.photo_consent_verified
                FROM campaigns c
                JOIN honorees h ON h.id = c.honoree_id
                WHERE c.id = ?
                """,
                (payload.campaign_id,),
            ).fetchone()
        if not camp or not camp["is_published"]:
            raise AppError(404, "Campanha não encontrada ou não publicada.")
        if camp["status"] != "open":
            raise AppError(400, "Esta campanha não está aberta para novas contribuições no momento.")

        idem = (payload.idempotency_key or "").strip() or uuid.uuid4().hex
        with self.db.read() as conn:
            existing = conn.execute(
                "SELECT * FROM contributions WHERE idempotency_key = ?",
                (idem,),
            ).fetchone()
        if existing:
            return self._serialize_contribution_screen(existing, camp)

        tx_id = f"tev-{uuid.uuid4().hex}"
        webhook_url = f"{self.settings.pix_webhook_base_url.rstrip('/')}/api/v1/webhooks/pix/{self.pix_provider.name}"
        try:
            charge = self.pix_provider.create_charge(
                tx_id=tx_id,
                amount_cents=payload.amount_cents,
                description=f"Tributo em Vida - {camp['full_name']}",
                expires_minutes=30,
                webhook_url=webhook_url,
            )
        except PixConfigurationError as exc:
            raise AppError(
                503,
                str(exc),
                details={"missing_env": exc.missing_vars, "provider": self.pix_provider.name},
            ) from exc
        except PixProviderRequestError as exc:
            raise AppError(502, str(exc)) from exc

        now = utc_iso()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO contributions (
                    tx_id, campaign_id, honoree_id, amount_cents, provider, provider_charge_id,
                    pix_copy_paste, qr_code_svg, status, supporter_note, idempotency_key,
                    expires_at, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)
                """,
                (
                    tx_id,
                    camp["id"],
                    camp["honoree_id"],
                    payload.amount_cents,
                    charge.provider,
                    charge.provider_charge_id,
                    charge.pix_copy_paste,
                    charge.qr_code_svg,
                    (payload.supporter_note or "").strip() or None,
                    idem,
                    charge.expires_at,
                    now,
                    now,
                ),
            )
            self._audit(
                conn,
                actor_user_id=None,
                actor_email="public_contributor",
                action="pix_charge_created",
                entity_type="contribution",
                entity_id=tx_id,
                details={"campaign_id": camp["id"], "amount_cents": payload.amount_cents, "provider": charge.provider},
                ip_address=ip_address,
            )
            row = conn.execute("SELECT * FROM contributions WHERE tx_id = ?", (tx_id,)).fetchone()
        return self._serialize_contribution_screen(row, camp)

    def _serialize_contribution_screen(self, row: sqlite3.Row, camp: sqlite3.Row) -> dict[str, Any]:
        return {
            "tx_id": row["tx_id"],
            "campaign_id": row["campaign_id"],
            "honoree_name": camp["full_name"],
            "honoree_profession": camp["profession"],
            "honoree_photo_url": camp["photo_url"] if camp["photo_consent_verified"] else None,
            "amount_cents": row["amount_cents"],
            "provider": row["provider"],
            "status": row["status"],
            "pix_copy_paste": row["pix_copy_paste"],
            "qr_code_svg": row["qr_code_svg"],
            "expires_at": row["expires_at"],
            "confirmed_at": row["confirmed_at"],
        }

    def get_contribution_status(self, tx_id: str) -> dict[str, Any]:
        with self.db.read() as conn:
            row = conn.execute("SELECT * FROM contributions WHERE tx_id = ?", (tx_id,)).fetchone()
            if not row:
                raise AppError(404, "Transação não encontrada.")
            camp = conn.execute(
                """
                SELECT c.*, h.full_name, h.profession, h.photo_url, h.photo_consent_verified
                FROM campaigns c JOIN honorees h ON h.id = c.honoree_id
                WHERE c.id = ?
                """,
                (row["campaign_id"],),
            ).fetchone()
            campaign_summary = self._campaign_summary_from_conn(conn, camp)
        data = self._serialize_contribution_screen(row, camp)
        data["campaign"] = campaign_summary
        return data

    def handle_pix_webhook(
        self,
        *,
        provider_name: str,
        headers: dict[str, str],
        raw_body: bytes,
        query_params: dict[str, str],
        ip_address: Optional[str],
    ) -> dict[str, Any]:
        if provider_name != self.pix_provider.name:
            raise AppError(400, "Provedor de webhook incompatível com a configuração ativa.")

        sig_ok = self.pix_provider.verify_webhook_signature(
            headers=headers,
            raw_body=raw_body,
            query_params=query_params,
        )
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except Exception as exc:
            raise AppError(400, "Payload JSON inválido no webhook.") from exc

        if not sig_ok:
            with self.db.transaction() as conn:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO webhook_events
                    (provider, event_id, event_type, tx_id, signature_valid, payload_json, processed_status, created_at)
                    VALUES (?, ?, 'invalid_signature', NULL, 0, ?, 'rejected', ?)
                    """,
                    (provider_name, f"bad_{hashlib.sha256(raw_body).hexdigest()[:24]}", raw_body.decode("utf-8", "replace"), utc_iso()),
                )
            raise AppError(401, "Assinatura de webhook inválida.")

        parsed = self.pix_provider.parse_webhook(payload)
        now = utc_iso()
        payload_hash = hashlib.sha256(raw_body).hexdigest()

        with self.db.transaction() as conn:
            dup = conn.execute(
                "SELECT id, processed_status FROM webhook_events WHERE provider = ? AND event_id = ?",
                (parsed.provider, parsed.event_id),
            ).fetchone()
            if dup:
                return {"ok": True, "duplicate": True, "processed_status": dup["processed_status"]}

            contrib = None
            if parsed.tx_id:
                contrib = conn.execute("SELECT * FROM contributions WHERE tx_id = ?", (parsed.tx_id,)).fetchone()
            if not contrib and parsed.provider_charge_id:
                contrib = conn.execute(
                    "SELECT * FROM contributions WHERE provider = ? AND provider_charge_id = ?",
                    (parsed.provider, parsed.provider_charge_id),
                ).fetchone()

            if not contrib:
                conn.execute(
                    """
                    INSERT INTO webhook_events
                    (provider, event_id, event_type, tx_id, signature_valid, payload_json, processed_status, created_at)
                    VALUES (?, ?, ?, ?, 1, ?, 'orphan_ignored', ?)
                    """,
                    (parsed.provider, parsed.event_id, parsed.event_type, parsed.tx_id, raw_body.decode("utf-8"), now),
                )
                return {"ok": True, "duplicate": False, "processed_status": "orphan_ignored"}

            current_status = contrib["status"]
            new_status = current_status
            if parsed.event_type == "payment_confirmed" and current_status == "pending":
                new_status = "confirmed"
                conn.execute(
                    """
                    UPDATE contributions
                    SET status = 'confirmed', confirmed_at = ?, processing_fee_cents = ?,
                        provider_payload_hash = ?, updated_at = ?
                    WHERE id = ? AND status = 'pending'
                    """,
                    (now, parsed.processing_fee_cents, payload_hash, now, contrib["id"]),
                )
            elif parsed.event_type == "payment_refunded" and current_status in {"pending", "confirmed"}:
                new_status = "refunded"
                conn.execute(
                    """
                    UPDATE contributions
                    SET status = 'refunded', refunded_at = ?, provider_payload_hash = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (now, payload_hash, now, contrib["id"]),
                )
            elif parsed.event_type == "payment_disputed" and current_status in {"pending", "confirmed"}:
                new_status = "disputed"
                conn.execute(
                    """
                    UPDATE contributions
                    SET status = 'disputed', refunded_at = ?, provider_payload_hash = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (now, payload_hash, now, contrib["id"]),
                )

            conn.execute(
                """
                INSERT INTO webhook_events
                (provider, event_id, event_type, tx_id, signature_valid, payload_json, processed_status, created_at)
                VALUES (?, ?, ?, ?, 1, ?, ?, ?)
                """,
                (
                    parsed.provider,
                    parsed.event_id,
                    parsed.event_type,
                    contrib["tx_id"],
                    raw_body.decode("utf-8"),
                    f"applied:{new_status}",
                    now,
                ),
            )
            self._audit(
                conn,
                actor_user_id=None,
                actor_email=f"webhook:{parsed.provider}",
                action=f"pix_{parsed.event_type}",
                entity_type="contribution",
                entity_id=contrib["tx_id"],
                details={"previous_status": current_status, "new_status": new_status, "event_id": parsed.event_id},
                ip_address=ip_address,
            )
        return {"ok": True, "duplicate": False, "tx_id": contrib["tx_id"], "status": new_status}

    # ---------- Admin Operations ----------
    def admin_dashboard(self, actor: dict[str, Any]) -> dict[str, Any]:
        with self.db.read() as conn:
            nominations = conn.execute("SELECT * FROM nominations ORDER BY id DESC LIMIT 100").fetchall()
            honorees = conn.execute("SELECT * FROM honorees ORDER BY id DESC").fetchall()
            campaigns_raw = conn.execute(
                """
                SELECT c.*, h.full_name AS honoree_name
                FROM campaigns c JOIN honorees h ON h.id = c.honoree_id
                ORDER BY c.id DESC
                """
            ).fetchall()
            campaigns = []
            for c in campaigns_raw:
                cs = self._campaign_summary_from_conn(conn, c)
                cs["honoree_name"] = c["honoree_name"]
                campaigns.append(cs)
            contributions = conn.execute(
                """
                SELECT co.id, co.tx_id, co.campaign_id, co.amount_cents, co.provider, co.status,
                       co.confirmed_at, co.refunded_at, co.created_at, h.full_name AS honoree_name
                FROM contributions co
                JOIN honorees h ON h.id = co.honoree_id
                ORDER BY co.id DESC LIMIT 150
                """
            ).fetchall()
            transfers = conn.execute(
                """
                SELECT t.*, h.full_name AS honoree_name
                FROM transfers t JOIN honorees h ON h.id = t.honoree_id
                ORDER BY t.id DESC LIMIT 100
                """
            ).fetchall()
            videos = conn.execute(
                """
                SELECT dv.*, h.full_name AS honoree_name
                FROM delivery_videos dv JOIN honorees h ON h.id = dv.honoree_id
                ORDER BY dv.id DESC
                """
            ).fetchall()
            audits = conn.execute(
                "SELECT * FROM audit_logs ORDER BY id DESC LIMIT 100"
            ).fetchall()
            sponsors = conn.execute(
                "SELECT * FROM sponsors ORDER BY display_order ASC, id DESC"
            ).fetchall()

        return {
            "actor": actor,
            "contents": self.get_site_contents(),
            "nominations": [dict(r) for r in nominations],
            "honorees": [dict(r) for r in honorees],
            "campaigns": campaigns,
            "contributions": [dict(r) for r in contributions] if has_permission(actor["role"], "view_payments") else [],
            "transfers": [dict(r) for r in transfers],
            "videos": [dict(r) for r in videos],
            "sponsors": [dict(r) for r in sponsors],
            "audit_logs": [dict(r) for r in audits] if has_permission(actor["role"], "view_audit") else [],
        }

    def review_nomination(
        self,
        actor: dict[str, Any],
        nomination_id: int,
        payload: NominationReview,
        ip_address: Optional[str],
    ) -> dict[str, Any]:
        self.require_permission(actor, "review_nominations")
        now = utc_iso()
        created_honoree_id = None
        with self.db.transaction() as conn:
            nom = conn.execute("SELECT * FROM nominations WHERE id = ?", (nomination_id,)).fetchone()
            if not nom:
                raise AppError(404, "Indicação não encontrada.")
            conn.execute(
                """
                UPDATE nominations
                SET status = ?, review_notes = ?, reviewed_by = ?, reviewed_at = ?
                WHERE id = ?
                """,
                (payload.status, payload.review_notes, actor["id"], now, nomination_id),
            )
            if payload.status == "approved" and payload.create_honoree_draft:
                already = conn.execute(
                    "SELECT id FROM honorees WHERE nomination_id = ?", (nomination_id,)
                ).fetchone()
                if not already:
                    base_slug = slugify(f"{nom['honoree_name']}-{nom['city']}")
                    slug = base_slug
                    suffix = 1
                    while conn.execute("SELECT id FROM honorees WHERE slug = ?", (slug,)).fetchone():
                        suffix += 1
                        slug = f"{base_slug}-{suffix}"
                    cur = conn.execute(
                        """
                        INSERT INTO honorees (
                            slug, nomination_id, full_name, profession, city, state, institution,
                            years_of_service, short_bio, full_story, tribute_reason, photo_url,
                            is_published, photo_consent_verified, video_consent_verified,
                            created_at, updated_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, ?, ?)
                        """,
                        (
                            slug,
                            nomination_id,
                            nom["honoree_name"],
                            nom["profession"],
                            nom["city"],
                            nom["state"],
                            nom["institution"],
                            nom["years_of_service"],
                            nom["story"][:220],
                            nom["story"],
                            nom["reason"],
                            nom["photo_url"],
                            now,
                            now,
                        ),
                    )
                    created_honoree_id = cur.lastrowid
            self._audit(
                conn,
                actor_user_id=actor["id"],
                actor_email=actor["email"],
                action="review_nomination",
                entity_type="nomination",
                entity_id=str(nomination_id),
                details={"status": payload.status, "created_honoree_id": created_honoree_id},
                ip_address=ip_address,
            )
        return {"id": nomination_id, "status": payload.status, "created_honoree_id": created_honoree_id}

    def upsert_honoree(
        self,
        actor: dict[str, Any],
        payload: HonoreeUpsert,
        honoree_id: Optional[int],
        ip_address: Optional[str],
    ) -> dict[str, Any]:
        self.require_permission(actor, "manage_honorees")
        if payload.is_published and payload.photo_url and not payload.photo_consent_verified:
            raise AppError(400, "LGPD: verifique o consentimento formal antes de publicar fotografia de homenageado.")
        if payload.video_url and not payload.video_consent_verified:
            raise AppError(400, "LGPD: verifique a autorização de imagem/vídeo antes de vincular vídeo.")

        now = utc_iso()
        with self.db.transaction() as conn:
            if payload.is_weekly_featured:
                conn.execute("UPDATE honorees SET is_weekly_featured = 0 WHERE is_weekly_featured = 1")

            if honoree_id is None:
                base_slug = slugify(payload.slug or f"{payload.full_name}-{payload.city}")
                slug = base_slug
                suffix = 1
                while conn.execute("SELECT id FROM honorees WHERE slug = ?", (slug,)).fetchone():
                    suffix += 1
                    slug = f"{base_slug}-{suffix}"
                cur = conn.execute(
                    """
                    INSERT INTO honorees (
                        slug, nomination_id, full_name, profession, city, state, institution,
                        years_of_service, short_bio, full_story, tribute_reason, photo_url,
                        video_url, video_poster_url, video_message, featured_month,
                        is_monthly_featured, monthly_order, is_weekly_featured, is_published,
                        photo_consent_verified, video_consent_verified, consent_reference,
                        created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        slug,
                        payload.nomination_id,
                        payload.full_name.strip(),
                        payload.profession.strip(),
                        payload.city.strip(),
                        payload.state,
                        payload.institution.strip(),
                        payload.years_of_service.strip(),
                        payload.short_bio.strip(),
                        payload.full_story.strip(),
                        payload.tribute_reason.strip(),
                        payload.photo_url,
                        payload.video_url,
                        payload.video_poster_url,
                        payload.video_message,
                        payload.featured_month,
                        1 if payload.is_monthly_featured else 0,
                        payload.monthly_order,
                        1 if payload.is_weekly_featured else 0,
                        1 if payload.is_published else 0,
                        1 if payload.photo_consent_verified else 0,
                        1 if payload.video_consent_verified else 0,
                        payload.consent_reference.strip(),
                        now,
                        now,
                    ),
                )
                target_id = cur.lastrowid
            else:
                existing = conn.execute("SELECT * FROM honorees WHERE id = ?", (honoree_id,)).fetchone()
                if not existing:
                    raise AppError(404, "Homenageado não encontrado.")
                slug = slugify(payload.slug) if payload.slug else existing["slug"]
                conn.execute(
                    """
                    UPDATE honorees SET
                        slug = ?, full_name = ?, profession = ?, city = ?, state = ?, institution = ?,
                        years_of_service = ?, short_bio = ?, full_story = ?, tribute_reason = ?,
                        photo_url = ?, video_url = ?, video_poster_url = ?, video_message = ?,
                        featured_month = ?, is_monthly_featured = ?, monthly_order = ?,
                        is_weekly_featured = ?, is_published = ?, photo_consent_verified = ?,
                        video_consent_verified = ?, consent_reference = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        slug,
                        payload.full_name.strip(),
                        payload.profession.strip(),
                        payload.city.strip(),
                        payload.state,
                        payload.institution.strip(),
                        payload.years_of_service.strip(),
                        payload.short_bio.strip(),
                        payload.full_story.strip(),
                        payload.tribute_reason.strip(),
                        payload.photo_url,
                        payload.video_url,
                        payload.video_poster_url,
                        payload.video_message,
                        payload.featured_month,
                        1 if payload.is_monthly_featured else 0,
                        payload.monthly_order,
                        1 if payload.is_weekly_featured else 0,
                        1 if payload.is_published else 0,
                        1 if payload.photo_consent_verified else 0,
                        1 if payload.video_consent_verified else 0,
                        payload.consent_reference.strip(),
                        now,
                        honoree_id,
                    ),
                )
                target_id = honoree_id

            self._audit(
                conn,
                actor_user_id=actor["id"],
                actor_email=actor["email"],
                action="upsert_honoree",
                entity_type="honoree",
                entity_id=str(target_id),
                details={"slug": slug, "is_published": payload.is_published, "is_weekly": payload.is_weekly_featured},
                ip_address=ip_address,
            )
            row = conn.execute("SELECT * FROM honorees WHERE id = ?", (target_id,)).fetchone()
        return dict(row)

    def upsert_campaign(
        self,
        actor: dict[str, Any],
        payload: CampaignUpsert,
        campaign_id: Optional[int],
        ip_address: Optional[str],
    ) -> dict[str, Any]:
        self.require_permission(actor, "manage_campaigns")
        now = utc_iso()
        with self.db.transaction() as conn:
            h = conn.execute("SELECT id FROM honorees WHERE id = ?", (payload.honoree_id,)).fetchone()
            if not h:
                raise AppError(404, "Homenageado não encontrado.")

            closed_at = now if payload.status in {"closed", "completed", "cancelled"} else None
            if campaign_id is None:
                cur = conn.execute(
                    """
                    INSERT INTO campaigns (honoree_id, title, goal_cents, status, starts_at, ends_at, closed_at, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        payload.honoree_id,
                        payload.title.strip(),
                        payload.goal_cents,
                        payload.status,
                        payload.starts_at or now,
                        payload.ends_at,
                        closed_at,
                        now,
                        now,
                    ),
                )
                target_id = cur.lastrowid
            else:
                existing = conn.execute("SELECT * FROM campaigns WHERE id = ?", (campaign_id,)).fetchone()
                if not existing:
                    raise AppError(404, "Campanha não encontrada.")
                conn.execute(
                    """
                    UPDATE campaigns SET
                        honoree_id = ?, title = ?, goal_cents = ?, status = ?,
                        starts_at = ?, ends_at = ?, closed_at = COALESCE(?, closed_at), updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        payload.honoree_id,
                        payload.title.strip(),
                        payload.goal_cents,
                        payload.status,
                        payload.starts_at or existing["starts_at"],
                        payload.ends_at,
                        closed_at,
                        now,
                        campaign_id,
                    ),
                )
                target_id = campaign_id

            self._audit(
                conn,
                actor_user_id=actor["id"],
                actor_email=actor["email"],
                action="upsert_campaign",
                entity_type="campaign",
                entity_id=str(target_id),
                details={"honoree_id": payload.honoree_id, "goal_cents": payload.goal_cents, "status": payload.status},
                ip_address=ip_address,
            )
            row = conn.execute("SELECT * FROM campaigns WHERE id = ?", (target_id,)).fetchone()
            return self._campaign_summary_from_conn(conn, row)

    def record_transfer(
        self,
        actor: dict[str, Any],
        payload: TransferRecordCreate,
        ip_address: Optional[str],
    ) -> dict[str, Any]:
        self.require_permission(actor, "record_transfers")
        now = utc_iso()
        masked_dest = mask_pix_key(payload.masked_pix_destination)
        with self.db.transaction() as conn:
            camp = conn.execute("SELECT * FROM campaigns WHERE id = ?", (payload.campaign_id,)).fetchone()
            if not camp:
                raise AppError(404, "Campanha não encontrada.")
            summary = self._campaign_summary_from_conn(conn, camp)
            honoree_share, platform_share = compute_split_95_5(summary["net_base_cents"])
            cur = conn.execute(
                """
                INSERT INTO transfers (
                    campaign_id, honoree_id, gross_confirmed_cents, refunded_cents, net_base_cents,
                    honoree_share_cents, platform_share_cents, processing_costs_cents,
                    transferred_cents, masked_pix_destination, receipt_code, receipt_public_url,
                    notes, transferred_at, recorded_by, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    camp["id"],
                    camp["honoree_id"],
                    summary["gross_confirmed_cents"],
                    summary["refunded_cents"],
                    summary["net_base_cents"],
                    honoree_share,
                    platform_share,
                    payload.processing_costs_cents,
                    payload.transferred_cents,
                    masked_dest,
                    payload.receipt_code.strip(),
                    payload.receipt_public_url,
                    (payload.notes or "").strip() or None,
                    payload.transferred_at or now,
                    actor["id"],
                    now,
                ),
            )
            tid = cur.lastrowid
            if summary["transferred_cents"] + payload.transferred_cents >= honoree_share and honoree_share > 0:
                conn.execute(
                    "UPDATE campaigns SET status = 'completed', closed_at = COALESCE(closed_at, ?), updated_at = ? WHERE id = ?",
                    (now, now, camp["id"]),
                )
            self._audit(
                conn,
                actor_user_id=actor["id"],
                actor_email=actor["email"],
                action="record_transfer",
                entity_type="transfer",
                entity_id=str(tid),
                details={
                    "campaign_id": camp["id"],
                    "transferred_cents": payload.transferred_cents,
                    "honoree_share_cents": honoree_share,
                    "receipt_code": payload.receipt_code.strip(),
                },
                ip_address=ip_address,
            )
            row = conn.execute("SELECT * FROM transfers WHERE id = ?", (tid,)).fetchone()
        return dict(row)

    def create_delivery_video(
        self,
        actor: dict[str, Any],
        payload: DeliveryVideoCreate,
        ip_address: Optional[str],
    ) -> dict[str, Any]:
        self.require_permission(actor, "manage_videos")
        if payload.is_published and not payload.consent_verified:
            raise AppError(400, "LGPD: não é permitido publicar vídeo sem autorização formal verificada.")
        now = utc_iso()
        with self.db.transaction() as conn:
            h = conn.execute("SELECT id FROM honorees WHERE id = ?", (payload.honoree_id,)).fetchone()
            if not h:
                raise AppError(404, "Homenageado não encontrado.")
            cur = conn.execute(
                """
                INSERT INTO delivery_videos (
                    honoree_id, campaign_id, title, video_url, thumbnail_url,
                    transferred_cents, delivered_at, honoree_message,
                    consent_verified, is_published, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.honoree_id,
                    payload.campaign_id,
                    payload.title.strip(),
                    payload.video_url.strip(),
                    payload.thumbnail_url,
                    payload.transferred_cents,
                    payload.delivered_at.strip(),
                    payload.honoree_message.strip(),
                    1 if payload.consent_verified else 0,
                    1 if payload.is_published else 0,
                    now,
                ),
            )
            vid = cur.lastrowid
            self._audit(
                conn,
                actor_user_id=actor["id"],
                actor_email=actor["email"],
                action="create_delivery_video",
                entity_type="delivery_video",
                entity_id=str(vid),
                details={"honoree_id": payload.honoree_id, "is_published": payload.is_published},
                ip_address=ip_address,
            )
            row = conn.execute("SELECT * FROM delivery_videos WHERE id = ?", (vid,)).fetchone()
        return dict(row)

    def update_site_content(
        self,
        actor: dict[str, Any],
        payload: SiteContentUpdate,
        ip_address: Optional[str],
    ) -> dict[str, Any]:
        self.require_permission(actor, "manage_content")
        now = utc_iso()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO site_contents (key, value, updated_by, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_by = excluded.updated_by, updated_at = excluded.updated_at
                """,
                (payload.key.strip(), payload.value.strip(), actor["id"], now),
            )
            self._audit(
                conn,
                actor_user_id=actor["id"],
                actor_email=actor["email"],
                action="update_site_content",
                entity_type="site_content",
                entity_id=payload.key.strip(),
                details={"length": len(payload.value.strip())},
                ip_address=ip_address,
            )
        return {"key": payload.key.strip(), "value": payload.value.strip(), "updated_at": now}

    def create_database_backup(self, actor: dict[str, Any], ip_address: Optional[str]) -> dict[str, Any]:
        self.require_permission(actor, "create_backup")
        self.settings.backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        dest = self.settings.backup_dir / f"tributoemvida-{stamp}.db"
        with self.db.read() as conn:
            backup_conn = sqlite3.connect(str(dest))
            try:
                conn.backup(backup_conn)
            finally:
                backup_conn.close()
        with self.db.transaction() as conn:
            self._audit(
                conn,
                actor_user_id=actor["id"],
                actor_email=actor["email"],
                action="database_backup",
                entity_type="backup",
                entity_id=dest.name,
                details={"size_bytes": dest.stat().st_size},
                ip_address=ip_address,
            )
        return {"filename": dest.name, "size_bytes": dest.stat().st_size}

    # ---------- Patrocinadores, Órgãos e Prestadores de Serviços ----------
    def list_published_sponsors(self, category: Optional[str] = None) -> list[dict[str, Any]]:
        clauses = ["is_published = 1", "status = 'approved'"]
        params: list[Any] = []
        if category:
            clauses.append("category = ?")
            params.append(category.strip())
        where_sql = " AND ".join(clauses)
        with self.db.read() as conn:
            rows = conn.execute(
                f"""
                SELECT id, organization_name, category, sector, city, state, support_type,
                       description, logo_url, website_url, display_order
                FROM sponsors
                WHERE {where_sql}
                ORDER BY display_order ASC, id DESC
                """,
                params,
            ).fetchall()
        return [dict(r) for r in rows]

    def apply_sponsor(self, payload: SponsorApply, ip_address: Optional[str]) -> dict[str, Any]:
        if payload.website_trap.strip():
            raise AppError(400, "Submissão rejeitada pela validação anti-spam.")
        now = utc_iso()
        masked_doc = mask_pix_key(payload.document_number) if payload.document_number.strip() else ""
        with self.db.transaction() as conn:
            cur = conn.execute(
                """
                INSERT INTO sponsors (
                    organization_name, category, sector, city, state, support_type,
                    description, logo_url, website_url, contact_name, contact_email,
                    contact_phone, masked_document, lgpd_consent, status, is_published,
                    display_order, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'pending', 0, 0, ?, ?)
                """,
                (
                    payload.organization_name.strip(),
                    payload.category,
                    payload.sector.strip(),
                    payload.city.strip(),
                    payload.state,
                    payload.support_type,
                    payload.description.strip(),
                    payload.logo_url,
                    (payload.website_url or "").strip() or None,
                    payload.contact_name.strip(),
                    payload.contact_email,
                    payload.contact_phone.strip(),
                    masked_doc,
                    now,
                    now,
                ),
            )
            sid = cur.lastrowid
            self._audit(
                conn,
                actor_user_id=None,
                actor_email="public_sponsor_form",
                action="sponsor_applied",
                entity_type="sponsor",
                entity_id=str(sid),
                details={"category": payload.category, "support_type": payload.support_type, "state": payload.state},
                ip_address=ip_address,
            )
        return {
            "id": sid,
            "status": "pending",
            "message": (
                "Cadastro de patrocínio/parceria recebido com sucesso. Nossa equipe analisará a compatibilidade "
                "institucional e entrará em contato antes de qualquer publicação."
            ),
        }

    def review_sponsor(
        self,
        actor: dict[str, Any],
        sponsor_id: int,
        payload: SponsorReview,
        ip_address: Optional[str],
    ) -> dict[str, Any]:
        self.require_permission(actor, "manage_content")
        now = utc_iso()
        pub_flag = 1 if (payload.status == "approved" and payload.is_published) else 0
        with self.db.transaction() as conn:
            row = conn.execute("SELECT id FROM sponsors WHERE id = ?", (sponsor_id,)).fetchone()
            if not row:
                raise AppError(404, "Patrocinador ou parceiro não encontrado.")
            conn.execute(
                """
                UPDATE sponsors
                SET status = ?, is_published = ?, review_notes = ?, reviewed_by = ?, reviewed_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (payload.status, pub_flag, payload.review_notes, actor["id"], now, now, sponsor_id),
            )
            self._audit(
                conn,
                actor_user_id=actor["id"],
                actor_email=actor["email"],
                action="review_sponsor",
                entity_type="sponsor",
                entity_id=str(sponsor_id),
                details={"status": payload.status, "is_published": bool(pub_flag)},
                ip_address=ip_address,
            )
            updated = conn.execute("SELECT * FROM sponsors WHERE id = ?", (sponsor_id,)).fetchone()
        return dict(updated)

    def upsert_sponsor(
        self,
        actor: dict[str, Any],
        payload: SponsorUpsert,
        sponsor_id: Optional[int],
        ip_address: Optional[str],
    ) -> dict[str, Any]:
        self.require_permission(actor, "manage_content")
        now = utc_iso()
        pub_flag = 1 if (payload.is_published and payload.status == "approved") else 0
        with self.db.transaction() as conn:
            if sponsor_id is None:
                cur = conn.execute(
                    """
                    INSERT INTO sponsors (
                        organization_name, category, sector, city, state, support_type,
                        description, logo_url, website_url, status, is_published,
                        display_order, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        payload.organization_name.strip(),
                        payload.category,
                        payload.sector.strip(),
                        payload.city.strip(),
                        payload.state,
                        payload.support_type,
                        payload.description.strip(),
                        payload.logo_url,
                        (payload.website_url or "").strip() or None,
                        payload.status,
                        pub_flag,
                        payload.display_order,
                        now,
                        now,
                    ),
                )
                target_id = cur.lastrowid
            else:
                existing = conn.execute("SELECT id FROM sponsors WHERE id = ?", (sponsor_id,)).fetchone()
                if not existing:
                    raise AppError(404, "Patrocinador ou parceiro não encontrado.")
                conn.execute(
                    """
                    UPDATE sponsors
                    SET organization_name = ?, category = ?, sector = ?, city = ?, state = ?,
                        support_type = ?, description = ?, logo_url = ?, website_url = ?,
                        status = ?, is_published = ?, display_order = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        payload.organization_name.strip(),
                        payload.category,
                        payload.sector.strip(),
                        payload.city.strip(),
                        payload.state,
                        payload.support_type,
                        payload.description.strip(),
                        payload.logo_url,
                        (payload.website_url or "").strip() or None,
                        payload.status,
                        pub_flag,
                        payload.display_order,
                        now,
                        sponsor_id,
                    ),
                )
                target_id = sponsor_id
            self._audit(
                conn,
                actor_user_id=actor["id"],
                actor_email=actor["email"],
                action="upsert_sponsor",
                entity_type="sponsor",
                entity_id=str(target_id),
                details={"organization_name": payload.organization_name.strip(), "category": payload.category},
                ip_address=ip_address,
            )
            row = conn.execute("SELECT * FROM sponsors WHERE id = ?", (target_id,)).fetchone()
        return dict(row)
