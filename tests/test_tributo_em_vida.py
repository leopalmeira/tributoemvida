from __future__ import annotations

import hashlib
import hmac
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TRIBUTO_ROOT = Path(__file__).resolve().parent.parent
if str(TRIBUTO_ROOT) not in sys.path:
    sys.path.insert(0, str(TRIBUTO_ROOT))

from app.config import Settings
from app.finance import compute_split_95_5
from app.main import create_app
from app.pix_providers import TestOnlyPixProvider
from app.security import mask_pix_key


def _make_settings(tmp_path: Path, **overrides) -> Settings:
    defaults = dict(
        env="development",
        database_path=tmp_path / "tributo_test.db",
        upload_dir=tmp_path / "uploads",
        backup_dir=tmp_path / "backups",
        secret_key="test-secret-key-not-for-prod",
        bootstrap_admin_email="admin@tributoemvida.org",
        bootstrap_admin_password="SuperStrongPassword!2026",
        pix_provider="unconfigured",
    )
    defaults.update(overrides)
    return Settings(**defaults)


def _sign_test_webhook(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def test_split_95_5_exactness_and_masking():
    assert compute_split_95_5(1_000_000) == (950_000, 50_000)  # R$ 10.000 -> R$ 9.500 / R$ 500
    assert compute_split_95_5(100) == (95, 5)
    assert compute_split_95_5(200) == (190, 10)
    assert compute_split_95_5(500) == (475, 25)
    assert compute_split_95_5(1000) == (950, 50)
    assert mask_pix_key("123.456.789-00") == "***.456.789-**"
    assert mask_pix_key("joao.silva@exemplo.com.br") == "jo***@exemplo.com.br"


def test_all_13_routes_and_security_headers(tmp_path: Path):
    app = create_app(_make_settings(tmp_path))
    client = TestClient(app)

    routes = [
        "/", "/homenageados", "/homenageado/qualquer-slug",
        "/homenageado-da-semana", "/homenageados-do-mes", "/indicar",
        "/como-funciona", "/transparencia", "/videos", "/sobre",
        "/patrocinadores", "/privacidade", "/termos", "/admin",
    ]
    for r in routes:
        resp = client.get(r)
        assert resp.status_code == 200, f"Route {r} failed"
        assert resp.headers["x-content-type-options"] == "nosniff"
        assert resp.headers["x-frame-options"] == "DENY"
        assert "Tributo em Vida" in resp.text

    assert client.get("/robots.txt").status_code == 200
    assert client.get("/sitemap.xml").status_code == 200


def test_public_empty_state_has_zero_fake_numbers(tmp_path: Path):
    app = create_app(_make_settings(tmp_path))
    client = TestClient(app)

    home = client.get("/api/v1/public/home").json()
    assert home["monthly_honorees"] == []
    assert home["weekly_honoree"] is None
    assert home["floating_honorees"] == []
    assert home["pix_ready"] is False
    assert len(home["contribution_tiers"]) == 4

    transp = client.get("/api/v1/public/transparency").json()
    assert transp["total_collected_cents"] == 0
    assert transp["total_transferred_cents"] == 0
    assert transp["confirmed_contributions_count"] == 0


def test_nomination_lgpd_honeypot_and_upload_validation(tmp_path: Path):
    app = create_app(_make_settings(tmp_path))
    client = TestClient(app)

    # Reject non-image bytes
    bad_up = client.post("/api/v1/uploads/photo", content=b"not-an-image", headers={"Content-Type": "application/octet-stream"})
    assert bad_up.status_code == 400

    # Accept valid PNG header
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    good_up = client.post("/api/v1/uploads/photo", content=png_bytes, headers={"Content-Type": "image/png"})
    assert good_up.status_code == 200
    photo_url = good_up.json()["url"]
    assert photo_url.startswith("/uploads/photos/")

    # Reject honeypot spam
    spam_resp = client.post("/api/v1/nominations", json={
        "honoree_name": "Prof. Carlos",
        "profession": "Professor",
        "city": "Belo Horizonte",
        "state": "MG",
        "institution": "Escola Estadual",
        "years_of_service": "30 anos",
        "story": "Trinta anos dedicados ao ensino público com muito amor e cuidado aos alunos.",
        "reason": "Transformou gerações inteiras da comunidade escolar.",
        "nominator_name": "Maria",
        "nominator_email": "maria@exemplo.org",
        "nominator_phone": "31999990000",
        "lgpd_consent": True,
        "website_trap": "http://spam.example",
    })
    assert spam_resp.status_code == 400

    # Valid nomination remains pending (not auto-published)
    ok_resp = client.post("/api/v1/nominations", json={
        "honoree_name": "Prof. Carlos Alberto",
        "profession": "Professor",
        "city": "Belo Horizonte",
        "state": "MG",
        "institution": "Escola Estadual Central",
        "years_of_service": "32 anos",
        "story": "Mais de três décadas ensinando matemática e acolhendo jovens da rede pública.",
        "reason": "Dedicação exemplar e reconhecimento unânime de ex-alunos.",
        "photo_url": photo_url,
        "nominator_name": "Maria Souza",
        "nominator_email": "maria@exemplo.org",
        "nominator_phone": "31999990000",
        "lgpd_consent": True,
    })
    assert ok_resp.status_code == 201
    assert ok_resp.json()["status"] == "pending"
    assert client.get("/api/v1/public/honorees").json()["total"] == 0


def test_end_to_end_admin_pix_webhook_idempotency_refund_and_transfer(tmp_path: Path):
    webhook_secret = "whsec_test_tributo_2026"
    provider = TestOnlyPixProvider(webhook_secret=webhook_secret)
    app = create_app(_make_settings(tmp_path), pix_provider_override=provider)
    client = TestClient(app)

    # Admin login
    login_resp = client.post("/api/v1/admin/login", json={
        "email": "admin@tributoemvida.org",
        "password": "SuperStrongPassword!2026",
    })
    assert login_resp.status_code == 200

    # LGPD block: cannot publish photo without photo_consent_verified
    bad_h = client.post("/api/v1/admin/honorees", json={
        "full_name": "Dona Helena",
        "profession": "Enfermeira",
        "city": "Recife",
        "state": "PE",
        "years_of_service": "29 anos",
        "short_bio": "Enfermeira dedicada à atenção básica em Recife por quase três décadas.",
        "full_story": "Trabalhou incansavelmente em postos de saúde cuidando de famílias inteiras.",
        "tribute_reason": "Carinho, paciência e vocação exemplar no atendimento à comunidade.",
        "photo_url": "/static/assets/illustrative/enfermeira.jpg",
        "is_published": True,
        "photo_consent_verified": False,
    })
    assert bad_h.status_code == 400

    # Create published honoree with verified consent
    h_resp = client.post("/api/v1/admin/honorees", json={
        "full_name": "Helena Costa",
        "profession": "Enfermeira",
        "city": "Recife",
        "state": "PE",
        "institution": "Unidade de Saúde da Família",
        "years_of_service": "29 anos",
        "short_bio": "Enfermeira dedicada à atenção básica em Recife por quase três décadas.",
        "full_story": "Trabalhou incansavelmente em postos de saúde cuidando de famílias inteiras.",
        "tribute_reason": "Carinho, paciência e vocação exemplar no atendimento à comunidade.",
        "photo_url": "/static/assets/illustrative/enfermeira.jpg",
        "featured_month": "Dezembro/2026",
        "is_monthly_featured": True,
        "is_weekly_featured": True,
        "is_published": True,
        "photo_consent_verified": True,
        "consent_reference": "Termo-LGPD-2026-01",
    })
    assert h_resp.status_code == 201
    honoree = h_resp.json()

    # Open campaign (goal R$ 100,00 = 10.000 cents)
    camp_resp = client.post("/api/v1/admin/campaigns", json={
        "honoree_id": honoree["id"],
        "title": "Homenagem à Enfermeira Helena Costa",
        "goal_cents": 10000,
        "status": "open",
    })
    assert camp_resp.status_code == 201
    camp_id = camp_resp.json()["id"]

    # Invalid Pix amount (not in 100, 200, 500, 1000) must fail
    bad_pix = client.post("/api/v1/contributions/pix", json={
        "campaign_id": camp_id,
        "amount_cents": 750,
    })
    assert bad_pix.status_code == 422

    # Create two individual Pix charges (R$ 10,00 and R$ 5,00)
    c1 = client.post("/api/v1/contributions/pix", json={
        "campaign_id": camp_id,
        "amount_cents": 1000,
        "idempotency_key": "idem-1",
    }).json()
    c2 = client.post("/api/v1/contributions/pix", json={
        "campaign_id": camp_id,
        "amount_cents": 500,
        "idempotency_key": "idem-2",
    }).json()
    assert c1["tx_id"] != c2["tx_id"]
    assert c1["pix_copy_paste"] != c2["pix_copy_paste"]
    assert "<svg" in c1["qr_code_svg"]

    # Pending charges MUST NOT count in transparency or campaign totals
    assert client.get("/api/v1/public/transparency").json()["total_collected_cents"] == 0

    # Forged webhook signature MUST be rejected
    forged_body = json.dumps({
        "event_id": "evt_1",
        "event_type": "payment_confirmed",
        "tx_id": c1["tx_id"],
    }).encode("utf-8")
    forged_resp = client.post(
        "/api/v1/webhooks/pix/test_psp",
        content=forged_body,
        headers={"x-pix-signature": "invalid", "Content-Type": "application/json"},
    )
    assert forged_resp.status_code == 401

    # Valid webhook confirms c1 (R$ 10,00 = 1000 cents)
    sig1 = _sign_test_webhook(webhook_secret, forged_body)
    wh1 = client.post(
        "/api/v1/webhooks/pix/test_psp",
        content=forged_body,
        headers={"x-pix-signature": sig1, "Content-Type": "application/json"},
    )
    assert wh1.status_code == 200
    assert wh1.json()["status"] == "confirmed"

    # Duplicate webhook MUST NOT double count
    wh1_dup = client.post(
        "/api/v1/webhooks/pix/test_psp",
        content=forged_body,
        headers={"x-pix-signature": sig1, "Content-Type": "application/json"},
    )
    assert wh1_dup.status_code == 200
    assert wh1_dup.json()["duplicate"] is True

    # Confirm c2 (R$ 5,00 = 500 cents) -> total 1500 cents
    body2 = json.dumps({
        "event_id": "evt_2",
        "event_type": "payment_confirmed",
        "tx_id": c2["tx_id"],
    }).encode("utf-8")
    client.post(
        "/api/v1/webhooks/pix/test_psp",
        content=body2,
        headers={"x-pix-signature": _sign_test_webhook(webhook_secret, body2), "Content-Type": "application/json"},
    )

    # Refund c2 -> net confirmed returns to 1000 cents (950 honoree / 50 platform)
    body3 = json.dumps({
        "event_id": "evt_3",
        "event_type": "payment_refunded",
        "tx_id": c2["tx_id"],
    }).encode("utf-8")
    client.post(
        "/api/v1/webhooks/pix/test_psp",
        content=body3,
        headers={"x-pix-signature": _sign_test_webhook(webhook_secret, body3), "Content-Type": "application/json"},
    )

    transp = client.get("/api/v1/public/transparency").json()
    assert transp["total_collected_cents"] == 1000
    assert transp["total_refunded_cents"] == 500
    assert transp["honoree_reserved_cents"] == 950
    assert transp["platform_maintenance_cents"] == 50

    # Record Pix transfer with raw CPF -> must be masked in public transparency
    tr = client.post("/api/v1/admin/transfers", json={
        "campaign_id": camp_id,
        "transferred_cents": 950,
        "processing_costs_cents": 20,
        "masked_pix_destination": "12345678901",
        "receipt_code": "E999888777",
    })
    assert tr.status_code == 201

    transp_after = client.get("/api/v1/public/transparency").json()
    assert transp_after["total_transferred_cents"] == 950
    assert transp_after["transfers"][0]["masked_pix_destination"] == "***.456.789-**"

    # RBAC check: reviewer cannot create users or record transfers
    client.post("/api/v1/admin/users", json={
        "name": "Revisor",
        "email": "rev@tributoemvida.org",
        "password": "ReviewerPassword!2026",
        "role": "reviewer",
    })
    client.post("/api/v1/admin/logout")
    client.post("/api/v1/admin/login", json={
        "email": "rev@tributoemvida.org",
        "password": "ReviewerPassword!2026",
    })
    forbidden = client.post("/api/v1/admin/transfers", json={
        "campaign_id": camp_id,
        "transferred_cents": 100,
        "masked_pix_destination": "12345678901",
        "receipt_code": "E000",
    })
    assert forbidden.status_code == 403


def test_unconfigured_pix_provider_fails_honestly_with_missing_env(tmp_path: Path):
    app = create_app(_make_settings(tmp_path))
    client = TestClient(app)
    client.post("/api/v1/admin/login", json={
        "email": "admin@tributoemvida.org",
        "password": "SuperStrongPassword!2026",
    })
    h = client.post("/api/v1/admin/honorees", json={
        "full_name": "João Ferreira",
        "profession": "Gari",
        "city": "Curitiba",
        "state": "PR",
        "years_of_service": "25 anos",
        "short_bio": "Trabalhou por 25 anos mantendo as ruas de Curitiba limpas e acolhedoras.",
        "full_story": "Exemplo de alegria, respeito aos moradores e cuidado diário com a cidade.",
        "tribute_reason": "Reconhecimento popular por sua dedicação incansável.",
        "is_published": True,
    }).json()
    c = client.post("/api/v1/admin/campaigns", json={
        "honoree_id": h["id"],
        "title": "Homenagem ao João",
        "goal_cents": 50000,
        "status": "open",
    }).json()

    resp = client.post("/api/v1/contributions/pix", json={
        "campaign_id": c["id"],
        "amount_cents": 500,
    })
    assert resp.status_code == 503
    assert "missing_env" in resp.json()["details"]


def test_sponsors_and_service_providers_workflow(tmp_path: Path):
    app = create_app(_make_settings(tmp_path))
    client = TestClient(app)

    # Public application stays pending (not auto-published)
    apply_resp = client.post("/api/v1/sponsors/apply", json={
        "organization_name": "Studio Luz Audiovisual",
        "category": "prestador_servicos",
        "sector": "Produção de Vídeo",
        "city": "São Paulo",
        "state": "SP",
        "support_type": "prestacao_servicos",
        "description": "Apoio voluntário na gravação e edição das entregas aos homenageados.",
        "contact_name": "Fernanda Lima",
        "contact_email": "fernanda@studioluz.example.com",
        "contact_phone": "11999990000",
        "document_number": "12.345.678/0001-99",
        "lgpd_consent": True,
    })
    assert apply_resp.status_code == 201
    sid = apply_resp.json()["id"]
    assert apply_resp.json()["status"] == "pending"
    assert client.get("/api/v1/public/sponsors").json()["total"] == 0

    # Admin approves and publishes
    client.post("/api/v1/admin/login", json={
        "email": "admin@tributoemvida.org",
        "password": "SuperStrongPassword!2026",
    })
    rev = client.post(f"/api/v1/admin/sponsors/{sid}/review", json={
        "status": "approved",
        "is_published": True,
    })
    assert rev.status_code == 200

    pub = client.get("/api/v1/public/sponsors?category=prestador_servicos").json()
    assert pub["total"] == 1
    assert pub["items"][0]["organization_name"] == "Studio Luz Audiovisual"
    assert "contact_email" not in pub["items"][0]
    assert "masked_document" not in pub["items"][0]
