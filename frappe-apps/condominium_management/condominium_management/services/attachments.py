"""Validación segura y gestión de claves multi-tenant para facturas y comprobantes en MinIO/S3.

Este módulo es puro (no importa `frappe` al nivel superior) para poder testearse en host sin bench.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
import uuid
from zoneinfo import ZoneInfo

MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024  # 10 MB
VENEZUELA_TZ = ZoneInfo("America/Caracas")

ALLOWED_CATEGORIES = frozenset({"expenses", "payments", "treasury", "notices"})

DOCTYPE_CATEGORY_MAP: dict[str, str] = {
    "Condominium Expense": "expenses",
    "Condominium Payment": "payments",
    "Treasury Movement": "treasury",
    "Owner Payment Report": "payments",
}

SITE_SAFE_RE = re.compile(r"[^a-zA-Z0-9._-]+")
PERIOD_RE = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])")
OBJECT_KEY_SAFE_RE = re.compile(r"^[a-zA-Z0-9._/-]+$")


@dataclass(frozen=True)
class ValidatedAttachment:
    content_type: str
    extension: str
    size: int


def _generate_uuid_str() -> str:
    """Genera UUIDv7 si Python >= 3.14 lo provee nativamente, o UUID4 como fallback en host."""
    uuid7_fn = getattr(uuid, "uuid7", None)
    if callable(uuid7_fn):
        return str(uuid7_fn())
    return str(uuid.uuid4())


def sanitize_site_name(site_name: str) -> str:
    cleaned = (site_name or "").strip().lower()
    cleaned = SITE_SAFE_RE.sub("-", cleaned).strip(".-")
    if not cleaned or ".." in cleaned:
        raise ValueError("Nombre de sitio inválido para almacenamiento S3.")
    return cleaned


def detect_and_validate_attachment(payload: bytes, filename: str = "") -> ValidatedAttachment:
    """Valida tamaño (<= 10 MB) y magic bytes reales (PDF, JPG, PNG o WEBP)."""
    if not isinstance(payload, (bytes, bytearray)):
        raise ValueError("El contenido del archivo es inválido.")
    raw = bytes(payload)
    size = len(raw)
    if size == 0:
        raise ValueError("El archivo está vacío.")
    if size > MAX_ATTACHMENT_BYTES:
        raise ValueError("El archivo supera el tamaño máximo permitido de 10 MB.")

    content_type: str | None = None
    extension: str | None = None

    if raw.startswith(b"%PDF-"):
        content_type, extension = "application/pdf", "pdf"
    elif raw.startswith(b"\xff\xd8\xff"):
        content_type, extension = "image/jpeg", "jpg"
    elif raw.startswith(b"\x89PNG\r\n\x1a\n"):
        content_type, extension = "image/png", "png"
    elif size >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        content_type, extension = "image/webp", "webp"

    if not content_type or not extension:
        raise ValueError("Formato no permitido. Solo se aceptan archivos PDF, JPG, PNG o WEBP.")

    return ValidatedAttachment(content_type=content_type, extension=extension, size=size)


def build_tenant_object_key(
    site_name: str,
    category: str,
    extension: str,
    period_or_date: str | None = None,
    owner_scope: str | None = None,
) -> str:
    """Construye clave aislada multi-tenant: sites/{site}/{category}/{YYYY-MM}/[owner-{id}/]{uuid}.{ext}."""
    safe_site = sanitize_site_name(site_name)
    cleaned_cat = (category or "").strip().lower()
    if cleaned_cat not in ALLOWED_CATEGORIES:
        raise ValueError(
            f"Categoría de adjunto no soportada: {category!r}. "
            f"Usa una de: {', '.join(sorted(ALLOWED_CATEGORIES))}."
        )
    cleaned_ext = (extension or "").strip().lower().lstrip(".")
    if cleaned_ext not in {"pdf", "jpg", "png", "webp"}:
        raise ValueError(f"Extensión no permitida: {extension!r}.")

    period_folder: str | None = None
    if period_or_date:
        m = PERIOD_RE.match(period_or_date.strip())
        if m:
            period_folder = f"{m.group(1)}-{m.group(2)}"
    if not period_folder:
        now_vet = datetime.now(timezone.utc).astimezone(VENEZUELA_TZ)
        period_folder = now_vet.strftime("%Y-%m")

    if owner_scope and str(owner_scope).strip():
        safe_owner = sanitize_site_name(str(owner_scope))
        return f"sites/{safe_site}/{cleaned_cat}/{period_folder}/owner-{safe_owner}/{_generate_uuid_str()}.{cleaned_ext}"

    return f"sites/{safe_site}/{cleaned_cat}/{period_folder}/{_generate_uuid_str()}.{cleaned_ext}"


def build_notice_pdf_object_key(
    site_name: str,
    period_key: str,
    notice_name: str,
) -> str:
    """Construye clave determinista multi-tenant para PDF inmutable de aviso de cobro."""
    safe_site = sanitize_site_name(site_name)
    m = PERIOD_RE.match((period_key or "").strip())
    if not m:
        raise ValueError("El período del aviso debe tener formato YYYY-MM.")
    period_folder = f"{m.group(1)}-{m.group(2)}"
    safe_notice = SITE_SAFE_RE.sub("-", (notice_name or "").strip()).strip(".-")
    if not safe_notice or ".." in safe_notice:
        raise ValueError("Identificador de aviso inválido para almacenamiento S3.")
    return f"sites/{safe_site}/notices/{period_folder}/{safe_notice}.pdf"


def validate_tenant_object_key(site_name: str, object_key: str) -> str:
    """Verifica que la clave S3 pertenezca estrictamente al sitio activo y no tenga path traversal."""
    safe_site = sanitize_site_name(site_name)
    cleaned = (object_key or "").strip().lstrip("/")
    if not cleaned:
        raise ValueError("La clave S3 del archivo es obligatoria.")
    if ".." in cleaned or "\\" in cleaned or not OBJECT_KEY_SAFE_RE.match(cleaned):
        raise ValueError("Clave S3 inválida.")
    expected_prefix = f"sites/{safe_site}/"
    if not cleaned.startswith(expected_prefix):
        raise ValueError("Acceso denegado: el comprobante no pertenece a este condominio.")
    parts = cleaned.split("/")
    if len(parts) not in (5, 6) or parts[2] not in ALLOWED_CATEGORIES:
        raise ValueError("Clave S3 con estructura no permitida.")
    return cleaned


def validate_owner_scoped_object_key(site_name: str, object_key: str, owner_id: str) -> str:
    """Verifica que la clave S3 pertenezca estrictamente a pagos subidos por ese propietario (anti-IDOR)."""
    cleaned = validate_tenant_object_key(site_name, object_key)
    safe_owner = sanitize_site_name(owner_id)
    parts = cleaned.split("/")
    if len(parts) != 6 or parts[2] != "payments" or parts[4] != f"owner-{safe_owner}":
        raise ValueError(
            "Acceso denegado: el comprobante indicado no fue subido por tu cuenta de propietario."
        )
    return cleaned


def infer_download_filename(object_key: str, fallback_prefix: str = "comprobante") -> str:
    """Deriva un nombre seguro de archivo para la cabecera Content-Disposition."""
    base = (object_key or "").rsplit("/", 1)[-1].strip()
    if base and re.match(r"^[a-zA-Z0-9._-]+$", base):
        return base
    return f"{fallback_prefix}.bin"
