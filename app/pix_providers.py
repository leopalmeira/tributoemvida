from __future__ import annotations

import hashlib
import hmac
import io
import json
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Optional

import httpx
import segno

from .config import Settings
from .security import constant_time_equals


class PixConfigurationError(RuntimeError):
    """Raised when no real Pix PSP is configured or credentials are missing."""

    def __init__(self, message: str, missing_vars: list[str]) -> None:
        super().__init__(message)
        self.missing_vars = missing_vars


class PixProviderRequestError(RuntimeError):
    """Raised when the external PSP rejects or fails a Pix charge creation."""


@dataclass(frozen=True)
class PixChargeResult:
    provider: str
    provider_charge_id: str
    pix_copy_paste: str
    qr_code_svg: str
    expires_at: str


@dataclass(frozen=True)
class ParsedWebhookEvent:
    provider: str
    event_id: str
    event_type: str  # payment_confirmed | payment_refunded | payment_disputed | ignored
    tx_id: Optional[str]
    provider_charge_id: Optional[str]
    processing_fee_cents: int
    raw_payload: dict[str, Any]


def generate_qr_svg(payload: str) -> str:
    """Generate a clean inline SVG QR Code using segno (zero external CDN calls)."""
    qr = segno.make(payload, error="M")
    buf = io.BytesIO()
    qr.save(buf, kind="svg", scale=6, border=2, dark="#153C32", light="#FFFFFF", xmldecl=False)
    return buf.getvalue().decode("utf-8")


class BasePixProvider:
    name: str = "base"

    def is_configured(self) -> tuple[bool, list[str]]:
        raise NotImplementedError

    def create_charge(
        self,
        *,
        tx_id: str,
        amount_cents: int,
        description: str,
        expires_minutes: int = 30,
        webhook_url: str = "",
    ) -> PixChargeResult:
        raise NotImplementedError

    def verify_webhook_signature(
        self,
        *,
        headers: Mapping[str, str],
        raw_body: bytes,
        query_params: Mapping[str, str],
    ) -> bool:
        raise NotImplementedError

    def parse_webhook(self, payload: dict[str, Any]) -> ParsedWebhookEvent:
        raise NotImplementedError


class UnconfiguredPixProvider(BasePixProvider):
    name = "unconfigured"

    def is_configured(self) -> tuple[bool, list[str]]:
        return False, [
            "TRIBUTO_PIX_PROVIDER (mercadopago | efi | asaas)",
            "Credenciais do PSP escolhido (ex.: MERCADOPAGO_ACCESS_TOKEN + MERCADOPAGO_WEBHOOK_SECRET)",
        ]

    def create_charge(self, **kwargs: Any) -> PixChargeResult:
        _, missing = self.is_configured()
        raise PixConfigurationError(
            "Provedor Pix real ainda não configurado neste ambiente. Configure as variáveis de ambiente para emitir cobranças.",
            missing_vars=missing,
        )

    def verify_webhook_signature(self, **kwargs: Any) -> bool:
        return False

    def parse_webhook(self, payload: dict[str, Any]) -> ParsedWebhookEvent:
        raise PixConfigurationError("Provedor Pix não configurado.", [])


class MercadoPagoPixProvider(BasePixProvider):
    name = "mercadopago"

    def __init__(self, settings: Settings) -> None:
        self.access_token = settings.mp_access_token
        self.webhook_secret = settings.mp_webhook_secret

    def is_configured(self) -> tuple[bool, list[str]]:
        missing: list[str] = []
        if not self.access_token:
            missing.append("MERCADOPAGO_ACCESS_TOKEN")
        if not self.webhook_secret:
            missing.append("MERCADOPAGO_WEBHOOK_SECRET")
        return len(missing) == 0, missing

    def create_charge(
        self,
        *,
        tx_id: str,
        amount_cents: int,
        description: str,
        expires_minutes: int = 30,
        webhook_url: str = "",
    ) -> PixChargeResult:
        ok, missing = self.is_configured()
        if not ok:
            raise PixConfigurationError("Credenciais do Mercado Pago ausentes.", missing)

        expires_dt = datetime.now(timezone.utc) + timedelta(minutes=expires_minutes)
        body: dict[str, Any] = {
            "transaction_amount": round(amount_cents / 100.0, 2),
            "description": description[:200],
            "payment_method_id": "pix",
            "external_reference": tx_id,
            "date_of_expiration": expires_dt.strftime("%Y-%m-%dT%H:%M:%S.000-00:00"),
            "payer": {
                "email": "contribuinte@tributoemvida.org",
            },
        }
        if webhook_url:
            body["notification_url"] = webhook_url

        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "X-Idempotency-Key": tx_id,
            "Content-Type": "application/json",
        }
        with httpx.Client(timeout=15.0) as client:
            resp = client.post("https://api.mercadopago.com/v1/payments", json=body, headers=headers)
        if resp.status_code >= 400:
            raise PixProviderRequestError(f"Erro Mercado Pago ({resp.status_code}): {resp.text[:300]}")

        data = resp.json()
        tx_data = data.get("point_of_interaction", {}).get("transaction_data", {})
        qr_code = tx_data.get("qr_code", "")
        if not qr_code:
            raise PixProviderRequestError("Mercado Pago não retornou código Pix copia e cola.")
        return PixChargeResult(
            provider=self.name,
            provider_charge_id=str(data.get("id", "")),
            pix_copy_paste=qr_code,
            qr_code_svg=generate_qr_svg(qr_code),
            expires_at=expires_dt.isoformat(),
        )

    def verify_webhook_signature(
        self,
        *,
        headers: Mapping[str, str],
        raw_body: bytes,
        query_params: Mapping[str, str],
    ) -> bool:
        if not self.webhook_secret:
            return False
        sig_header = headers.get("x-signature") or headers.get("X-Signature") or ""
        req_id = headers.get("x-request-id") or headers.get("X-Request-Id") or ""
        parts = {}
        for item in sig_header.split(","):
            if "=" in item:
                k, v = item.split("=", 1)
                parts[k.strip()] = v.strip()
        ts = parts.get("ts", "")
        v1 = parts.get("v1", "")
        if not ts or not v1:
            return False
        data_id = query_params.get("data.id") or ""
        if not data_id:
            try:
                parsed = json.loads(raw_body.decode("utf-8"))
                data_id = str(parsed.get("data", {}).get("id", ""))
            except Exception:
                return False
        manifest = f"id:{data_id};request-id:{req_id};ts:{ts};"
        expected = hmac.new(
            self.webhook_secret.encode("utf-8"),
            manifest.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return constant_time_equals(expected, v1)

    def parse_webhook(self, payload: dict[str, Any]) -> ParsedWebhookEvent:
        event_id = str(payload.get("id") or payload.get("data", {}).get("id") or uuid.uuid4())
        action = str(payload.get("action") or payload.get("type") or "").lower()
        status = str(payload.get("status") or payload.get("data", {}).get("status") or "").lower()
        data_id = str(payload.get("data", {}).get("id") or "")
        ext_ref = payload.get("external_reference") or payload.get("data", {}).get("external_reference")
        fee_cents = int(round(float(payload.get("fee_amount", 0.0)) * 100))

        if status in {"approved", "accredited"} or action == "payment.approved":
            event_type = "payment_confirmed"
        elif status in {"refunded", "cancelled"} or action == "payment.refunded":
            event_type = "payment_refunded"
        elif status in {"charged_back", "in_mediation"} or "chargeback" in action:
            event_type = "payment_disputed"
        else:
            event_type = "ignored"

        return ParsedWebhookEvent(
            provider=self.name,
            event_id=event_id,
            event_type=event_type,
            tx_id=str(ext_ref) if ext_ref else None,
            provider_charge_id=data_id or None,
            processing_fee_cents=fee_cents,
            raw_payload=payload,
        )


class EfiBankPixProvider(BasePixProvider):
    name = "efi"

    def __init__(self, settings: Settings) -> None:
        self.client_id = settings.efi_client_id
        self.client_secret = settings.efi_client_secret
        self.pix_key = settings.efi_pix_key
        self.cert_path = settings.efi_cert_path
        self.sandbox = settings.efi_sandbox
        self.webhook_secret = settings.efi_webhook_hmac_secret
        self.base_url = (
            "https://pix-h.api.efipay.com.br"
            if self.sandbox
            else "https://pix.api.efipay.com.br"
        )

    def is_configured(self) -> tuple[bool, list[str]]:
        missing: list[str] = []
        if not self.client_id:
            missing.append("EFI_CLIENT_ID")
        if not self.client_secret:
            missing.append("EFI_CLIENT_SECRET")
        if not self.pix_key:
            missing.append("EFI_PIX_KEY")
        if not self.cert_path:
            missing.append("EFI_CERT_PATH")
        if not self.webhook_secret:
            missing.append("EFI_WEBHOOK_HMAC_SECRET")
        return len(missing) == 0, missing

    def create_charge(
        self,
        *,
        tx_id: str,
        amount_cents: int,
        description: str,
        expires_minutes: int = 30,
        webhook_url: str = "",
    ) -> PixChargeResult:
        ok, missing = self.is_configured()
        if not ok:
            raise PixConfigurationError("Credenciais da Efí Bank ausentes.", missing)

        efi_txid = tx_id.replace("-", "")[:35]
        expires_dt = datetime.now(timezone.utc) + timedelta(minutes=expires_minutes)
        with httpx.Client(cert=self.cert_path, timeout=15.0) as client:
            token_resp = client.post(
                f"{self.base_url}/oauth/token",
                auth=(self.client_id, self.client_secret),
                json={"grant_type": "client_credentials"},
            )
            if token_resp.status_code >= 400:
                raise PixProviderRequestError(f"Erro OAuth Efí ({token_resp.status_code})")
            access_token = token_resp.json()["access_token"]

            cob_body = {
                "calendario": {"expiracao": expires_minutes * 60},
                "valor": {"original": f"{amount_cents / 100:.2f}"},
                "chave": self.pix_key,
                "solicitacaoPagador": description[:140],
            }
            cob_resp = client.put(
                f"{self.base_url}/v2/cob/{efi_txid}",
                json=cob_body,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if cob_resp.status_code >= 400:
                raise PixProviderRequestError(f"Erro cobrança Efí ({cob_resp.status_code})")
            cob_data = cob_resp.json()
            pix_copy_paste = cob_data.get("pixCopiaECola", "")
            if not pix_copy_paste:
                raise PixProviderRequestError("Efí Bank não retornou pixCopiaECola.")

        return PixChargeResult(
            provider=self.name,
            provider_charge_id=efi_txid,
            pix_copy_paste=pix_copy_paste,
            qr_code_svg=generate_qr_svg(pix_copy_paste),
            expires_at=expires_dt.isoformat(),
        )

    def verify_webhook_signature(
        self,
        *,
        headers: Mapping[str, str],
        raw_body: bytes,
        query_params: Mapping[str, str],
    ) -> bool:
        if not self.webhook_secret:
            return False
        provided = (
            headers.get("x-efi-signature")
            or headers.get("X-Efi-Signature")
            or query_params.get("hmac")
            or ""
        )
        if not provided:
            return False
        expected = hmac.new(
            self.webhook_secret.encode("utf-8"),
            raw_body,
            hashlib.sha256,
        ).hexdigest()
        return constant_time_equals(expected, provided)

    def parse_webhook(self, payload: dict[str, Any]) -> ParsedWebhookEvent:
        pix_list = payload.get("pix") or []
        first = pix_list[0] if pix_list else {}
        efi_txid = str(first.get("txid") or payload.get("txid") or "")
        e2e_id = str(first.get("endToEndId") or payload.get("endToEndId") or uuid.uuid4())
        devolucoes = first.get("devolucoes") or []
        if devolucoes:
            event_type = "payment_refunded"
        elif efi_txid:
            event_type = "payment_confirmed"
        else:
            event_type = "ignored"
        return ParsedWebhookEvent(
            provider=self.name,
            event_id=e2e_id,
            event_type=event_type,
            tx_id=None,
            provider_charge_id=efi_txid or None,
            processing_fee_cents=0,
            raw_payload=payload,
        )


class AsaasPixProvider(BasePixProvider):
    name = "asaas"

    def __init__(self, settings: Settings) -> None:
        self.api_key = settings.asaas_api_key
        self.webhook_token = settings.asaas_webhook_token
        self.base_url = (
            "https://sandbox.asaas.com/api/v3"
            if settings.asaas_sandbox
            else "https://api.asaas.com/v3"
        )

    def is_configured(self) -> tuple[bool, list[str]]:
        missing: list[str] = []
        if not self.api_key:
            missing.append("ASAAS_API_KEY")
        if not self.webhook_token:
            missing.append("ASAAS_WEBHOOK_TOKEN")
        return len(missing) == 0, missing

    def create_charge(
        self,
        *,
        tx_id: str,
        amount_cents: int,
        description: str,
        expires_minutes: int = 30,
        webhook_url: str = "",
    ) -> PixChargeResult:
        ok, missing = self.is_configured()
        if not ok:
            raise PixConfigurationError("Credenciais da Asaas ausentes.", missing)
        expires_dt = datetime.now(timezone.utc) + timedelta(minutes=expires_minutes)
        headers = {"access_token": self.api_key, "Content-Type": "application/json"}
        with httpx.Client(timeout=15.0) as client:
            pay_resp = client.post(
                f"{self.base_url}/payments",
                json={
                    "billingType": "PIX",
                    "value": round(amount_cents / 100.0, 2),
                    "dueDate": expires_dt.strftime("%Y-%m-%d"),
                    "description": description[:200],
                    "externalReference": tx_id,
                },
                headers=headers,
            )
            if pay_resp.status_code >= 400:
                raise PixProviderRequestError(f"Erro Asaas ({pay_resp.status_code})")
            pay_id = pay_resp.json()["id"]
            qr_resp = client.get(f"{self.base_url}/payments/{pay_id}/pixQrCode", headers=headers)
            if qr_resp.status_code >= 400:
                raise PixProviderRequestError(f"Erro QR Code Asaas ({qr_resp.status_code})")
            copy_paste = qr_resp.json().get("payload", "")
            if not copy_paste:
                raise PixProviderRequestError("Asaas não retornou payload Pix.")
        return PixChargeResult(
            provider=self.name,
            provider_charge_id=str(pay_id),
            pix_copy_paste=copy_paste,
            qr_code_svg=generate_qr_svg(copy_paste),
            expires_at=expires_dt.isoformat(),
        )

    def verify_webhook_signature(
        self,
        *,
        headers: Mapping[str, str],
        raw_body: bytes,
        query_params: Mapping[str, str],
    ) -> bool:
        if not self.webhook_token:
            return False
        token = headers.get("asaas-access-token") or headers.get("Asaas-Access-Token") or ""
        return bool(token) and constant_time_equals(token, self.webhook_token)

    def parse_webhook(self, payload: dict[str, Any]) -> ParsedWebhookEvent:
        ev = str(payload.get("event") or "").upper()
        payment = payload.get("payment") or {}
        pay_id = str(payment.get("id") or "")
        ext_ref = payment.get("externalReference")
        event_id = str(payload.get("id") or f"{ev}:{pay_id}")
        if ev in {"PAYMENT_RECEIVED", "PAYMENT_CONFIRMED"}:
            event_type = "payment_confirmed"
        elif ev in {"PAYMENT_REFUNDED", "PAYMENT_DELETED"}:
            event_type = "payment_refunded"
        elif ev in {"PAYMENT_CHARGEBACK_REQUESTED", "PAYMENT_AWAITING_CHARGEBACK_REVERSAL"}:
            event_type = "payment_disputed"
        else:
            event_type = "ignored"
        return ParsedWebhookEvent(
            provider=self.name,
            event_id=event_id,
            event_type=event_type,
            tx_id=str(ext_ref) if ext_ref else None,
            provider_charge_id=pay_id or None,
            processing_fee_cents=0,
            raw_payload=payload,
        )


class TestOnlyPixProvider(BasePixProvider):
    """
    Isolated test-only adapter used exclusively inside automated pytest runs to
    validate charge creation, individual QR codes, HMAC webhook verification and idempotency.
    Never selected automatically by environment variables.
    """

    name = "test_psp"

    def __init__(self, webhook_secret: str) -> None:
        self.webhook_secret = webhook_secret

    def is_configured(self) -> tuple[bool, list[str]]:
        return True, []

    def create_charge(
        self,
        *,
        tx_id: str,
        amount_cents: int,
        description: str,
        expires_minutes: int = 30,
        webhook_url: str = "",
    ) -> PixChargeResult:
        expires_dt = datetime.now(timezone.utc) + timedelta(minutes=expires_minutes)
        charge_id = f"tst_{secrets.token_hex(8)}"
        emv = (
            f"00020126580014BR.GOV.BCB.PIX0136{tx_id[:36]}"
            f"5204000053039865405{amount_cents/100:.2f}5802BR"
            f"5915TRIBUTO EM VIDA6009SAO PAULO62070503***6304TEST"
        )
        return PixChargeResult(
            provider=self.name,
            provider_charge_id=charge_id,
            pix_copy_paste=emv,
            qr_code_svg=generate_qr_svg(emv),
            expires_at=expires_dt.isoformat(),
        )

    def verify_webhook_signature(
        self,
        *,
        headers: Mapping[str, str],
        raw_body: bytes,
        query_params: Mapping[str, str],
    ) -> bool:
        sig = headers.get("x-pix-signature") or headers.get("X-Pix-Signature") or ""
        expected = hmac.new(
            self.webhook_secret.encode("utf-8"),
            raw_body,
            hashlib.sha256,
        ).hexdigest()
        return bool(sig) and constant_time_equals(expected, sig)

    def parse_webhook(self, payload: dict[str, Any]) -> ParsedWebhookEvent:
        return ParsedWebhookEvent(
            provider=self.name,
            event_id=str(payload["event_id"]),
            event_type=str(payload["event_type"]),
            tx_id=payload.get("tx_id"),
            provider_charge_id=payload.get("provider_charge_id"),
            processing_fee_cents=int(payload.get("processing_fee_cents", 0)),
            raw_payload=payload,
        )


def build_pix_provider(settings: Settings) -> BasePixProvider:
    p = settings.pix_provider
    if p == "mercadopago":
        return MercadoPagoPixProvider(settings)
    if p in {"efi", "gerencianet"}:
        return EfiBankPixProvider(settings)
    if p == "asaas":
        return AsaasPixProvider(settings)
    return UnconfiguredPixProvider()
