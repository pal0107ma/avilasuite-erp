"""Capa agnóstica de proveedor de IA (Google Gemini + OpenAI-compatible) sin dependencias pip extra.

Este módulo es puro al nivel superior (no importa `frappe` en import time) para facilitar
pruebas unitarias deterministas en host sin bench.

Variables de entorno soportadas:
- AI_PROVIDER: `gemini` (default) | `openai_compatible`
- AI_API_KEY: clave secreta del proveedor (nunca se expone al frontend ni a logs)
- AI_MODEL: ej. `gemini-3.5-flash-lite` (default) o `gpt-4o-mini`
- AI_BASE_URL: base URL para `openai_compatible` (default `https://api.openai.com/v1`)
- AI_TIMEOUT_SECONDS: timeout HTTP en segundos (default `45`)
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
import re
from typing import Any, Callable
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

VENEZUELA_TZ = ZoneInfo("America/Caracas")
SUPPORTED_AI_PROVIDERS = frozenset({"gemini", "openai_compatible"})
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_AI_TIMEOUT_SECONDS = 45
QUOTA_TTL_SECONDS = 48 * 3600

JSON_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


class AiServiceError(RuntimeError):
    """Error controlado del servicio de IA (siempre con mensaje seguro para el usuario)."""

    def __init__(self, message: str, *, transient: bool = False) -> None:
        super().__init__(message)
        self.transient = transient


class AiNotConfiguredError(AiServiceError):
    """Indica que AI_API_KEY no está configurada o la IA está deshabilitada."""


class AiQuotaExceededError(AiServiceError):
    """Indica que el condominio alcanzó su límite diario de consultas IA."""


@dataclass(frozen=True)
class AiConfig:
    provider: str = "gemini"
    api_key: str = ""
    model: str = DEFAULT_GEMINI_MODEL
    base_url: str = ""
    timeout_seconds: int = DEFAULT_AI_TIMEOUT_SECONDS

    @property
    def is_configured(self) -> bool:
        if self.provider == "openai_compatible" and self.base_url and (
            "localhost" in self.base_url or "127.0.0.1" in self.base_url or "ollama" in self.base_url.lower()
        ):
            return bool(self.model)
        return bool(self.api_key and self.model)

    @classmethod
    def from_env(cls, overrides: dict[str, Any] | None = None) -> "AiConfig":
        ov = overrides or {}
        raw_provider = str(ov.get("provider") or os.environ.get("AI_PROVIDER") or "gemini").strip().lower()
        if raw_provider in {"openai", "openrouter", "ollama", "openai-compatible"}:
            provider = "openai_compatible"
        elif raw_provider in SUPPORTED_AI_PROVIDERS:
            provider = raw_provider
        else:
            provider = "gemini"

        api_key = str(ov.get("api_key") if ov.get("api_key") is not None else os.environ.get("AI_API_KEY") or "").strip()
        default_model = DEFAULT_GEMINI_MODEL if provider == "gemini" else DEFAULT_OPENAI_MODEL
        model = str(ov.get("model") or os.environ.get("AI_MODEL") or default_model).strip()
        base_url = str(ov.get("base_url") or os.environ.get("AI_BASE_URL") or "").strip().rstrip("/")
        if provider == "openai_compatible" and not base_url:
            base_url = DEFAULT_OPENAI_BASE_URL

        raw_timeout = ov.get("timeout_seconds") or os.environ.get("AI_TIMEOUT_SECONDS") or DEFAULT_AI_TIMEOUT_SECONDS
        try:
            timeout_seconds = max(5, min(180, int(raw_timeout)))
        except (TypeError, ValueError):
            timeout_seconds = DEFAULT_AI_TIMEOUT_SECONDS

        return cls(
            provider=provider,
            api_key=api_key,
            model=model,
            base_url=base_url,
            timeout_seconds=timeout_seconds,
        )


@dataclass(frozen=True)
class AiAttachmentInput:
    data: bytes
    content_type: str
    filename: str = "archivo"


@dataclass(frozen=True)
class AiCompletionResult:
    data: dict[str, Any]
    provider: str
    model: str
    usage: dict[str, int] = field(default_factory=dict)


HttpPostFn = Callable[[str, dict[str, str], dict[str, Any], int], tuple[int, str]]


def _default_http_post(
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    timeout_seconds: int,
) -> tuple[int, str]:
    body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req_headers = {"Content-Type": "application/json", "Accept": "application/json", **headers}
    req = urllib.request.Request(url, data=body_bytes, headers=req_headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            status = getattr(resp, "status", 200)
            text = resp.read().decode("utf-8", errors="replace")
            return int(status), text
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
        return int(exc.code), err_body
    except urllib.error.URLError as exc:
        raise AiServiceError(
            "No se pudo conectar con el proveedor de IA. Verifica la red del servidor o AI_BASE_URL.",
            transient=True,
        ) from exc
    except TimeoutError as exc:
        raise AiServiceError(
            f"El proveedor de IA excedió el tiempo máximo de respuesta ({timeout_seconds}s).",
            transient=True,
        ) from exc


def sanitize_ai_error_message(raw_message: str, api_key: str = "") -> str:
    """Elimina cualquier rastro de API keys o tokens antes de retornar/loggear un error."""
    msg = (raw_message or "").strip()
    if api_key:
        msg = msg.replace(api_key, "[REDACTED]")
    msg = re.sub(r"(AIza[0-9A-Za-z_\-]{10,}|sk-[0-9A-Za-z_\-]{10,})", "[REDACTED]", msg)
    if len(msg) > 320:
        msg = msg[:317] + "..."
    return msg


def parse_json_object_from_text(raw_text: str) -> dict[str, Any]:
    """Extrae y valida un objeto JSON desde texto libre o bloque markdown ```json ... ```."""
    cleaned = (raw_text or "").strip()
    if not cleaned:
        raise AiServiceError("El proveedor de IA devolvió una respuesta vacía.")

    candidates: list[str] = [cleaned]
    fence_match = JSON_FENCE_RE.search(cleaned)
    if fence_match:
        candidates.insert(0, fence_match.group(1).strip())

    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        candidates.append(cleaned[first_brace : last_brace + 1])

    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed

    raise AiServiceError("La respuesta de IA no contiene un objeto JSON válido.")


def _call_gemini(
    *,
    config: AiConfig,
    system_prompt: str,
    user_prompt: str,
    attachments: list[AiAttachmentInput],
    temperature: float,
    http_post: HttpPostFn,
) -> AiCompletionResult:
    base = config.base_url or "https://generativelanguage.googleapis.com/v1beta"
    url = f"{base}/models/{config.model}:generateContent"

    parts: list[dict[str, Any]] = [{"text": user_prompt}]
    for att in attachments:
        parts.append(
            {
                "inlineData": {
                    "mimeType": att.content_type,
                    "data": base64.b64encode(att.data).decode("ascii"),
                }
            }
        )

    payload: dict[str, Any] = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "temperature": temperature,
            "responseMimeType": "application/json",
        },
    }
    headers = {"x-goog-api-key": config.api_key}
    status, body = http_post(url, headers, payload, config.timeout_seconds)
    if status >= 400:
        detail = _extract_provider_error_detail(body)
        raise AiServiceError(
            sanitize_ai_error_message(f"Error de Gemini (HTTP {status}): {detail}", config.api_key),
            transient=status >= 500 or status == 429,
        )

    try:
        envelope = json.loads(body)
    except json.JSONDecodeError as exc:
        raise AiServiceError("Gemini devolvió una respuesta no JSON.") from exc

    candidates = envelope.get("candidates") or []
    if not candidates:
        block_reason = (envelope.get("promptFeedback") or {}).get("blockReason")
        raise AiServiceError(
            f"Gemini no devolvió contenido útil{f' ({block_reason})' if block_reason else ''}."
        )

    resp_parts = ((candidates[0].get("content") or {}).get("parts")) or []
    text_chunks = [str(p.get("text") or "") for p in resp_parts if isinstance(p, dict) and p.get("text")]
    parsed = parse_json_object_from_text("\n".join(text_chunks))

    usage_raw = envelope.get("usageMetadata") or {}
    usage = {
        "prompt_tokens": int(usage_raw.get("promptTokenCount") or 0),
        "completion_tokens": int(usage_raw.get("candidatesTokenCount") or 0),
        "total_tokens": int(usage_raw.get("totalTokenCount") or 0),
    }
    return AiCompletionResult(data=parsed, provider="gemini", model=config.model, usage=usage)


def _call_openai_compatible(
    *,
    config: AiConfig,
    system_prompt: str,
    user_prompt: str,
    attachments: list[AiAttachmentInput],
    temperature: float,
    http_post: HttpPostFn,
) -> AiCompletionResult:
    url = f"{config.base_url}/chat/completions"
    user_content: list[dict[str, Any]] | str
    if attachments:
        blocks: list[dict[str, Any]] = [{"type": "text", "text": user_prompt}]
        for att in attachments:
            b64 = base64.b64encode(att.data).decode("ascii")
            if att.content_type.startswith("image/"):
                blocks.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{att.content_type};base64,{b64}"},
                    }
                )
            elif att.content_type == "application/pdf":
                blocks.append(
                    {
                        "type": "file",
                        "file": {
                            "filename": att.filename or "documento.pdf",
                            "file_data": f"data:application/pdf;base64,{b64}",
                        },
                    }
                )
            else:
                raise AiServiceError(
                    f"El tipo de archivo '{att.content_type}' no es soportado para análisis IA."
                )
        user_content = blocks
    else:
        user_content = user_prompt

    payload: dict[str, Any] = {
        "model": config.model,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
    }
    headers: dict[str, str] = {}
    if config.api_key:
        headers["Authorization"] = f"Bearer {config.api_key}"

    status, body = http_post(url, headers, payload, config.timeout_seconds)
    if status >= 400:
        detail = _extract_provider_error_detail(body)
        raise AiServiceError(
            sanitize_ai_error_message(
                f"Error del proveedor OpenAI-compatible (HTTP {status}): {detail}",
                config.api_key,
            ),
            transient=status >= 500 or status == 429,
        )

    try:
        envelope = json.loads(body)
    except json.JSONDecodeError as exc:
        raise AiServiceError("El proveedor de IA devolvió una respuesta no JSON.") from exc

    choices = envelope.get("choices") or []
    if not choices:
        raise AiServiceError("El proveedor de IA no devolvió opciones de respuesta.")

    msg_content = ((choices[0].get("message") or {}).get("content")) or ""
    if isinstance(msg_content, list):
        msg_content = "\n".join(
            str(item.get("text") or "") for item in msg_content if isinstance(item, dict)
        )
    parsed = parse_json_object_from_text(str(msg_content))

    usage_raw = envelope.get("usage") or {}
    usage = {
        "prompt_tokens": int(usage_raw.get("prompt_tokens") or 0),
        "completion_tokens": int(usage_raw.get("completion_tokens") or 0),
        "total_tokens": int(usage_raw.get("total_tokens") or 0),
    }
    return AiCompletionResult(
        data=parsed,
        provider="openai_compatible",
        model=config.model,
        usage=usage,
    )


def _extract_provider_error_detail(body: str) -> str:
    try:
        parsed = json.loads(body)
        err = parsed.get("error")
        if isinstance(err, dict):
            return str(err.get("message") or err.get("status") or "Error desconocido")
        if err:
            return str(err)
    except Exception:
        pass
    return (body or "Sin detalle")[:200]


def call_structured_ai(
    *,
    system_prompt: str,
    user_prompt: str,
    attachments: list[AiAttachmentInput] | None = None,
    temperature: float = 0.1,
    config: AiConfig | None = None,
    http_post: HttpPostFn | None = None,
) -> AiCompletionResult:
    """Invoca al proveedor de IA configurado y garantiza un objeto JSON válido."""
    cfg = config or AiConfig.from_env()
    if not cfg.is_configured:
        raise AiNotConfiguredError(
            "El asistente de IA no está configurado en el servidor (falta AI_API_KEY en .env.frappe)."
        )

    post_fn = http_post or _default_http_post
    att_list = list(attachments or [])
    if cfg.provider == "gemini":
        return _call_gemini(
            config=cfg,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            attachments=att_list,
            temperature=temperature,
            http_post=post_fn,
        )
    if cfg.provider == "openai_compatible":
        return _call_openai_compatible(
            config=cfg,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            attachments=att_list,
            temperature=temperature,
            http_post=post_fn,
        )
    raise AiServiceError(f"Proveedor de IA no soportado: {cfg.provider!r}.")


# ---------------------------------------------------------------------------
# Estado y Control de Cuota Diaria por Sitio (Redis vía Frappe)
# ---------------------------------------------------------------------------


def _today_vet_str() -> str:
    return datetime.now(timezone.utc).astimezone(VENEZUELA_TZ).strftime("%Y-%m-%d")


def _site_quota_key(site_name: str, day_str: str | None = None) -> str:
    day = day_str or _today_vet_str()
    safe_site = re.sub(r"[^a-zA-Z0-9._-]+", "-", (site_name or "default").strip().lower())
    return f"avila:ai_usage:{safe_site}:{day}"


def get_site_ai_usage_today(site_name: str | None = None) -> int:
    import frappe

    resolved_site = site_name or getattr(frappe.local, "site", "default")
    key = _site_quota_key(resolved_site)
    try:
        raw = frappe.cache.get_value(key)
        return max(0, int(raw or 0))
    except Exception:
        return 0


def get_site_ai_status() -> dict[str, Any]:
    """Devuelve estado seguro del servicio de IA y facturación mensual (sin secretos ni modelos)."""
    import frappe

    from condominium_management.services.ai_billing import get_site_billing_snapshot

    cfg = AiConfig.from_env()
    settings = frappe.get_single("Condominium Settings")
    raw_enabled = settings.get("ai_enabled")
    enabled = True if raw_enabled is None else bool(int(raw_enabled))
    raw_limit = settings.get("ai_daily_limit")
    try:
        daily_limit = max(1, int(raw_limit)) if raw_limit not in (None, "", 0) else 500
    except (TypeError, ValueError):
        daily_limit = 500

    used_today = get_site_ai_usage_today()
    remaining_today = max(0, daily_limit - used_today)
    billing = get_site_billing_snapshot()
    has_monthly_capacity = bool(
        billing["base_tokens_remaining"] > 0 or billing["can_use_extra_budget"]
    )
    available = bool(cfg.is_configured and enabled and remaining_today > 0 and has_monthly_capacity)

    return {
        "configured": cfg.is_configured,
        "enabled": enabled,
        "available": available,
        "daily_limit": daily_limit,
        "used_today": used_today,
        "remaining_today": remaining_today,
        **billing,
    }


def assert_and_consume_site_ai_quota(
    units: int = 1,
    requested_tier: str = "base",
) -> dict[str, Any]:
    """Verifica disponibilidad mensual/diaria, aplica fallback si falta tope USD e incrementa salvaguarda."""
    import frappe

    delta = max(1, int(units))
    status = get_site_ai_status()
    if not status["configured"]:
        raise AiNotConfiguredError(
            "El asistente de IA no está configurado en el servidor (configura AI_API_KEY en .env.frappe)."
        )
    if not status["enabled"]:
        raise AiNotConfiguredError(
            "El asistente de IA está deshabilitado para este condominio en Configuración."
        )

    tier = (requested_tier or "base").strip().lower()
    fallback_applied = False
    if tier in {"advanced", "pro"} and not status.get("can_use_extra_budget"):
        tier = "base"
        fallback_applied = True

    if tier == "base" and int(status.get("base_tokens_remaining") or 0) <= 0 and not status.get("can_use_extra_budget"):
        raise AiQuotaExceededError(
            "Se agotó el cupo base mensual de IA de este condominio y el tope de crédito adicional "
            "está en $0.00 o alcanzado. Puedes ampliar tu tope mensual en Configuración o esperar al 1.º del próximo mes."
        )

    if status["used_today"] + delta > status["daily_limit"]:
        raise AiQuotaExceededError(
            f"Se alcanzó la salvaguarda diaria de consultas IA ({status['daily_limit']}/día). "
            "Intenta nuevamente mañana."
        )

    resolved_site = getattr(frappe.local, "site", "default")
    key = _site_quota_key(resolved_site)
    new_val = status["used_today"] + delta
    try:
        if hasattr(frappe.cache, "incrby"):
            raw_new = frappe.cache.incrby(key, delta)
            new_val = int(raw_new)
            try:
                frappe.cache.expire(key, QUOTA_TTL_SECONDS)
            except Exception:
                pass
            if new_val > status["daily_limit"]:
                # Revertir incremento si otro worker consumió el cupo en paralelo
                try:
                    frappe.cache.decrby(key, delta)
                except Exception:
                    pass
                raise AiQuotaExceededError(
                    f"Se alcanzó la salvaguarda diaria de consultas IA ({status['daily_limit']}/día). "
                    "Intenta nuevamente mañana."
                )
        else:
            frappe.cache.set_value(key, new_val, expires_in_sec=QUOTA_TTL_SECONDS)
    except AiQuotaExceededError:
        raise
    except Exception:
        pass
    return {
        **status,
        "used_today": new_val,
        "remaining_today": max(0, status["daily_limit"] - new_val),
        "effective_tier": tier,
        "fallback_applied": fallback_applied,
    }


def refund_site_ai_quota(units: int = 1) -> int:
    """Reembolsa cuota consumida cuando la llamada IA falla por un error transitorio (5xx/timeout)."""
    import frappe

    delta = max(1, int(units))
    resolved_site = getattr(frappe.local, "site", "default")
    key = _site_quota_key(resolved_site)
    try:
        if hasattr(frappe.cache, "decrby"):
            updated = int(frappe.cache.decrby(key, delta))
            if updated < 0:
                frappe.cache.set_value(key, 0, expires_in_sec=QUOTA_TTL_SECONDS)
                return 0
            return updated
        current = get_site_ai_usage_today(resolved_site)
        updated = max(0, current - delta)
        frappe.cache.set_value(key, updated, expires_in_sec=QUOTA_TTL_SECONDS)
        return updated
    except Exception:
        return 0


def call_site_structured_ai(
    *,
    action: str,
    system_prompt: str,
    user_prompt: str,
    attachments: list[AiAttachmentInput] | None = None,
    temperature: float = 0.1,
    consume_quota: bool = True,
    tier: str = "base",
    extra_audit: dict[str, Any] | None = None,
    config: AiConfig | None = None,
    http_post: HttpPostFn | None = None,
) -> AiCompletionResult:
    """Wrapper con cuota mensual/diaria, reembolso en fallos transitorios, ledger y auditoría."""
    import time

    from condominium_management.services.ai_billing import record_site_ai_usage

    effective_tier = tier
    fallback_applied = False
    if consume_quota:
        quota_state = assert_and_consume_site_ai_quota(1, requested_tier=tier)
        effective_tier = str(quota_state.get("effective_tier") or "base")
        fallback_applied = bool(quota_state.get("fallback_applied"))

    resolved_cfg = config or AiConfig.from_env()
    t0 = time.monotonic()
    try:
        res = call_structured_ai(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            attachments=attachments,
            temperature=temperature,
            config=resolved_cfg,
            http_post=http_post,
        )
    except AiServiceError as exc:
        duration_ms = int((time.monotonic() - t0) * 1000)
        if consume_quota and getattr(exc, "transient", False):
            refund_site_ai_quota(1)
        try:
            record_site_ai_usage(
                action=action,
                tier=effective_tier,
                provider=resolved_cfg.provider,
                model=resolved_cfg.model,
                prompt_tokens=0,
                completion_tokens=0,
                total_tokens=0,
                fallback_applied=fallback_applied,
                duration_ms=duration_ms,
                ok=False,
                error_summary=str(exc),
            )
        except Exception:
            pass
        log_ai_audit_event(
            action=action,
            provider=resolved_cfg.provider,
            model=resolved_cfg.model,
            usage={},
            duration_ms=duration_ms,
            ok=False,
            error=str(exc),
            extra={**(extra_audit or {}), "tier": effective_tier, "fallback_applied": fallback_applied},
        )
        raise

    duration_ms = int((time.monotonic() - t0) * 1000)
    try:
        record_site_ai_usage(
            action=action,
            tier=effective_tier,
            provider=res.provider,
            model=res.model,
            prompt_tokens=int((res.usage or {}).get("prompt_tokens") or 0),
            completion_tokens=int((res.usage or {}).get("completion_tokens") or 0),
            total_tokens=int((res.usage or {}).get("total_tokens") or 0),
            fallback_applied=fallback_applied,
            duration_ms=duration_ms,
            ok=True,
        )
    except Exception:
        pass

    log_ai_audit_event(
        action=action,
        provider=res.provider,
        model=res.model,
        usage=res.usage,
        duration_ms=duration_ms,
        ok=True,
        extra={**(extra_audit or {}), "tier": effective_tier, "fallback_applied": fallback_applied},
    )
    return res


def log_ai_audit_event(
    *,
    action: str,
    provider: str,
    model: str,
    usage: dict[str, int] | None = None,
    duration_ms: int = 0,
    ok: bool = True,
    error: str = "",
    extra: dict[str, Any] | None = None,
) -> None:
    """Registra auditoría estructurada (usuario, sitio, tokens, latencia) sin exponer secretos."""
    try:
        import frappe

        logger = frappe.logger("avila_ai")
        payload = {
            "site": getattr(frappe.local, "site", "default"),
            "user": getattr(getattr(frappe, "session", None), "user", "unknown"),
            "action": action,
            "provider": provider,
            "model": model,
            "ok": bool(ok),
            "duration_ms": int(duration_ms),
            "usage": usage or {},
            **({"error": sanitize_ai_error_message(error)} if error else {}),
            **(extra or {}),
        }
        logger.info(json.dumps(payload, ensure_ascii=False, default=str))
    except Exception:
        pass
