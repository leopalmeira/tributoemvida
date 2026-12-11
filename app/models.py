from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator


ALLOWED_TIERS_CENTS = (100, 200, 500, 1000)

TIER_METADATA = {
    100: {"label": "R$ 1,00", "description": "Um pequeno gesto."},
    200: {"label": "R$ 2,00", "description": "Faça parte da homenagem."},
    500: {"label": "R$ 5,00", "description": "Ajude a transformar uma história em reconhecimento."},
    1000: {"label": "R$ 10,00", "description": "Sua contribuição fortalece essa homenagem."},
}

BRAZIL_STATES = {
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA",
    "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN",
    "RS", "RO", "RR", "SC", "SP", "SE", "TO",
}


class NominationCreate(BaseModel):
    honoree_name: str = Field(..., min_length=3, max_length=120)
    profession: str = Field(..., min_length=2, max_length=80)
    city: str = Field(..., min_length=2, max_length=80)
    state: str = Field(..., min_length=2, max_length=2)
    institution: str = Field(..., min_length=2, max_length=120)
    years_of_service: str = Field(..., min_length=1, max_length=60)
    story: str = Field(..., min_length=30, max_length=4000)
    reason: str = Field(..., min_length=15, max_length=2000)
    photo_url: Optional[str] = Field(default=None, max_length=500)
    nominator_name: str = Field(..., min_length=3, max_length=120)
    nominator_email: str = Field(..., min_length=5, max_length=150)
    nominator_phone: str = Field(..., min_length=8, max_length=30)
    lgpd_consent: bool = Field(...)
    website_trap: str = Field(default="", max_length=100)

    @field_validator("state")
    @classmethod
    def validate_state(cls, v: str) -> str:
        code = v.strip().upper()
        if code not in BRAZIL_STATES:
            raise ValueError("Informe uma UF brasileira válida (ex.: SP, RJ, MG).")
        return code

    @field_validator("nominator_email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        email = v.strip().lower()
        if "@" not in email or "." not in email.split("@")[-1]:
            raise ValueError("Informe um e-mail válido.")
        return email

    @field_validator("lgpd_consent")
    @classmethod
    def validate_consent(cls, v: bool) -> bool:
        if not v:
            raise ValueError("O consentimento de tratamento de dados (LGPD) é obrigatório.")
        return v


class PixContributionRequest(BaseModel):
    campaign_id: int = Field(..., gt=0)
    amount_cents: Literal[100, 200, 500, 1000]
    supporter_note: Optional[str] = Field(default=None, max_length=240)
    idempotency_key: Optional[str] = Field(default=None, max_length=80)


class AdminLoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=150)
    password: str = Field(..., min_length=8, max_length=200)


class AdminUserCreate(BaseModel):
    name: str = Field(..., min_length=3, max_length=120)
    email: str = Field(..., min_length=5, max_length=150)
    password: str = Field(..., min_length=10, max_length=200)
    role: Literal["super_admin", "editor", "finance", "reviewer"] = "editor"


class HonoreeUpsert(BaseModel):
    slug: Optional[str] = Field(default=None, max_length=140)
    nomination_id: Optional[int] = Field(default=None, gt=0)
    full_name: str = Field(..., min_length=3, max_length=140)
    profession: str = Field(..., min_length=2, max_length=80)
    city: str = Field(..., min_length=2, max_length=80)
    state: str = Field(..., min_length=2, max_length=2)
    institution: str = Field(default="", max_length=140)
    years_of_service: str = Field(..., min_length=1, max_length=60)
    short_bio: str = Field(..., min_length=10, max_length=360)
    full_story: str = Field(..., min_length=20, max_length=12000)
    tribute_reason: str = Field(..., min_length=10, max_length=4000)
    photo_url: Optional[str] = Field(default=None, max_length=500)
    video_url: Optional[str] = Field(default=None, max_length=500)
    video_poster_url: Optional[str] = Field(default=None, max_length=500)
    video_message: Optional[str] = Field(default=None, max_length=1000)
    featured_month: Optional[str] = Field(default=None, max_length=40)
    is_monthly_featured: bool = False
    monthly_order: int = 0
    is_weekly_featured: bool = False
    is_published: bool = False
    photo_consent_verified: bool = False
    video_consent_verified: bool = False
    consent_reference: str = Field(default="", max_length=160)

    @field_validator("state")
    @classmethod
    def validate_state(cls, v: str) -> str:
        code = v.strip().upper()
        if code not in BRAZIL_STATES:
            raise ValueError("UF inválida.")
        return code


class CampaignUpsert(BaseModel):
    honoree_id: int = Field(..., gt=0)
    title: str = Field(..., min_length=4, max_length=160)
    goal_cents: int = Field(..., ge=1000, le=500_000_000)
    status: Literal["draft", "open", "closed", "completed", "cancelled"] = "draft"
    starts_at: Optional[str] = Field(default=None, max_length=40)
    ends_at: Optional[str] = Field(default=None, max_length=40)


class NominationReview(BaseModel):
    status: Literal["in_review", "approved", "rejected"]
    review_notes: Optional[str] = Field(default=None, max_length=1000)
    create_honoree_draft: bool = True


class TransferRecordCreate(BaseModel):
    campaign_id: int = Field(..., gt=0)
    processing_costs_cents: int = Field(default=0, ge=0)
    transferred_cents: int = Field(..., ge=0)
    masked_pix_destination: str = Field(..., min_length=4, max_length=120)
    receipt_code: str = Field(..., min_length=4, max_length=80)
    receipt_public_url: Optional[str] = Field(default=None, max_length=500)
    notes: Optional[str] = Field(default=None, max_length=1000)
    transferred_at: Optional[str] = Field(default=None, max_length=40)


class DeliveryVideoCreate(BaseModel):
    honoree_id: int = Field(..., gt=0)
    campaign_id: Optional[int] = Field(default=None, gt=0)
    title: str = Field(..., min_length=4, max_length=160)
    video_url: str = Field(..., min_length=8, max_length=500)
    thumbnail_url: Optional[str] = Field(default=None, max_length=500)
    transferred_cents: int = Field(default=0, ge=0)
    delivered_at: str = Field(..., min_length=4, max_length=40)
    honoree_message: str = Field(default="", max_length=1000)
    consent_verified: bool = False
    is_published: bool = False


class SiteContentUpdate(BaseModel):
    key: str = Field(..., min_length=2, max_length=80)
    value: str = Field(..., min_length=1, max_length=10000)


SPONSOR_CATEGORIES = (
    "empresa_privada",
    "prestador_servicos",
    "instituicao_parceira",
    "orgao_apoiador",
)


class SponsorApply(BaseModel):
    organization_name: str = Field(..., min_length=2, max_length=140)
    category: Literal["empresa_privada", "prestador_servicos", "instituicao_parceira", "orgao_apoiador"]
    sector: str = Field(..., min_length=2, max_length=100)
    city: str = Field(..., min_length=2, max_length=80)
    state: str = Field(..., min_length=2, max_length=2)
    support_type: Literal["patrocinio_financeiro", "prestacao_servicos", "apoio_institucional"]
    description: str = Field(..., min_length=15, max_length=1500)
    website_url: Optional[str] = Field(default=None, max_length=300)
    logo_url: Optional[str] = Field(default=None, max_length=500)
    contact_name: str = Field(..., min_length=3, max_length=120)
    contact_email: str = Field(..., min_length=5, max_length=150)
    contact_phone: str = Field(..., min_length=8, max_length=30)
    document_number: str = Field(default="", max_length=30)
    lgpd_consent: bool = Field(...)
    website_trap: str = Field(default="", max_length=100)

    @field_validator("state")
    @classmethod
    def validate_sponsor_state(cls, v: str) -> str:
        code = v.strip().upper()
        if code not in BRAZIL_STATES:
            raise ValueError("Informe uma UF brasileira válida.")
        return code

    @field_validator("contact_email")
    @classmethod
    def validate_sponsor_email(cls, v: str) -> str:
        email = v.strip().lower()
        if "@" not in email or "." not in email.split("@")[-1]:
            raise ValueError("Informe um e-mail corporativo ou de contato válido.")
        return email

    @field_validator("lgpd_consent")
    @classmethod
    def validate_sponsor_consent(cls, v: bool) -> bool:
        if not v:
            raise ValueError("O consentimento LGPD é obrigatório.")
        return v


class SponsorUpsert(BaseModel):
    organization_name: str = Field(..., min_length=2, max_length=140)
    category: Literal["empresa_privada", "prestador_servicos", "instituicao_parceira", "orgao_apoiador"]
    sector: str = Field(default="", max_length=100)
    city: str = Field(..., min_length=2, max_length=80)
    state: str = Field(..., min_length=2, max_length=2)
    support_type: Literal["patrocinio_financeiro", "prestacao_servicos", "apoio_institucional"]
    description: str = Field(..., min_length=10, max_length=1500)
    website_url: Optional[str] = Field(default=None, max_length=300)
    logo_url: Optional[str] = Field(default=None, max_length=500)
    status: Literal["pending", "approved", "rejected"] = "approved"
    is_published: bool = False
    display_order: int = 0

    @field_validator("state")
    @classmethod
    def validate_upsert_state(cls, v: str) -> str:
        code = v.strip().upper()
        if code not in BRAZIL_STATES:
            raise ValueError("UF inválida.")
        return code


class SponsorReview(BaseModel):
    status: Literal["approved", "rejected"]
    is_published: bool = True
    review_notes: Optional[str] = Field(default=None, max_length=1000)
