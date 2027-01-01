"""Motor de facturación mensual de IA por condominio, router determinista y sincronización con Central.

Módulo puro al nivel superior (sin importar `frappe` en import time) para permitir
pruebas unitarias deterministas en host sin bench.

Principios de diseño:
1. Cada condominio (Site) incluye un cupo base mensual (default 5.000.000 tokens en tier base).
2. El consumo adicional (excedente >5M en tier base o escalado automático en chat complejo)
   se calcula con precisión `Decimal` aplicando un multiplicador configurable (`2.0x` por defecto)
   sobre el costo real de API de Gemini y se descuenta del presupuesto adicional en USD del condominio.
3. Hacia el cliente (`condo-panel`), NUNCA se exponen nombres de modelo, proveedor, tier/agente
   ni costo interno de API: únicamente cupo base incluido (5M) y crédito adicional en USD.
4. La sincronización hacia `avilasuite-central` es idempotente, no bloqueante y protegida por
   `X-Internal-Billing-Secret` sobre la red privada Docker `avilasuite`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import json
import os
import re
import unicodedata
from typing import Any, Callable
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

VENEZUELA_TZ = ZoneInfo("America/Caracas")

ONE_MILLION = Decimal("1000000")
MICRO_USD = Decimal("0.000001")
CENTS_USD = Decimal("0.01")
ZERO_DEC = Decimal("0")

DEFAULT_BASE_MONTHLY_TOKENS = 5_000_000
DEFAULT_MARKUP_MULTIPLIER = Decimal("2.0")
DEFAULT_IVA_RATE = Decimal("0.16")
DEFAULT_BASE_MODEL = "gemini-3.5-flash-lite"
DEFAULT_ADVANCED_MODEL = "gemini-3.5-flash"
DEFAULT_PRO_MODEL = "gemini-3.5-pro"

# Costos API estimados por 1M de tokens (USD) para cálculo de margen interno y cobro con markup.
DEFAULT_BASE_API_IN = Decimal("0.15")
DEFAULT_BASE_API_OUT = Decimal("0.60")
DEFAULT_ADVANCED_API_IN = Decimal("1.50")
DEFAULT_ADVANCED_API_OUT = Decimal("7.50")
DEFAULT_PRO_API_IN = Decimal("2.00")
DEFAULT_PRO_API_OUT = Decimal("12.00")

PERIOD_KEY_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")

# Palabras clave normalizadas (sin tildes, minúsculas) que disparan análisis contable/auditoría avanzado en el chat.
ADVANCED_INTENT_KEYWORDS: tuple[str, ...] = (
    "asiento contable",
    "asiento manual",
    "libro diario",
    "debe y haber",
    "contabilizar",
    "ajuste contable",
    "balance general",
    "estado de resultados",
    "informe de asamblea",
    "paquete de asamblea",
    "auditoria",
    "auditar",
    "conciliacion",
    "conciliar",
    "descuadre",
    "diferencia contable",
    "pasivo laboral",
    "prestaciones sociales",
    "retroactividad",
    "liquidacion laboral",
    "lottt",
    "variacion de gastos",
    "analisis financiero",
    "analiza el cierre",
    "anomalia",
    "anomalias",
)

ANALYTICAL_VERBS: tuple[str, ...] = (
    "analiza",
    "analizar",
    "compara",
    "comparar",
    "explica",
    "explicar",
    "audita",
    "auditar",
    "diagnostica",
    "diagnosticar",
    "proyecta",
    "proyectar",
    "concilia",
    "conciliar",
    "cuadra",
    "cuadrar",
)

ANALYTICAL_ROUTES = frozenset({"/accounting", "/reports"})

ACTION_LABELS_ES: dict[str, str] = {
    "ai_copilot_chat": "Consulta al Copiloto IA",
    "ai_extract_expense_invoice": "Lectura de factura de gasto",
    "ai_extract_payment_receipt": "Lectura de comprobante de pago",
    "ai_verify_payment_report": "Verificación de pago de propietario",
    "ai_suggest_manual_journal_entry": "Propuesta de asiento contable",
    "ai_analyze_settlement": "Análisis de cierre mensual",
    "ai_summarize_assembly_report": "Resumen financiero de asamblea",
    "ai_draft_delinquency_message": "Redacción de recordatorio de cobranza",
    "ai_draft_announcement": "Redacción de comunicado",
}


def _dec_env(name: str, default: Decimal) -> Decimal:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        val = Decimal(str(raw).strip())
        return val if val >= ZERO_DEC else default
    except Exception:
        return default


def _int_env(name: str, default: int, *, minimum: int = 0) -> int:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return max(minimum, int(str(raw).strip()))
    except (TypeError, ValueError):
        return default


def quantize_micro_usd(value: Decimal) -> Decimal:
    return value.quantize(MICRO_USD, rounding=ROUND_HALF_UP)


def quantize_cents_usd(value: Decimal) -> Decimal:
    return value.quantize(CENTS_USD, rounding=ROUND_HALF_UP)


def current_vet_period_key(now_utc: datetime | None = None) -> str:
    ref = now_utc or datetime.now(timezone.utc)
    return ref.astimezone(VENEZUELA_TZ).strftime("%Y-%m")


def _normalize_text(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", (text or "").lower())
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", stripped).strip()


@dataclass(frozen=True)
class TierRate:
    api_in_per_m: Decimal
    api_out_per_m: Decimal
    bill_in_per_m: Decimal
    bill_out_per_m: Decimal


@dataclass(frozen=True)
class AiBillingConfig:
    base_monthly_tokens: int = DEFAULT_BASE_MONTHLY_TOKENS
    markup_multiplier: Decimal = DEFAULT_MARKUP_MULTIPLIER
    iva_rate: Decimal = DEFAULT_IVA_RATE
    base_model: str = DEFAULT_BASE_MODEL
    advanced_model: str = DEFAULT_ADVANCED_MODEL
    pro_model: str = DEFAULT_PRO_MODEL
    base_rate: TierRate = TierRate(
        api_in_per_m=DEFAULT_BASE_API_IN,
        api_out_per_m=DEFAULT_BASE_API_OUT,
        bill_in_per_m=DEFAULT_BASE_API_IN * DEFAULT_MARKUP_MULTIPLIER,
        bill_out_per_m=DEFAULT_BASE_API_OUT * DEFAULT_MARKUP_MULTIPLIER,
    )
    advanced_rate: TierRate = TierRate(
        api_in_per_m=DEFAULT_ADVANCED_API_IN,
        api_out_per_m=DEFAULT_ADVANCED_API_OUT,
        bill_in_per_m=DEFAULT_ADVANCED_API_IN * DEFAULT_MARKUP_MULTIPLIER,
        bill_out_per_m=DEFAULT_ADVANCED_API_OUT * DEFAULT_MARKUP_MULTIPLIER,
    )
    pro_rate: TierRate = TierRate(
        api_in_per_m=DEFAULT_PRO_API_IN,
        api_out_per_m=DEFAULT_PRO_API_OUT,
        bill_in_per_m=DEFAULT_PRO_API_IN * DEFAULT_MARKUP_MULTIPLIER,
        bill_out_per_m=DEFAULT_PRO_API_OUT * DEFAULT_MARKUP_MULTIPLIER,
    )
    central_sync_url: str = ""
    internal_billing_secret: str = ""

    @property
    def advanced_enabled(self) -> bool:
        m = (self.advanced_model or "").strip().lower()
        return bool(m and m not in {"none", "off", "disabled"} and m != (self.base_model or "").strip().lower())

    def rate_for_tier(self, tier: str) -> TierRate:
        t = (tier or "base").strip().lower()
        if t == "advanced":
            return self.advanced_rate
        if t == "pro":
            return self.pro_rate
        return self.base_rate

    def model_for_tier(self, tier: str) -> str:
        t = (tier or "base").strip().lower()
        if t == "advanced" and self.advanced_enabled:
            return self.advanced_model
        if t == "pro" and (self.pro_model or "").strip():
            return self.pro_model
        return self.base_model

    @classmethod
    def from_env(cls, overrides: dict[str, Any] | None = None) -> "AiBillingConfig":
        ov = overrides or {}
        markup = Decimal(str(ov["markup_multiplier"])) if "markup_multiplier" in ov else _dec_env(
            "AI_BILLING_MARKUP_MULTIPLIER", DEFAULT_MARKUP_MULTIPLIER
        )
        if markup < Decimal("1.0"):
            markup = DEFAULT_MARKUP_MULTIPLIER

        iva_rate = Decimal(str(ov["iva_rate"])) if "iva_rate" in ov else _dec_env(
            "AI_BILLING_IVA_RATE", DEFAULT_IVA_RATE
        )
        base_monthly_tokens = (
            max(0, int(ov["base_monthly_tokens"]))
            if "base_monthly_tokens" in ov
            else _int_env("AI_BASE_MONTHLY_TOKENS", DEFAULT_BASE_MONTHLY_TOKENS, minimum=0)
        )
        base_model = str(ov.get("base_model") or os.environ.get("AI_MODEL") or DEFAULT_BASE_MODEL).strip()
        raw_adv = ov.get("advanced_model") if "advanced_model" in ov else os.environ.get("AI_ADVANCED_MODEL")
        advanced_model = (
            str(raw_adv).strip() if raw_adv is not None else DEFAULT_ADVANCED_MODEL
        )
        pro_model = str(ov.get("pro_model") or os.environ.get("AI_PRO_MODEL") or DEFAULT_PRO_MODEL).strip()

        base_api_in = _dec_env("AI_BASE_API_IN_USD_PER_M", DEFAULT_BASE_API_IN)
        base_api_out = _dec_env("AI_BASE_API_OUT_USD_PER_M", DEFAULT_BASE_API_OUT)
        adv_api_in = _dec_env("AI_ADVANCED_API_IN_USD_PER_M", DEFAULT_ADVANCED_API_IN)
        adv_api_out = _dec_env("AI_ADVANCED_API_OUT_USD_PER_M", DEFAULT_ADVANCED_API_OUT)
        pro_api_in = _dec_env("AI_PRO_API_IN_USD_PER_M", DEFAULT_PRO_API_IN)
        pro_api_out = _dec_env("AI_PRO_API_OUT_USD_PER_M", DEFAULT_PRO_API_OUT)

        base_rate = TierRate(
            api_in_per_m=base_api_in,
            api_out_per_m=base_api_out,
            bill_in_per_m=_dec_env("AI_BASE_OVERAGE_IN_USD_PER_M", base_api_in * markup),
            bill_out_per_m=_dec_env("AI_BASE_OVERAGE_OUT_USD_PER_M", base_api_out * markup),
        )
        advanced_rate = TierRate(
            api_in_per_m=adv_api_in,
            api_out_per_m=adv_api_out,
            bill_in_per_m=_dec_env("AI_ADVANCED_IN_USD_PER_M", adv_api_in * markup),
            bill_out_per_m=_dec_env("AI_ADVANCED_OUT_USD_PER_M", adv_api_out * markup),
        )
        pro_rate = TierRate(
            api_in_per_m=pro_api_in,
            api_out_per_m=pro_api_out,
            bill_in_per_m=_dec_env("AI_PRO_IN_USD_PER_M", pro_api_in * markup),
            bill_out_per_m=_dec_env("AI_PRO_OUT_USD_PER_M", pro_api_out * markup),
        )

        central_sync_url = str(
            ov.get("central_sync_url")
            if "central_sync_url" in ov
            else os.environ.get("CENTRAL_BILLING_SYNC_URL") or ""
        ).strip()
        internal_billing_secret = str(
            ov.get("internal_billing_secret")
            if "internal_billing_secret" in ov
            else os.environ.get("INTERNAL_BILLING_SECRET") or ""
        ).strip()

        return cls(
            base_monthly_tokens=base_monthly_tokens,
            markup_multiplier=markup,
            iva_rate=iva_rate,
            base_model=base_model,
            advanced_model=advanced_model,
            pro_model=pro_model,
            base_rate=base_rate,
            advanced_rate=advanced_rate,
            pro_rate=pro_rate,
            central_sync_url=central_sync_url,
            internal_billing_secret=internal_billing_secret,
        )


@dataclass(frozen=True)
class RouteDecision:
    requested_tier: str
    effective_tier: str
    model: str
    fallback_applied: bool
    reason: str


def route_copilot_tier(
    *,
    messages: list[dict[str, Any]],
    current_route: str = "/dashboard",
    has_attachment: bool = False,
    can_use_extra_budget: bool = False,
    config: AiBillingConfig | None = None,
) -> RouteDecision:
    """Router determinista (0ms) para el chat del Copiloto.

    - Mantiene operaciones diarias en tier `base` (cupo incluido de 5M).
    - Escala consultas contables/auditoría/LOTTT complejas a tier `advanced`
      solo cuando el condominio tiene presupuesto adicional USD disponible.
    - Si el presupuesto adicional está en $0 o agotado, realiza fallback silencioso a `base`.
    """
    cfg = config or AiBillingConfig.from_env()
    last_user_text = ""
    for msg in reversed(messages or []):
        if isinstance(msg, dict) and str(msg.get("role") or "").lower() == "user":
            last_user_text = str(msg.get("content") or "")
            if last_user_text.strip():
                break

    normalized = _normalize_text(last_user_text)
    route = (current_route or "/dashboard").strip().lower()

    needs_advanced = False
    reason = "operational_default"

    if any(kw in normalized for kw in ADVANCED_INTENT_KEYWORDS):
        needs_advanced = True
        reason = "complex_accounting_or_audit_intent"
    elif route in ANALYTICAL_ROUTES and any(v in normalized for v in ANALYTICAL_VERBS):
        needs_advanced = True
        reason = "analytical_route_query"
    elif has_attachment and any(
        kw in normalized for kw in ("asiento", "contabil", "balance", "audita", "concilia")
    ):
        needs_advanced = True
        reason = "complex_document_accounting"

    if not needs_advanced:
        return RouteDecision(
            requested_tier="base",
            effective_tier="base",
            model=cfg.base_model,
            fallback_applied=False,
            reason=reason,
        )

    if not cfg.advanced_enabled:
        return RouteDecision(
            requested_tier="advanced",
            effective_tier="base",
            model=cfg.base_model,
            fallback_applied=True,
            reason="advanced_model_disabled",
        )

    if not can_use_extra_budget:
        return RouteDecision(
            requested_tier="advanced",
            effective_tier="base",
            model=cfg.base_model,
            fallback_applied=True,
            reason="extra_budget_unavailable_fallback",
        )

    return RouteDecision(
        requested_tier="advanced",
        effective_tier="advanced",
        model=cfg.advanced_model,
        fallback_applied=False,
        reason=reason,
    )


@dataclass(frozen=True)
class UsageChargeResult:
    tier: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    base_tokens_charged: int
    overage_tokens_charged: int
    advanced_tokens_charged: int
    billable_usd: Decimal
    estimated_api_cost_usd: Decimal


def compute_usage_charge(
    *,
    tier: str,
    prompt_tokens: int,
    completion_tokens: int,
    total_tokens: int | None = None,
    base_tokens_limit: int = DEFAULT_BASE_MONTHLY_TOKENS,
    base_tokens_used_before: int = 0,
    config: AiBillingConfig | None = None,
) -> UsageChargeResult:
    """Calcula exactamente tokens descontados del cupo base, excedente facturable en USD y costo API interno."""
    cfg = config or AiBillingConfig.from_env()
    norm_tier = (tier or "base").strip().lower()
    if norm_tier not in {"base", "advanced", "pro"}:
        norm_tier = "base"

    p_tok = max(0, int(prompt_tokens or 0))
    c_tok = max(0, int(completion_tokens or 0))
    t_tok = max(p_tok + c_tok, int(total_tokens or 0))
    # Si el proveedor solo reportó total_tokens sin desglose, imputar a entrada para ser conservadores.
    if p_tok == 0 and c_tok == 0 and t_tok > 0:
        p_tok = t_tok

    rate = cfg.rate_for_tier(norm_tier)
    api_cost = quantize_micro_usd(
        (Decimal(p_tok) / ONE_MILLION) * rate.api_in_per_m
        + (Decimal(c_tok) / ONE_MILLION) * rate.api_out_per_m
    )

    if norm_tier == "base":
        remaining_base = max(0, int(base_tokens_limit) - max(0, int(base_tokens_used_before)))
        base_charged = min(t_tok, remaining_base)
        overage = max(0, t_tok - base_charged)
        if overage == 0 or t_tok == 0:
            billable = ZERO_DEC
        else:
            overage_ratio = Decimal(overage) / Decimal(t_tok)
            overage_in = Decimal(p_tok) * overage_ratio
            overage_out = Decimal(c_tok) * overage_ratio
            billable = quantize_micro_usd(
                (overage_in / ONE_MILLION) * rate.bill_in_per_m
                + (overage_out / ONE_MILLION) * rate.bill_out_per_m
            )
        return UsageChargeResult(
            tier="base",
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            total_tokens=t_tok,
            base_tokens_charged=base_charged,
            overage_tokens_charged=overage,
            advanced_tokens_charged=0,
            billable_usd=billable,
            estimated_api_cost_usd=api_cost,
        )

    # Tiers avanzados (advanced / pro): NO descuentan de los 5M base; facturan 100% en USD.
    billable = quantize_micro_usd(
        (Decimal(p_tok) / ONE_MILLION) * rate.bill_in_per_m
        + (Decimal(c_tok) / ONE_MILLION) * rate.bill_out_per_m
    )
    return UsageChargeResult(
        tier=norm_tier,
        prompt_tokens=p_tok,
        completion_tokens=c_tok,
        total_tokens=t_tok,
        base_tokens_charged=0,
        overage_tokens_charged=t_tok,
        advanced_tokens_charged=t_tok,
        billable_usd=billable,
        estimated_api_cost_usd=api_cost,
    )


def evaluate_billing_alerts(
    *,
    base_tokens_used: int,
    base_tokens_limit: int,
    extra_spend_usd: Decimal,
    extra_budget_cap_usd: Decimal,
) -> tuple[str, str]:
    """Devuelve (base_alert_level, extra_alert_level)."""
    if base_tokens_limit <= 0 or base_tokens_used >= base_tokens_limit:
        base_alert = "exhausted_100"
    elif base_tokens_used * 100 >= base_tokens_limit * 80:
        base_alert = "warning_80"
    else:
        base_alert = "none"

    if extra_budget_cap_usd <= ZERO_DEC:
        extra_alert = "disabled"
    elif extra_spend_usd >= extra_budget_cap_usd:
        extra_alert = "exhausted_100"
    elif extra_spend_usd >= extra_budget_cap_usd * Decimal("0.80"):
        extra_alert = "warning_80"
    else:
        extra_alert = "none"

    return base_alert, extra_alert


def build_public_billing_snapshot(
    *,
    period_key: str,
    base_tokens_limit: int,
    base_tokens_used: int,
    extra_budget_cap_usd: Decimal,
    extra_spend_usd: Decimal,
    requests_count: int = 0,
    iva_rate: Decimal = DEFAULT_IVA_RATE,
) -> dict[str, Any]:
    """Construye el DTO público orientado al cliente (100% opaco en modelos, agentes y costos API)."""
    limit_int = max(0, int(base_tokens_limit))
    used_int = max(0, int(base_tokens_used))
    remaining_int = max(0, limit_int - used_int)
    base_pct = round((used_int / limit_int) * 100.0, 2) if limit_int > 0 else 100.0

    cap_dec = max(ZERO_DEC, extra_budget_cap_usd)
    spend_dec = max(ZERO_DEC, extra_spend_usd)
    extra_rem_dec = max(ZERO_DEC, cap_dec - spend_dec)
    extra_pct = round(float((spend_dec / cap_dec) * Decimal("100")), 2) if cap_dec > ZERO_DEC else 0.0

    base_alert, extra_alert = evaluate_billing_alerts(
        base_tokens_used=used_int,
        base_tokens_limit=limit_int,
        extra_spend_usd=spend_dec,
        extra_budget_cap_usd=cap_dec,
    )

    spend_cents = quantize_cents_usd(spend_dec)
    iva_cents = quantize_cents_usd(spend_cents * iva_rate)
    total_cents = quantize_cents_usd(spend_cents + iva_cents)

    return {
        "period_key": period_key,
        "base_tokens_limit": limit_int,
        "base_tokens_used": used_int,
        "base_tokens_remaining": remaining_int,
        "base_usage_percent": min(100.0, base_pct),
        "base_alert_level": base_alert,
        "extra_budget_cap_usd": float(quantize_cents_usd(cap_dec)),
        "extra_spend_usd": float(spend_cents),
        "extra_spend_exact_usd": float(quantize_micro_usd(spend_dec)),
        "extra_remaining_usd": float(quantize_cents_usd(extra_rem_dec)),
        "extra_usage_percent": min(100.0, extra_pct),
        "extra_alert_level": extra_alert,
        "can_use_extra_budget": bool(cap_dec > ZERO_DEC and spend_dec < cap_dec),
        "iva_rate": float(iva_rate),
        "estimated_extra_iva_usd": float(iva_cents),
        "estimated_extra_total_usd": float(total_cents),
        "requests_count": max(0, int(requests_count)),
    }


def format_public_activity_item(row: dict[str, Any]) -> dict[str, Any]:
    """Sanitiza un registro de AI Usage Event para mostrarlo al manager sin exponer modelo/agente."""
    action = str(row.get("action") or "ai_copilot_chat")
    return {
        "id": str(row.get("name") or ""),
        "timestamp": str(row.get("event_timestamp") or ""),
        "user": str(row.get("user_email") or ""),
        "action_label": ACTION_LABELS_ES.get(action, "Operación asistida por IA"),
        "base_tokens_charged": max(0, int(row.get("base_tokens_charged") or 0)),
        "extra_usd": float(quantize_micro_usd(Decimal(str(row.get("billable_usd") or 0)))),
        "ok": bool(int(row.get("ok") if row.get("ok") is not None else 1)),
    }


# ---------------------------------------------------------------------------
# Persistencia MariaDB (Frappe) y Sincronización hacia avilasuite-central
# ---------------------------------------------------------------------------


def _resolve_site_billing_limits(settings_doc: Any, config: AiBillingConfig) -> tuple[int, Decimal]:
    raw_override = settings_doc.get("ai_base_monthly_tokens_override") if settings_doc else 0
    try:
        override_int = int(raw_override or 0)
    except (TypeError, ValueError):
        override_int = 0
    base_limit = override_int if override_int > 0 else config.base_monthly_tokens

    raw_cap = settings_doc.get("ai_extra_budget_usd") if settings_doc else 0
    try:
        cap_dec = max(ZERO_DEC, Decimal(str(raw_cap or 0)))
    except Exception:
        cap_dec = ZERO_DEC
    return base_limit, cap_dec


def _ensure_billing_period_doc(
    period_key: str,
    *,
    base_tokens_limit: int,
    extra_budget_cap_usd: Decimal,
    for_update: bool = False,
) -> Any:
    import frappe

    if not frappe.db.exists("AI Billing Period", period_key):
        base_alert, extra_alert = evaluate_billing_alerts(
            base_tokens_used=0,
            base_tokens_limit=base_tokens_limit,
            extra_spend_usd=ZERO_DEC,
            extra_budget_cap_usd=extra_budget_cap_usd,
        )
        doc = frappe.get_doc(
            {
                "doctype": "AI Billing Period",
                "period_key": period_key,
                "base_tokens_limit": base_tokens_limit,
                "base_tokens_used": 0,
                "base_overage_tokens": 0,
                "advanced_tokens_used": 0,
                "extra_budget_cap_usd": float(quantize_micro_usd(extra_budget_cap_usd)),
                "extra_spend_usd": 0.0,
                "estimated_api_cost_usd": 0.0,
                "requests_count": 0,
                "base_alert_level": base_alert,
                "extra_alert_level": extra_alert,
                "sync_status": "pending",
            }
        )
        try:
            doc.insert(ignore_permissions=True)
        except frappe.DuplicateEntryError:
            pass

    if for_update:
        frappe.db.sql(
            "SELECT name FROM `tabAI Billing Period` WHERE name = %s FOR UPDATE",
            (period_key,),
        )
    return frappe.get_doc("AI Billing Period", period_key)


def get_site_billing_snapshot(period_key: str | None = None) -> dict[str, Any]:
    """Devuelve el estado mensual de facturación IA del sitio actual (sin secretos ni modelos)."""
    import frappe

    cfg = AiBillingConfig.from_env()
    target_period = (period_key or "").strip() or current_vet_period_key()
    if not PERIOD_KEY_RE.match(target_period):
        frappe.throw("El período debe tener formato YYYY-MM.")

    settings = frappe.get_single("Condominium Settings")
    base_limit, cap_dec = _resolve_site_billing_limits(settings, cfg)

    if frappe.db.exists("AI Billing Period", target_period):
        doc = frappe.get_doc("AI Billing Period", target_period)
        effective_limit = int(doc.base_tokens_limit or base_limit)
        # En el período activo reflejar siempre el tope vigente de Configuración
        effective_cap = (
            cap_dec
            if target_period == current_vet_period_key()
            else Decimal(str(doc.extra_budget_cap_usd or 0))
        )
        return build_public_billing_snapshot(
            period_key=target_period,
            base_tokens_limit=effective_limit,
            base_tokens_used=int(doc.base_tokens_used or 0),
            extra_budget_cap_usd=effective_cap,
            extra_spend_usd=Decimal(str(doc.extra_spend_usd or 0)),
            requests_count=int(doc.requests_count or 0),
            iva_rate=cfg.iva_rate,
        )

    return build_public_billing_snapshot(
        period_key=target_period,
        base_tokens_limit=base_limit,
        base_tokens_used=0,
        extra_budget_cap_usd=cap_dec,
        extra_spend_usd=ZERO_DEC,
        requests_count=0,
        iva_rate=cfg.iva_rate,
    )


def update_current_period_budget_cap(new_cap_usd: Decimal) -> dict[str, Any]:
    """Sincroniza el nuevo tope USD en el AI Billing Period del mes activo y dispara sync a Central."""
    import frappe

    cfg = AiBillingConfig.from_env()
    period_key = current_vet_period_key()
    settings = frappe.get_single("Condominium Settings")
    base_limit, _ = _resolve_site_billing_limits(settings, cfg)

    doc = _ensure_billing_period_doc(
        period_key,
        base_tokens_limit=base_limit,
        extra_budget_cap_usd=new_cap_usd,
        for_update=True,
    )
    spend_dec = Decimal(str(doc.extra_spend_usd or 0))
    base_alert, extra_alert = evaluate_billing_alerts(
        base_tokens_used=int(doc.base_tokens_used or 0),
        base_tokens_limit=int(doc.base_tokens_limit or base_limit),
        extra_spend_usd=spend_dec,
        extra_budget_cap_usd=new_cap_usd,
    )
    doc.extra_budget_cap_usd = float(quantize_micro_usd(new_cap_usd))
    doc.base_alert_level = base_alert
    doc.extra_alert_level = extra_alert
    doc.sync_status = "pending"
    doc.save(ignore_permissions=True)

    _enqueue_central_billing_sync(period_key)
    return get_site_billing_snapshot(period_key)


def record_site_ai_usage(
    *,
    action: str,
    tier: str,
    provider: str,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    total_tokens: int | None = None,
    fallback_applied: bool = False,
    duration_ms: int = 0,
    ok: bool = True,
    error_summary: str = "",
) -> dict[str, Any]:
    """Registra un evento inmutable de uso IA y actualiza atómicamente el período mensual."""
    import frappe
    from frappe.utils import now_datetime

    cfg = AiBillingConfig.from_env()
    period_key = current_vet_period_key()
    settings = frappe.get_single("Condominium Settings")
    base_limit, cap_dec = _resolve_site_billing_limits(settings, cfg)

    period_doc = _ensure_billing_period_doc(
        period_key,
        base_tokens_limit=base_limit,
        extra_budget_cap_usd=cap_dec,
        for_update=True,
    )

    effective_limit = int(period_doc.base_tokens_limit or base_limit)
    used_before = int(period_doc.base_tokens_used or 0)

    if ok:
        charge = compute_usage_charge(
            tier=tier,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            base_tokens_limit=effective_limit,
            base_tokens_used_before=used_before,
            config=cfg,
        )
    else:
        charge = UsageChargeResult(
            tier=tier if tier in {"base", "advanced", "pro"} else "base",
            prompt_tokens=max(0, int(prompt_tokens or 0)),
            completion_tokens=max(0, int(completion_tokens or 0)),
            total_tokens=max(0, int(total_tokens or 0)),
            base_tokens_charged=0,
            overage_tokens_charged=0,
            advanced_tokens_charged=0,
            billable_usd=ZERO_DEC,
            estimated_api_cost_usd=ZERO_DEC,
        )

    user_email = str(getattr(getattr(frappe, "session", None), "user", "") or "unknown")
    event_doc = frappe.get_doc(
        {
            "doctype": "AI Usage Event",
            "period_key": period_key,
            "event_timestamp": now_datetime(),
            "user_email": user_email,
            "action": action,
            "tier": charge.tier,
            "provider": provider or "",
            "model": model or "",
            "fallback_applied": 1 if fallback_applied else 0,
            "ok": 1 if ok else 0,
            "prompt_tokens": charge.prompt_tokens,
            "completion_tokens": charge.completion_tokens,
            "total_tokens": charge.total_tokens,
            "base_tokens_charged": charge.base_tokens_charged,
            "overage_tokens_charged": charge.overage_tokens_charged,
            "billable_usd": float(charge.billable_usd),
            "estimated_api_cost_usd": float(charge.estimated_api_cost_usd),
            "duration_ms": max(0, int(duration_ms or 0)),
            "error_summary": (error_summary or "")[:300],
        }
    )
    event_doc.insert(ignore_permissions=True)

    new_base_used = used_before + charge.base_tokens_charged
    new_overage = int(period_doc.base_overage_tokens or 0) + (
        charge.overage_tokens_charged if charge.tier == "base" else 0
    )
    new_advanced = int(period_doc.advanced_tokens_used or 0) + charge.advanced_tokens_charged
    new_extra_spend = quantize_micro_usd(
        Decimal(str(period_doc.extra_spend_usd or 0)) + charge.billable_usd
    )
    new_api_cost = quantize_micro_usd(
        Decimal(str(period_doc.estimated_api_cost_usd or 0)) + charge.estimated_api_cost_usd
    )
    new_requests = int(period_doc.requests_count or 0) + (1 if ok else 0)

    base_alert, extra_alert = evaluate_billing_alerts(
        base_tokens_used=new_base_used,
        base_tokens_limit=effective_limit,
        extra_spend_usd=new_extra_spend,
        extra_budget_cap_usd=cap_dec,
    )

    period_doc.base_tokens_limit = effective_limit
    period_doc.base_tokens_used = new_base_used
    period_doc.base_overage_tokens = new_overage
    period_doc.advanced_tokens_used = new_advanced
    period_doc.extra_budget_cap_usd = float(quantize_micro_usd(cap_dec))
    period_doc.extra_spend_usd = float(new_extra_spend)
    period_doc.estimated_api_cost_usd = float(new_api_cost)
    period_doc.requests_count = new_requests
    period_doc.base_alert_level = base_alert
    period_doc.extra_alert_level = extra_alert
    period_doc.sync_status = "pending"
    period_doc.save(ignore_permissions=True)

    _enqueue_central_billing_sync(period_key)

    return build_public_billing_snapshot(
        period_key=period_key,
        base_tokens_limit=effective_limit,
        base_tokens_used=new_base_used,
        extra_budget_cap_usd=cap_dec,
        extra_spend_usd=new_extra_spend,
        requests_count=new_requests,
        iva_rate=cfg.iva_rate,
    )


def get_site_billing_summary_with_activity(
    period_key: str | None = None,
    limit: int = 30,
) -> dict[str, Any]:
    """Devuelve estado mensual, lista de períodos e historial reciente sanitizado para condo-panel."""
    import frappe

    target_period = (period_key or "").strip() or current_vet_period_key()
    snapshot = get_site_billing_snapshot(target_period)

    periods_rows = frappe.get_all(
        "AI Billing Period",
        fields=[
            "period_key",
            "base_tokens_limit",
            "base_tokens_used",
            "extra_budget_cap_usd",
            "extra_spend_usd",
            "requests_count",
        ],
        order_by="period_key desc",
        limit=12,
    )
    cfg = AiBillingConfig.from_env()
    periods = [
        build_public_billing_snapshot(
            period_key=str(r["period_key"]),
            base_tokens_limit=int(r.get("base_tokens_limit") or cfg.base_monthly_tokens),
            base_tokens_used=int(r.get("base_tokens_used") or 0),
            extra_budget_cap_usd=Decimal(str(r.get("extra_budget_cap_usd") or 0)),
            extra_spend_usd=Decimal(str(r.get("extra_spend_usd") or 0)),
            requests_count=int(r.get("requests_count") or 0),
            iva_rate=cfg.iva_rate,
        )
        for r in periods_rows
    ]
    if not any(p["period_key"] == target_period for p in periods):
        periods.insert(0, snapshot)

    event_rows = frappe.get_all(
        "AI Usage Event",
        filters={"period_key": target_period},
        fields=[
            "name",
            "event_timestamp",
            "user_email",
            "action",
            "base_tokens_charged",
            "billable_usd",
            "ok",
        ],
        order_by="event_timestamp desc",
        limit=max(1, min(100, int(limit or 30))),
    )
    activity = [format_public_activity_item(r) for r in event_rows]

    return {
        "current": snapshot,
        "periods": periods,
        "activity": activity,
    }


def _enqueue_central_billing_sync(period_key: str) -> None:
    cfg = AiBillingConfig.from_env()
    if not cfg.central_sync_url or not cfg.internal_billing_secret:
        return
    try:
        import frappe

        frappe.enqueue(
            "condominium_management.services.ai_billing.sync_billing_period_to_central",
            period_key=period_key,
            queue="short",
            timeout=30,
            enqueue_after_commit=True,
        )
    except Exception:
        pass


HttpSyncPostFn = Callable[[str, dict[str, str], dict[str, Any], int], tuple[int, str]]


def _default_sync_http_post(
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    timeout_seconds: int,
) -> tuple[int, str]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            return int(getattr(resp, "status", 200)), resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.read().decode("utf-8", errors="replace") if exc.fp else ""


def build_central_sync_payload(site: str, period_doc: Any) -> dict[str, Any]:
    return {
        "site": str(site).strip().lower(),
        "period_key": str(period_doc.period_key),
        "base_tokens_limit": int(period_doc.base_tokens_limit or DEFAULT_BASE_MONTHLY_TOKENS),
        "base_tokens_used": int(period_doc.base_tokens_used or 0),
        "base_overage_tokens": int(period_doc.base_overage_tokens or 0),
        "advanced_tokens_used": int(period_doc.advanced_tokens_used or 0),
        "extra_budget_cap_usd": float(quantize_micro_usd(Decimal(str(period_doc.extra_budget_cap_usd or 0)))),
        "extra_spend_usd": float(quantize_micro_usd(Decimal(str(period_doc.extra_spend_usd or 0)))),
        "estimated_api_cost_usd": float(
            quantize_micro_usd(Decimal(str(period_doc.estimated_api_cost_usd or 0)))
        ),
        "requests_count": int(period_doc.requests_count or 0),
    }


def sync_billing_period_to_central(
    period_key: str,
    *,
    http_post: HttpSyncPostFn | None = None,
) -> dict[str, Any]:
    """Envía el snapshot mensual del condominio a avilasuite-central de forma idempotente."""
    import frappe
    from frappe.utils import now_datetime

    cfg = AiBillingConfig.from_env()
    if not cfg.central_sync_url or not cfg.internal_billing_secret:
        return {"ok": False, "skipped": True, "reason": "central_sync_not_configured"}

    if not frappe.db.exists("AI Billing Period", period_key):
        return {"ok": False, "skipped": True, "reason": "period_not_found"}

    site = str(getattr(frappe.local, "site", "") or "").strip().lower()
    period_doc = frappe.get_doc("AI Billing Period", period_key)
    payload = build_central_sync_payload(site, period_doc)
    headers = {"X-Internal-Billing-Secret": cfg.internal_billing_secret}

    post_fn = http_post or _default_sync_http_post
    try:
        status, body = post_fn(cfg.central_sync_url, headers, payload, 10)
    except Exception as exc:
        period_doc.sync_status = "failed"
        period_doc.last_sync_error = str(exc)[:300]
        period_doc.save(ignore_permissions=True)
        return {"ok": False, "error": str(exc)}

    if status < 200 or status >= 300:
        err_msg = f"HTTP {status}: {(body or '')[:220]}"
        period_doc.sync_status = "failed"
        period_doc.last_sync_error = err_msg
        period_doc.save(ignore_permissions=True)
        return {"ok": False, "error": err_msg}

    parsed_resp: dict[str, Any] = {}
    try:
        parsed_resp = json.loads(body) if body else {}
    except Exception:
        parsed_resp = {}

    # Si Central tiene un cupo base personalizado para este condominio, propagarlo al sitio.
    remote_limit = parsed_resp.get("base_tokens_limit")
    if isinstance(remote_limit, int) and remote_limit > 0:
        period_doc.base_tokens_limit = remote_limit
        try:
            settings = frappe.get_single("Condominium Settings")
            if int(settings.get("ai_base_monthly_tokens_override") or 0) != remote_limit:
                settings.ai_base_monthly_tokens_override = remote_limit
                settings.save(ignore_permissions=True)
        except Exception:
            pass

    period_doc.sync_status = "synced"
    period_doc.last_synced_at = now_datetime()
    period_doc.last_sync_error = ""
    period_doc.save(ignore_permissions=True)
    return {"ok": True, "period_key": period_key, "remote_base_tokens_limit": remote_limit}


def sync_pending_ai_billing_periods() -> dict[str, Any]:
    """Job horario en Frappe Scheduler que reintenta períodos pendientes o fallidos hacia Central."""
    import frappe

    cfg = AiBillingConfig.from_env()
    if not cfg.central_sync_url or not cfg.internal_billing_secret:
        return {"synced": 0, "failed": 0, "skipped": True}

    pending = frappe.get_all(
        "AI Billing Period",
        filters={"sync_status": ["in", ["pending", "failed"]]},
        pluck="name",
        order_by="period_key desc",
        limit=12,
    )
    synced = 0
    failed = 0
    for pk in pending:
        res = sync_billing_period_to_central(str(pk))
        if res.get("ok"):
            synced += 1
        elif not res.get("skipped"):
            failed += 1
    return {"synced": synced, "failed": failed}
