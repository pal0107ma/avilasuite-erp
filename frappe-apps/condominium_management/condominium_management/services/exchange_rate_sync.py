"""Sincronización automática e idempotente de la tasa oficial BCV (USD/VES).

Diseño:
- Capa pura testeable sin Frappe: validación de URL, fecha calendario en Venezuela (VET),
  parseo de DolarApi (ve.dolarapi.com/v1/dolares/oficial) y cliente HTTP con stdlib.
- Capa Frappe + Redis multi-site: caché compartida entre sitios del bench (`shared=True`)
  para realizar una sola consulta HTTP por fecha/URL, respetando siempre tasas manuales
  del día y evitando duplicar snapshots idénticos.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from condominium_management.services.money import quantize_rate, to_decimal

DEFAULT_BCV_API_URL = "https://ve.dolarapi.com/v1/dolares/oficial"
VENEZUELA_TZ = ZoneInfo("America/Caracas")
DEFAULT_CACHE_TTL_SECONDS = 4 * 60 * 60  # 4 horas
DEFAULT_HTTP_TIMEOUT_SECONDS = 10.0


@dataclass(frozen=True)
class BcvRateQuote:
    rate: Decimal
    source_url: str
    updated_at: str = ""
    source_name: str = "BCV"
    currency: str = "USD"

    def to_cache_dict(self) -> dict[str, str]:
        return {
            "rate": str(self.rate),
            "source_url": self.source_url,
            "updated_at": self.updated_at,
            "source_name": self.source_name,
            "currency": self.currency,
        }

    @classmethod
    def from_cache_dict(cls, data: dict[str, Any]) -> BcvRateQuote:
        rate = quantize_rate(to_decimal(data.get("rate"), "rate"))
        if rate <= 0:
            raise ValueError("La tasa cacheada debe ser mayor a cero.")
        return cls(
            rate=rate,
            source_url=str(data.get("source_url") or DEFAULT_BCV_API_URL),
            updated_at=str(data.get("updated_at") or ""),
            source_name=str(data.get("source_name") or "BCV"),
            currency=str(data.get("currency") or "USD"),
        )


def validate_bcv_api_url(url: str | None) -> str:
    """Valida que la URL de API BCV tenga esquema http/https y host válido."""
    cleaned = (url or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) > 300:
        raise ValueError("La URL de API BCV no puede superar los 300 caracteres.")
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("La URL de API BCV debe comenzar por http:// o https:// e incluir un host válido.")
    return cleaned


def get_venezuela_today(now_utc: datetime | None = None) -> str:
    """Devuelve la fecha calendario actual en Venezuela (America/Caracas, UTC-4) en formato YYYY-MM-DD."""
    current = now_utc or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return current.astimezone(VENEZUELA_TZ).date().isoformat()


def build_shared_cache_key(api_url: str, rate_date: str) -> str:
    """Clave determinística para caché compartida en Redis multi-site."""
    normalized = validate_bcv_api_url(api_url) or DEFAULT_BCV_API_URL
    url_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:12]
    return f"avilasuite:bcv_rate:{url_hash}:{rate_date}"


def parse_dolarapi_payload(payload: dict[str, Any], source_url: str = DEFAULT_BCV_API_URL) -> BcvRateQuote:
    """Parsea la respuesta JSON de DolarApi Venezuela (o endpoints compatibles)."""
    if not isinstance(payload, dict):
        raise ValueError("La respuesta de la API BCV debe ser un objeto JSON.")

    moneda = str(payload.get("moneda") or "USD").strip().upper()
    if moneda and moneda != "USD":
        raise ValueError(f"Moneda inesperada en API BCV: {moneda!r} (se esperaba 'USD').")

    raw_rate: Any = None
    for candidate_key in ("promedio", "venta", "compra", "rate"):
        val = payload.get(candidate_key)
        if val is not None and val != "":
            raw_rate = val
            break

    if raw_rate is None:
        raise ValueError("La respuesta de la API BCV no contiene un valor numérico de tasa ('promedio').")

    rate_dec = quantize_rate(to_decimal(raw_rate, "rate"))
    if rate_dec <= 0:
        raise ValueError(f"La tasa devuelta por la API BCV debe ser mayor a cero (recibido: {rate_dec}).")

    updated_at = str(payload.get("fechaActualizacion") or payload.get("updated_at") or "").strip()
    source_name = str(payload.get("nombre") or payload.get("fuente") or "BCV Oficial").strip()

    return BcvRateQuote(
        rate=rate_dec,
        source_url=source_url,
        updated_at=updated_at,
        source_name=source_name,
        currency="USD",
    )


def fetch_bcv_rate_http(
    api_url: str = DEFAULT_BCV_API_URL,
    timeout_seconds: float = DEFAULT_HTTP_TIMEOUT_SECONDS,
    retries: int = 1,
) -> BcvRateQuote:
    """Consulta la API HTTP externa y devuelve la cotización BCV validada."""
    validated_url = validate_bcv_api_url(api_url) or DEFAULT_BCV_API_URL
    req = Request(
        validated_url,
        headers={
            "Accept": "application/json",
            "User-Agent": "AvilaSuite-ERP/1.0 (+https://avilasuite.com)",
        },
        method="GET",
    )
    raw_body: str | None = None
    last_exc: Exception | None = None
    attempts = max(1, int(retries) + 1)
    for attempt in range(attempts):
        try:
            with urlopen(req, timeout=timeout_seconds) as resp:
                status_code = getattr(resp, "status", 200)
                if status_code != 200:
                    raise RuntimeError(f"La API BCV respondió con HTTP {status_code}.")
                raw_body = resp.read().decode("utf-8")
                break
        except HTTPError as exc:
            raise RuntimeError(f"Error HTTP {exc.code} consultando la API BCV ({validated_url}).") from exc
        except (URLError, TimeoutError) as exc:
            last_exc = exc
            if attempt + 1 < attempts:
                time.sleep(0.5)
                continue
            if isinstance(exc, TimeoutError):
                raise RuntimeError(f"Tiempo de espera agotado consultando la API BCV ({validated_url}).") from exc
            raise RuntimeError(f"No se pudo conectar a la API BCV ({validated_url}): {exc.reason}") from exc

    if raw_body is None:
        raise RuntimeError(f"No se pudo obtener respuesta de la API BCV ({validated_url}): {last_exc}")

    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise RuntimeError("La API BCV devolvió una respuesta que no es JSON válido.") from exc

    return parse_dolarapi_payload(payload, source_url=validated_url)


def format_sync_reference_note(quote: BcvRateQuote, *, manual_trigger: bool = False) -> str:
    mode_label = "manual" if manual_trigger else "automática"
    parts = [f"Sincronización {mode_label} BCV ({quote.source_url})"]
    if quote.updated_at:
        parts.append(f"Actualizado: {quote.updated_at}")
    return " · ".join(parts)


# ---------------------------------------------------------------------------
# Capa Frappe + Caché compartida en Redis multi-site
# ---------------------------------------------------------------------------


def is_auto_sync_bcv_enabled() -> bool:
    """Devuelve True si la sincronización automática está habilitada (por defecto True si nunca se ha guardado)."""
    import frappe

    rows = frappe.db.sql(
        "SELECT value FROM `tabSingles` WHERE doctype = %s AND field = %s LIMIT 1",
        ("Condominium Settings", "auto_sync_bcv_rate"),
    )
    if not rows or rows[0][0] in (None, ""):
        return True
    return bool(int(rows[0][0]))


def resolve_bcv_api_url(settings: Any = None) -> str:
    """Resuelve la URL efectiva: Settings override -> env BCV_RATE_API_URL -> default DolarApi."""
    if settings is None:
        import frappe

        settings = frappe.get_single("Condominium Settings")

    override = validate_bcv_api_url(getattr(settings, "bcv_rate_api_url", None))
    if override:
        return override

    env_url = validate_bcv_api_url(os.environ.get("BCV_RATE_API_URL"))
    if env_url:
        return env_url

    return DEFAULT_BCV_API_URL


def fetch_bcv_rate_cached(
    api_url: str,
    rate_date: str,
    *,
    force_refresh: bool = False,
    ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
) -> tuple[BcvRateQuote, bool]:
    """Obtiene la tasa BCV usando caché Redis compartida entre todos los sitios del bench."""
    import frappe

    cache_key = build_shared_cache_key(api_url, rate_date)
    cache = frappe.cache()

    if not force_refresh:
        cached = cache.get_value(cache_key, shared=True)
        if isinstance(cached, dict):
            try:
                return BcvRateQuote.from_cache_dict(cached), True
            except Exception:
                pass

    quote = fetch_bcv_rate_http(api_url)
    try:
        cache.set_value(cache_key, quote.to_cache_dict(), expires_in_sec=ttl_seconds, shared=True)
    except Exception:
        # Un fallo puntual en caché Redis nunca debe impedir guardar la tasa en MariaDB
        pass
    return quote, False


def _record_sync_status(status_text: str) -> None:
    """Actualiza los metadatos de última sincronización sin disparar validaciones de otros campos."""
    import frappe
    from frappe.utils import now_datetime

    truncated = (status_text or "").strip()[:140]
    frappe.db.set_single_value(
        "Condominium Settings",
        {
            "bcv_last_sync_at": now_datetime(),
            "bcv_last_sync_status": truncated,
        },
    )


def sync_bcv_rate_for_current_site(
    *,
    manual_trigger: bool = False,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Sincroniza la tasa oficial BCV del día VET actual en el sitio Frappe activo.

    Política de idempotencia:
    - En ejecución automática, si `auto_sync_bcv_rate` es falso, se omite.
    - En ejecución automática, si ya existe una tasa `Manual` hoy, NO se pisa ni inserta.
    - Si ya existe una tasa `BCV` hoy con el mismo valor (6 decimales), NO se duplica.
    - En caso contrario, inserta un nuevo `Exchange Rate Snapshot` con UUIDv7.
    """
    import frappe

    settings = frappe.get_single("Condominium Settings")
    auto_enabled = is_auto_sync_bcv_enabled()

    if not manual_trigger and not auto_enabled:
        return {
            "status": "disabled",
            "message": "Sincronización automática BCV desactivada en la configuración del condominio.",
        }

    today_vet = get_venezuela_today()
    existing_today = frappe.get_all(
        "Exchange Rate Snapshot",
        filters={
            "rate_date": today_vet,
            "from_currency": "USD",
            "to_currency": "VES",
        },
        fields=["name", "rate_date", "from_currency", "to_currency", "rate", "source", "reference_note"],
        order_by="creation desc",
    )

    manual_today = next((row for row in existing_today if row.get("source") == "Manual"), None)
    if not manual_trigger and manual_today:
        msg = f"Omitido ({today_vet}): ya existe tasa manual vigente ({float(manual_today['rate']):.4f} VES)."
        _record_sync_status(msg)
        return {
            "status": "skipped_manual_exists",
            "rate_date": today_vet,
            "message": msg,
            "snapshot": {**manual_today, "notes": manual_today.get("reference_note") or ""},
            "from_cache": False,
        }

    api_url = resolve_bcv_api_url(settings)
    quote, from_cache = fetch_bcv_rate_cached(api_url, today_vet, force_refresh=force_refresh)

    for row in existing_today:
        if row.get("source") == "BCV" and quantize_rate(row.get("rate")) == quote.rate:
            msg = f"Actualizada ({today_vet}): tasa BCV {float(quote.rate):.4f} VES ya registrada."
            _record_sync_status(msg)
            return {
                "status": "already_up_to_date",
                "rate_date": today_vet,
                "rate": float(quote.rate),
                "api_url": api_url,
                "from_cache": from_cache,
                "message": msg,
                "snapshot": {**row, "notes": row.get("reference_note") or ""},
            }

    doc = frappe.get_doc(
        {
            "doctype": "Exchange Rate Snapshot",
            "rate_date": today_vet,
            "from_currency": "USD",
            "to_currency": "VES",
            "rate": float(quote.rate),
            "source": "BCV",
            "reference_note": format_sync_reference_note(quote, manual_trigger=manual_trigger),
        }
    )
    doc.insert(ignore_permissions=True)

    msg = f"OK ({today_vet}): registrada tasa BCV {float(quote.rate):.4f} VES."
    _record_sync_status(msg)

    snapshot = doc.as_dict()
    snapshot["notes"] = doc.reference_note or ""
    return {
        "status": "created",
        "rate_date": today_vet,
        "rate": float(quote.rate),
        "api_url": api_url,
        "from_cache": from_cache,
        "message": msg,
        "snapshot": snapshot,
    }


def sync_daily_bcv_rate_for_site() -> None:
    """Entrypoint invocado por Frappe scheduler_events (cron 08:00 y 13:00 VET)."""
    import frappe

    try:
        sync_bcv_rate_for_current_site(manual_trigger=False, force_refresh=False)
    except Exception as exc:
        err_msg = f"Error: {exc}"
        try:
            _record_sync_status(err_msg)
        except Exception:
            pass
        frappe.log_error(
            title="Sincronización automática Tasa BCV",
            message=frappe.get_traceback(),
        )
