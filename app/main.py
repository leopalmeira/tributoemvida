from __future__ import annotations

import base64
import html
import logging
from email.parser import BytesParser
from email.policy import default as email_policy
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings, load_settings
from .database import Database
from .models import (
    AdminLoginRequest,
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
from .pix_providers import BasePixProvider, build_pix_provider
from .security import SlidingWindowRateLimiter
from .service import AppError, TributoService
from .storage import MediaStorage, MediaUploadError

logger = logging.getLogger("tributoemvida")
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

ROUTE_SEO = {
    "/": (
        "Tributo em Vida — Quem dedica uma vida a servir merece ser homenageado em vida",
        "Plataforma nacional independente de reconhecimento e contribuição popular via Pix a profissionais que dedicaram suas vidas a servir a sociedade.",
    ),
    "/homenageados": (
        "Homenageados — Galeria Nacional | Tributo em Vida",
        "Conheça histórias de profissionais brasileiros homenageados em vida e acompanhe o memorial nacional de reconhecimento.",
    ),
    "/homenageado-da-semana": (
        "Nosso Homenageado da Semana | Tributo em Vida",
        "Acompanhe a história e participe com uma contribuição via Pix para o homenageado da semana.",
    ),
    "/homenageados-do-mes": (
        "Servidores do Mês | Tributo em Vida",
        "Quem merece nossa gratidão? Conheça a seleção mensal de profissionais que dedicaram suas vidas ao próximo.",
    ),
    "/indicar": (
        "Indicar um Profissional | Tributo em Vida",
        "Indique professores, médicos, bombeiros, policiais, garis, enfermeiros e outros profissionais que merecem reconhecimento em vida.",
    ),
    "/como-funciona": (
        "Como Funciona — Regra 95% / 5% | Tributo em Vida",
        "Entenda as 4 etapas da homenagem coletiva e como 95% de cada contribuição via Pix vai para o homenageado.",
    ),
    "/transparencia": (
        "Transparência e Prestação de Contas | Tributo em Vida",
        "Transparência é uma forma de respeito. Acompanhe arrecadações confirmadas, repasses, estornos e prestação de contas por campanha.",
    ),
    "/videos": (
        "Vídeos das Entregas | Tributo em Vida",
        "Gratidão que se transforma em gesto. Assista aos registros autorizados das entregas aos profissionais homenageados.",
    ),
    "/sobre": (
        "Sobre o Movimento | Tributo em Vida",
        "Conheça a missão independente do Tributo em Vida — movimento nacional de gratidão e valorização humana.",
    ),
    "/patrocinadores": (
        "Empresas Patrocinadoras e Prestadores de Serviços | Tributo em Vida",
        "Empresas, instituições e prestadores de serviços que apoiam o movimento nacional de reconhecimento Tributo em Vida.",
    ),
    "/privacidade": (
        "Política de Privacidade e LGPD | Tributo em Vida",
        "Saiba como protegemos dados pessoais, autorizações de imagem e informações financeiras conforme a LGPD.",
    ),
    "/termos": (
        "Termos de Uso | Tributo em Vida",
        "Condições gerais de participação, indicações, contribuições via Pix e independência institucional da plataforma Tributo em Vida.",
    ),
    "/admin": (
        "Painel Administrativo | Tributo em Vida",
        "Área restrita de curadoria, gestão de campanhas, prestação de contas e auditoria do Tributo em Vida.",
    ),
}


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _extract_token(request: Request) -> Optional[str]:
    cookie_tok = request.cookies.get("tev_session")
    if cookie_tok:
        return cookie_tok
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return None


def create_app(
    settings: Optional[Settings] = None,
    pix_provider_override: Optional[BasePixProvider] = None,
) -> FastAPI:
    cfg = settings or load_settings()
    if cfg.is_production and not cfg.secret_key:
        raise RuntimeError("TRIBUTO_SECRET_KEY é obrigatória quando TRIBUTO_ENV=production.")

    db = Database(cfg.database_path)
    pix_provider = pix_provider_override or build_pix_provider(cfg)
    service = TributoService(cfg, db, pix_provider)
    storage = MediaStorage(cfg)
    limiter = SlidingWindowRateLimiter()

    app = FastAPI(
        title="Tributo em Vida API",
        version="1.0.0",
        docs_url=None if cfg.is_production else "/api/docs",
        redoc_url=None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.allowed_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Idempotency-Key"],
    )

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: https:; "
            "media-src 'self' https:; "
            "frame-src 'self' https://www.youtube.com https://player.vimeo.com; "
            "connect-src 'self'; "
            "font-src 'self' data:; "
            "base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
        )
        if cfg.is_production:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": exc.message, "details": exc.details},
        )

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    app.mount("/uploads", StaticFiles(directory=str(storage.upload_dir)), name="uploads")

    # ---------- Health & SEO ----------
    @app.get("/api/v1/health")
    def health() -> dict:
        pix_ok, missing = pix_provider.is_configured()
        return {
            "status": "ok",
            "service": "tributoemvida",
            "env": cfg.env,
            "pix_provider": pix_provider.name,
            "pix_configured": pix_ok,
            "pix_missing_env": missing if not cfg.is_production else [],
        }

    @app.get("/robots.txt", response_class=PlainTextResponse)
    def robots() -> str:
        base = cfg.domain.rstrip("/")
        return f"User-agent: *\nAllow: /\nDisallow: /admin\nDisallow: /api/\nSitemap: {base}/sitemap.xml\n"

    @app.get("/sitemap.xml")
    def sitemap() -> Response:
        base = cfg.domain.rstrip("/")
        static_paths = [
            "/", "/homenageados", "/homenageado-da-semana", "/homenageados-do-mes",
            "/indicar", "/como-funciona", "/transparencia", "/videos", "/sobre",
            "/patrocinadores", "/privacidade", "/termos",
        ]
        honorees = service.list_published_honorees()
        urls = [f"<url><loc>{base}{p}</loc></url>" for p in static_paths]
        urls.extend(f"<url><loc>{base}/homenageado/{html.escape(h['slug'])}</loc></url>" for h in honorees)
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + "".join(urls)
            + "</urlset>"
        )
        return Response(content=xml, media_type="application/xml")

    # ---------- Public API ----------
    @app.get("/api/v1/public/home")
    def api_public_home() -> dict:
        return service.get_public_home_data()

    @app.get("/api/v1/public/honorees")
    def api_public_honorees(
        profession: Optional[str] = None,
        state: Optional[str] = None,
        city: Optional[str] = None,
        monthly: bool = False,
        completed: bool = False,
    ) -> dict:
        items = service.list_published_honorees(
            profession=profession,
            state=state,
            city=city,
            monthly_only=monthly,
            completed_only=completed,
        )
        return {"items": items, "total": len(items)}

    @app.get("/api/v1/public/honorees/{slug}")
    def api_public_honoree_detail(slug: str) -> dict:
        return service.get_honoree_by_slug(slug)

    @app.get("/api/v1/public/weekly")
    def api_public_weekly() -> dict:
        return {"honoree": service.get_weekly_honoree()}

    @app.get("/api/v1/public/videos")
    def api_public_videos() -> dict:
        items = service.list_published_videos()
        return {"items": items, "total": len(items)}

    @app.get("/api/v1/public/transparency")
    def api_public_transparency() -> dict:
        return service.get_transparency_report()

    @app.get("/api/v1/public/sponsors")
    def api_public_sponsors(category: Optional[str] = None) -> dict:
        items = service.list_published_sponsors(category=category)
        return {"items": items, "total": len(items)}

    @app.post("/api/v1/sponsors/apply", status_code=201)
    def api_apply_sponsor(request: Request, payload: SponsorApply) -> dict:
        ip = _client_ip(request)
        if not limiter.allow(
            f"sponsor:{ip}",
            max_requests=cfg.rate_limit_nomination_max,
            window_seconds=cfg.rate_limit_window_sec,
        ):
            raise HTTPException(status_code=429, detail="Muitas solicitações seguidas. Aguarde alguns minutos.")
        return service.apply_sponsor(payload, ip_address=ip)

    @app.post("/api/v1/uploads/photo")
    async def api_upload_photo(request: Request, category: str = "photos") -> dict:
        ip = _client_ip(request)
        if not limiter.allow(f"upload:{ip}", max_requests=15, window_seconds=cfg.rate_limit_window_sec):
            raise HTTPException(status_code=429, detail="Muitos envios seguidos. Aguarde um instante.")
        body = await request.body()
        if len(body) > cfg.max_photo_bytes + 1_500_000:
            raise HTTPException(status_code=400, detail="Arquivo excede o tamanho máximo permitido.")

        ctype = (request.headers.get("content-type") or "").lower()
        raw: bytes = b""
        if "multipart/form-data" in ctype:
            msg_bytes = f"Content-Type: {request.headers.get('content-type')}\r\nMIME-Version: 1.0\r\n\r\n".encode("latin1") + body
            msg = BytesParser(policy=email_policy).parsebytes(msg_bytes)
            if msg.is_multipart():
                for part in msg.iter_parts():
                    name = part.get_param("name", header="content-disposition")
                    if name == "file":
                        raw = part.get_payload(decode=True) or b""
                    elif name == "category":
                        category = (part.get_content() or "photos").strip()
        elif "application/json" in ctype:
            import json as _json
            data = _json.loads(body.decode("utf-8"))
            b64 = str(data.get("data_base64", ""))
            if "," in b64:
                b64 = b64.split(",", 1)[1]
            raw = base64.b64decode(b64, validate=True)
            category = str(data.get("category", category))
        else:
            raw = body

        if category == "receipts":
            actor = service.authenticate_session(_extract_token(request))
            service.require_permission(actor, "record_transfers")
        try:
            url = storage.save_photo(raw, category=category)
        except MediaUploadError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"url": url}

    @app.post("/api/v1/nominations", status_code=201)
    def api_create_nomination(request: Request, payload: NominationCreate) -> dict:
        ip = _client_ip(request)
        if not limiter.allow(
            f"nomination:{ip}",
            max_requests=cfg.rate_limit_nomination_max,
            window_seconds=cfg.rate_limit_window_sec,
        ):
            raise HTTPException(status_code=429, detail="Limite de indicações temporariamente atingido. Aguarde alguns minutos.")
        return service.create_nomination(payload, ip_address=ip)

    @app.post("/api/v1/contributions/pix", status_code=201)
    def api_create_pix(request: Request, payload: PixContributionRequest) -> dict:
        ip = _client_ip(request)
        if not limiter.allow(
            f"pix:{ip}",
            max_requests=cfg.rate_limit_pix_max,
            window_seconds=cfg.rate_limit_window_sec,
        ):
            raise HTTPException(status_code=429, detail="Muitas solicitações Pix seguidas. Aguarde um instante.")
        if not payload.idempotency_key:
            hdr_idem = request.headers.get("x-idempotency-key")
            if hdr_idem:
                payload = payload.model_copy(update={"idempotency_key": hdr_idem[:80]})
        return service.create_pix_contribution(payload, ip_address=ip)

    @app.get("/api/v1/contributions/{tx_id}")
    def api_get_contribution(tx_id: str) -> dict:
        return service.get_contribution_status(tx_id)

    @app.post("/api/v1/webhooks/pix/{provider}")
    async def api_pix_webhook(provider: str, request: Request) -> dict:
        raw_body = await request.body()
        headers = {k.lower(): v for k, v in request.headers.items()}
        query_params = dict(request.query_params)
        return service.handle_pix_webhook(
            provider_name=provider.strip().lower(),
            headers=headers,
            raw_body=raw_body,
            query_params=query_params,
            ip_address=_client_ip(request),
        )

    # ---------- Admin API ----------
    @app.post("/api/v1/admin/login")
    def api_admin_login(request: Request, payload: AdminLoginRequest, response: Response) -> dict:
        ip = _client_ip(request)
        if not limiter.allow(
            f"login:{ip}",
            max_requests=cfg.rate_limit_login_max,
            window_seconds=cfg.rate_limit_window_sec,
        ):
            raise HTTPException(status_code=429, detail="Muitas tentativas de acesso. Aguarde um minuto.")
        result = service.login(
            email=payload.email,
            password=payload.password,
            ip_address=ip,
            user_agent=request.headers.get("user-agent"),
        )
        response.set_cookie(
            key="tev_session",
            value=result["token"],
            httponly=True,
            samesite="lax",
            secure=cfg.is_production,
            max_age=cfg.session_ttl_hours * 3600,
            path="/",
        )
        return {"user": result["user"], "expires_at": result["expires_at"], "token": result["token"]}

    @app.post("/api/v1/admin/logout")
    def api_admin_logout(request: Request, response: Response) -> dict:
        token = _extract_token(request)
        if token:
            service.logout(token)
        response.delete_cookie("tev_session", path="/")
        return {"ok": True}

    @app.get("/api/v1/admin/dashboard")
    def api_admin_dashboard(request: Request) -> dict:
        actor = service.authenticate_session(_extract_token(request))
        return service.admin_dashboard(actor)

    @app.get("/api/v1/admin/users")
    def api_admin_list_users(request: Request) -> dict:
        actor = service.authenticate_session(_extract_token(request))
        return {"items": service.list_admin_users(actor)}

    @app.post("/api/v1/admin/users", status_code=201)
    def api_admin_create_user(request: Request, payload: AdminUserCreate) -> dict:
        actor = service.authenticate_session(_extract_token(request))
        return service.create_admin_user(actor, payload, ip_address=_client_ip(request))

    @app.post("/api/v1/admin/nominations/{nomination_id}/review")
    def api_admin_review_nomination(request: Request, nomination_id: int, payload: NominationReview) -> dict:
        actor = service.authenticate_session(_extract_token(request))
        return service.review_nomination(actor, nomination_id, payload, ip_address=_client_ip(request))

    @app.post("/api/v1/admin/honorees", status_code=201)
    def api_admin_create_honoree(request: Request, payload: HonoreeUpsert) -> dict:
        actor = service.authenticate_session(_extract_token(request))
        return service.upsert_honoree(actor, payload, honoree_id=None, ip_address=_client_ip(request))

    @app.put("/api/v1/admin/honorees/{honoree_id}")
    def api_admin_update_honoree(request: Request, honoree_id: int, payload: HonoreeUpsert) -> dict:
        actor = service.authenticate_session(_extract_token(request))
        return service.upsert_honoree(actor, payload, honoree_id=honoree_id, ip_address=_client_ip(request))

    @app.post("/api/v1/admin/campaigns", status_code=201)
    def api_admin_create_campaign(request: Request, payload: CampaignUpsert) -> dict:
        actor = service.authenticate_session(_extract_token(request))
        return service.upsert_campaign(actor, payload, campaign_id=None, ip_address=_client_ip(request))

    @app.put("/api/v1/admin/campaigns/{campaign_id}")
    def api_admin_update_campaign(request: Request, campaign_id: int, payload: CampaignUpsert) -> dict:
        actor = service.authenticate_session(_extract_token(request))
        return service.upsert_campaign(actor, payload, campaign_id=campaign_id, ip_address=_client_ip(request))

    @app.post("/api/v1/admin/transfers", status_code=201)
    def api_admin_record_transfer(request: Request, payload: TransferRecordCreate) -> dict:
        actor = service.authenticate_session(_extract_token(request))
        return service.record_transfer(actor, payload, ip_address=_client_ip(request))

    @app.post("/api/v1/admin/videos", status_code=201)
    def api_admin_create_video(request: Request, payload: DeliveryVideoCreate) -> dict:
        actor = service.authenticate_session(_extract_token(request))
        return service.create_delivery_video(actor, payload, ip_address=_client_ip(request))

    @app.put("/api/v1/admin/contents")
    def api_admin_update_content(request: Request, payload: SiteContentUpdate) -> dict:
        actor = service.authenticate_session(_extract_token(request))
        return service.update_site_content(actor, payload, ip_address=_client_ip(request))

    @app.post("/api/v1/admin/backup")
    def api_admin_backup(request: Request) -> dict:
        actor = service.authenticate_session(_extract_token(request))
        return service.create_database_backup(actor, ip_address=_client_ip(request))

    @app.post("/api/v1/admin/sponsors/{sponsor_id}/review")
    def api_admin_review_sponsor(request: Request, sponsor_id: int, payload: SponsorReview) -> dict:
        actor = service.authenticate_session(_extract_token(request))
        return service.review_sponsor(actor, sponsor_id, payload, ip_address=_client_ip(request))

    @app.post("/api/v1/admin/sponsors", status_code=201)
    def api_admin_create_sponsor(request: Request, payload: SponsorUpsert) -> dict:
        actor = service.authenticate_session(_extract_token(request))
        return service.upsert_sponsor(actor, payload, sponsor_id=None, ip_address=_client_ip(request))

    @app.put("/api/v1/admin/sponsors/{sponsor_id}")
    def api_admin_update_sponsor(request: Request, sponsor_id: int, payload: SponsorUpsert) -> dict:
        actor = service.authenticate_session(_extract_token(request))
        return service.upsert_sponsor(actor, payload, sponsor_id=sponsor_id, ip_address=_client_ip(request))

    # ---------- HTML Page Routes (All 13 Routes) ----------
    def render_page(path: str, title: str, description: str, og_image: str = "/static/assets/og-share.svg") -> HTMLResponse:
        template_path = STATIC_DIR / "index.html"
        raw_html = template_path.read_text(encoding="utf-8")
        canonical = f"{cfg.domain.rstrip('/')}{path}"
        full_og_img = f"{cfg.domain.rstrip('/')}{og_image}" if og_image.startswith("/") else og_image
        rendered = (
            raw_html.replace("__PAGE_TITLE__", html.escape(title))
            .replace("__PAGE_DESCRIPTION__", html.escape(description))
            .replace("__CANONICAL_URL__", html.escape(canonical))
            .replace("__OG_IMAGE__", html.escape(full_og_img))
        )
        return HTMLResponse(content=rendered, status_code=200)

    @app.get("/homenageado/{slug}", response_class=HTMLResponse)
    def page_honoree_detail(slug: str) -> HTMLResponse:
        title = "Homenagem em Vida | Tributo em Vida"
        desc = "Conheça a história e participe com uma contribuição via Pix para este profissional homenageado."
        og_img = "/static/assets/og-share.svg"
        try:
            h = service.get_honoree_by_slug(slug)
            title = f"{h['full_name']} ({h['profession']}) | Tributo em Vida"
            desc = h["short_bio"]
            if h.get("photo_url") and h.get("photo_consent_verified"):
                og_img = h["photo_url"]
        except AppError:
            pass
        return render_page(f"/homenageado/{slug}", title, desc, og_img)

    @app.get("/{full_path:path}", response_class=HTMLResponse)
    def page_catchall(full_path: str) -> HTMLResponse:
        norm = "/" + full_path.strip("/")
        if norm == "//":
            norm = "/"
        if norm.startswith("/api/") or norm.startswith("/static/") or norm.startswith("/uploads/"):
            raise HTTPException(status_code=404, detail="Recurso não encontrado.")
        if norm in ROUTE_SEO:
            title, desc = ROUTE_SEO[norm]
            return render_page(norm, title, desc)
        raise HTTPException(status_code=404, detail="Página não encontrada.")

    return app
