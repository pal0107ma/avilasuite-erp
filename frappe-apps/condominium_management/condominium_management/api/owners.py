"""API dedicada exclusivamente a propietarios autenticados vía APISIX (isolated/owners).

Seguridad:
- Solo accesible cuando auth.py valida X-Avila-Gateway-Secret + X-Avila-Auth-Realm=owners
  y fija frappe.local.avila_owner_identity.
- Todas las consultas y descargas se acotan estrictamente a las unidades con
  Unit Ownership Activo pertenecientes a la cédula verificada en el token federado.
"""

from __future__ import annotations

import json
from typing import Any

from condominium_management.services.attachments import (
    build_tenant_object_key,
    detect_and_validate_attachment,
    infer_download_filename,
    validate_tenant_object_key,
)
from condominium_management.services.money import quantize_money, to_decimal
from condominium_management.services.owner_custody import build_custody_account_ledger
from condominium_management.services.owner_payments import (
    build_unified_payment_history,
    compute_receipt_sha256,
    is_date_within_ownership_window,
    parse_target_units_json,
    validate_owner_payment_report_input,
    validate_owner_receipt_submission,
)
from condominium_management.services.storage import MinioConfig, MinioStorageService
from condominium_management.services.validators import normalize_phone


def _emails_match_strict(owner_email: str | None, verified_email: str | None) -> tuple[bool, str]:
    """Valida que el propietario tenga correo en padrón y coincida exactamente con el correo verificado."""
    registered = (owner_email or "").strip().lower()
    incoming = (verified_email or "").strip().lower()
    if not incoming:
        return False, "EMAIL_NOT_VERIFIED"
    if not registered:
        return False, "OWNER_EMAIL_NOT_REGISTERED"
    if registered != incoming:
        return False, "OWNER_EMAIL_MISMATCH"
    return True, "OK"


def evaluate_owner_membership(
    owner_row: dict[str, Any] | None,
    active_units: list[dict[str, Any]],
    *,
    verified_email: str | None = None,
) -> tuple[bool, dict[str, Any]]:
    """Regla pura de elegibilidad para afiliación de propietarios.

    Exige:
    1. Condominium Owner existente con status == "Activo".
    2. Correo verificado de Keycloak coincidiendo exactamente con Condominium Owner.email.
    3. Al menos un vínculo Unit Ownership con status == "Activo".
    """
    if not owner_row:
        return (
            False,
            {
                "confirmed": False,
                "code": "OWNER_NOT_FOUND",
                "message": "Tu cédula no se encuentra registrada en el padrón de propietarios de este condominio.",
            },
        )

    if str(owner_row.get("status") or "").strip() != "Activo":
        return (
            False,
            {
                "confirmed": False,
                "code": "OWNER_INACTIVE",
                "message": "Tu registro de propietario en este condominio se encuentra inactivo.",
            },
        )

    email_ok, email_code = _emails_match_strict(owner_row.get("email"), verified_email)
    if not email_ok:
        if email_code == "EMAIL_NOT_VERIFIED":
            msg = "Debes verificar tu correo electrónico antes de afiliarte a este condominio."
        elif email_code == "OWNER_EMAIL_NOT_REGISTERED":
            msg = (
                "No se pudo verificar tu pertenencia: tu perfil en este condominio no tiene un correo "
                "electrónico registrado. Contacta a la administradora para actualizar el padrón."
            )
        else:
            # Mensaje genérico que nunca filtra el correo registrado en el padrón
            msg = (
                "No se pudo verificar tu pertenencia: tu correo electrónico verificado no coincide con "
                "el registrado en el padrón de este condominio. Contacta a la administradora."
            )
        return (
            False,
            {
                "confirmed": False,
                "code": email_code,
                "message": msg,
            },
        )

    valid_units = [
        {
            "unit_id": str(u.get("unit_id") or u.get("unit") or ""),
            "unit_code": str(u.get("unit_code") or ""),
            "label": str(u.get("label") or u.get("unit_code") or ""),
            "ownership_percent": float(u.get("ownership_percent") or 0),
            "is_primary": bool(u.get("is_primary")),
        }
        for u in active_units
        if str(u.get("status") or "Activo").strip() == "Activo"
    ]

    if not valid_units:
        return (
            False,
            {
                "confirmed": False,
                "code": "OWNER_NO_ACTIVE_UNITS",
                "message": "Tu cédula no tiene actualmente ninguna unidad activa asignada en este condominio.",
            },
        )

    return (
        True,
        {
            "confirmed": True,
            "cedula": str(owner_row.get("cedula") or ""),
            "owner_name": str(owner_row.get("full_name") or ""),
            "units": valid_units,
        },
    )


def _require_owner_identity() -> dict[str, str]:
    import frappe

    identity = getattr(frappe.local, "avila_owner_identity", None)
    if not isinstance(identity, dict) or not identity.get("cedula"):
        frappe.throw(
            "Acceso denegado: se requiere autenticación verificada de propietario vía APISIX.",
            frappe.PermissionError,
        )
    return identity


def _storage_from_site_settings() -> MinioStorageService:
    import frappe

    overrides: dict[str, str | None] = {}
    try:
        settings = frappe.get_single("Condominium Settings")
        if settings.minio_endpoint:
            overrides["endpoint_url"] = settings.minio_endpoint
        if settings.minio_files_bucket:
            overrides["files_bucket"] = settings.minio_files_bucket
        if settings.minio_backups_bucket:
            overrides["backups_bucket"] = settings.minio_backups_bucket
    except Exception:
        pass
    return MinioStorageService(config=MinioConfig.from_env(overrides))


def _load_historic_units_for_owner(owner_id: str) -> list[dict[str, Any]]:
    import frappe

    hist_links = frappe.get_all(
        "Unit Ownership",
        filters={"condominium_owner": owner_id, "status": "Histórico"},
        fields=["unit", "ownership_percent", "is_primary", "start_date", "end_date"],
        order_by="end_date desc, start_date desc",
        ignore_permissions=True,
    )
    if not hist_links:
        return []
    unit_ids = sorted({l["unit"] for l in hist_links if l.get("unit")})
    unit_rows = frappe.get_all(
        "Condominium Unit",
        filters={"name": ["in", unit_ids]},
        fields=["name", "unit_code", "tower_block", "floor"],
        ignore_permissions=True,
    )
    unit_map = {r["name"]: r for r in unit_rows}
    windows_by_unit: dict[str, list[tuple[str, str]]] = {}
    meta_by_unit: dict[str, dict[str, Any]] = {}
    for l in hist_links:
        uid = l["unit"]
        u = unit_map.get(uid)
        if not u:
            continue
        start_s = str(l.get("start_date") or "")
        end_s = str(l.get("end_date") or "")
        windows_by_unit.setdefault(uid, []).append((start_s, end_s))
        if uid not in meta_by_unit:
            label_parts = [u.get("unit_code") or uid]
            if u.get("tower_block"):
                label_parts.append(str(u["tower_block"]))
            meta_by_unit[uid] = {
                "unit_id": uid,
                "unit_code": str(u.get("unit_code") or uid),
                "label": " · ".join(label_parts),
                "tower_block": str(u.get("tower_block") or ""),
                "floor": str(u.get("floor") or ""),
                "ownership_percent": float(l.get("ownership_percent") or 0),
                "is_primary": bool(l.get("is_primary")),
                "status": "Histórico",
                "start_date": start_s,
                "end_date": end_s,
                "historic_windows": [],
                "current_balance_usd": 0.0,
                "current_balance_ves": 0.0,
                "credit_balance_usd": 0.0,
            }
    result: list[dict[str, Any]] = []
    for uid, entry in meta_by_unit.items():
        entry["historic_windows"] = windows_by_unit.get(uid, [])
        result.append(entry)
    result.sort(key=lambda item: item["unit_code"])
    return result


def _matches_any_historic_window(date_str: str | None, windows: list[tuple[str, str]]) -> bool:
    return any(is_date_within_ownership_window(date_str, s, e) for s, e in windows)


def _resolve_owner_for_portal(
    *, require_active_units: bool = True, allow_historic_readonly: bool = False
) -> tuple[dict[str, Any], list[dict[str, Any]], str]:
    """Resuelve el propietario autenticado: full, historic_and_custody, custody_only o historic_only."""
    import frappe

    identity = _require_owner_identity()
    cedula = identity["cedula"]
    verified_email = str(identity.get("email") or "").strip().lower()

    owner_row = frappe.db.get_value(
        "Condominium Owner",
        {"cedula": cedula},
        ["name", "full_name", "cedula", "email", "phone", "address", "status"],
        as_dict=True,
    )
    if not owner_row:
        frappe.throw(
            "Tu cédula no corresponde a un propietario registrado en este condominio.",
            frappe.PermissionError,
        )

    email_ok, email_code = _emails_match_strict(owner_row.get("email"), verified_email)
    if not email_ok:
        if email_code == "OWNER_EMAIL_NOT_REGISTERED":
            frappe.throw(
                "Acceso denegado: tu perfil en este condominio no tiene un correo electrónico registrado. "
                "Contacta a la administradora.",
                frappe.PermissionError,
            )
        frappe.throw(
            "Acceso denegado: tu correo electrónico verificado no coincide con el registrado en el padrón "
            "de este condominio. Contacta a la administradora.",
            frappe.PermissionError,
        )

    units: list[dict[str, Any]] = []
    if owner_row.get("status") == "Activo":
        links = frappe.get_all(
            "Unit Ownership",
            filters={"condominium_owner": owner_row["name"], "status": "Activo"},
            fields=["unit", "ownership_percent", "is_primary", "status"],
            ignore_permissions=True,
        )
        unit_ids = [link["unit"] for link in links if link.get("unit")]
        if unit_ids:
            unit_rows = frappe.get_all(
                "Condominium Unit",
                filters={"name": ["in", unit_ids], "status": "Activa"},
                fields=[
                    "name",
                    "unit_code",
                    "tower_block",
                    "floor",
                    "area_m2",
                    "status",
                    "current_balance_usd",
                    "current_balance_ves",
                    "credit_balance_usd",
                ],
                ignore_permissions=True,
            )
            unit_map = {row["name"]: row for row in unit_rows}

            for link in links:
                u = unit_map.get(link["unit"])
                if not u:
                    continue
                label_parts = [u.get("unit_code") or link["unit"]]
                if u.get("tower_block"):
                    label_parts.append(str(u["tower_block"]))
                units.append(
                    {
                        "unit_id": u["name"],
                        "unit_code": str(u.get("unit_code") or u["name"]),
                        "label": " · ".join(label_parts),
                        "tower_block": str(u.get("tower_block") or ""),
                        "floor": str(u.get("floor") or ""),
                        "ownership_percent": float(link.get("ownership_percent") or 0),
                        "is_primary": bool(link.get("is_primary")),
                        "status": str(link.get("status") or "Activo"),
                        "current_balance_usd": float(quantize_money(u.get("current_balance_usd") or 0)),
                        "current_balance_ves": float(quantize_money(u.get("current_balance_ves") or 0)),
                        "credit_balance_usd": float(quantize_money(u.get("credit_balance_usd") or 0)),
                    }
                )

            units.sort(key=lambda item: item["unit_code"])

    if units:
        return owner_row, units, "full"

    has_custody = False
    if not require_active_units:
        has_custody = bool(
            frappe.db.exists("Treasury Account", {"custodian_owner": owner_row["name"]})
        )

    historic_units: list[dict[str, Any]] = []
    if allow_historic_readonly:
        historic_units = _load_historic_units_for_owner(owner_row["name"])

    if has_custody and historic_units:
        return owner_row, historic_units, "historic_and_custody"

    if has_custody:
        return owner_row, [], "custody_only"

    if historic_units:
        return owner_row, historic_units, "historic_only"

    if owner_row.get("status") != "Activo":
        frappe.throw(
            "Tu cédula no corresponde a un propietario activo en este condominio.",
            frappe.PermissionError,
        )
    frappe.throw(
        "Tu cédula no tiene unidades activas asignadas en este condominio.",
        frappe.PermissionError,
    )


def _fetch_owner_payment_reports_for_units(
    unit_ids: list[str],
    *,
    statuses: list[str] | None = None,
    fields: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Consulta reportes en SQL filtrando directamente por unidad o target_units_json (excluye Borrador)."""
    import frappe

    cleaned_ids = [uid.strip() for uid in unit_ids if uid and uid.strip()]
    if not cleaned_ids:
        return []

    selected_fields = fields or [
        "name",
        "status",
        "unit",
        "unit_code_snapshot",
        "target_units_json",
        "owner_name_snapshot",
        "submitted_by_cedula",
        "payment_type",
        "payment_date",
        "submitted_at",
        "creation",
        "payment_method",
        "treasury_account",
        "currency",
        "amount_original",
        "exchange_rate",
        "amount_usd_estimated",
        "reference_number",
        "receipt_s3_key",
        "owner_notes",
        "rejection_reason",
        "reversal_reason",
        "reviewed_at",
        "approved_payment",
        "approved_payments_json",
    ]
    columns_sql = ", ".join(f"`{col}`" for col in selected_fields)

    placeholders = ", ".join(["%s"] * len(cleaned_ids))
    unit_clauses = [f"`unit` IN ({placeholders})"]
    params: list[Any] = list(cleaned_ids)
    for uid in cleaned_ids:
        escaped_like = uid.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        unit_clauses.append("`target_units_json` LIKE %s ESCAPE '\\\\'")
        params.append(f'%"{escaped_like}"%')

    where_clauses = [f"({' OR '.join(unit_clauses)})"]
    if statuses:
        st_placeholders = ", ".join(["%s"] * len(statuses))
        where_clauses.append(f"`status` IN ({st_placeholders})")
        params.extend(statuses)
    else:
        where_clauses.append("`status` != 'Borrador'")

    sql = (
        f"SELECT {columns_sql} FROM `tabOwner Payment Report` "
        f"WHERE {' AND '.join(where_clauses)} "
        "ORDER BY `creation` DESC"
    )
    rows = frappe.db.sql(sql, tuple(params), as_dict=True)
    allowed_set = set(cleaned_ids)
    return [
        r
        for r in rows
        if r.get("unit") in allowed_set
        or any(
            tu["unit_id"] in allowed_set
            for tu in parse_target_units_json(r.get("target_units_json"))
        )
    ]


def _resolve_active_owner_and_units() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Resuelve el Condominium Owner activo y sus unidades con vínculo y unidad Activa, o lanza 403."""
    owner_row, units, _ = _resolve_owner_for_portal(require_active_units=True)
    return owner_row, units


def _filter_allowed_unit_ids(units: list[dict[str, Any]], unit_id: str | None) -> list[str]:
    import frappe

    allowed_ids = [u["unit_id"] for u in units]
    if not unit_id or not str(unit_id).strip():
        return allowed_ids
    cleaned = str(unit_id).strip()
    if cleaned not in allowed_ids:
        frappe.throw(
            "Acceso denegado: la unidad solicitada no pertenece a tu cuenta de propietario.",
            frappe.PermissionError,
        )
    return [cleaned]


def _whitelist_decorator():
    try:
        import frappe

        return frappe.whitelist()
    except ImportError:
        return lambda fn: fn


@_whitelist_decorator()
def verify_membership() -> dict[str, Any]:
    """Verifica si la cédula del propietario autenticado pertenece activamente a este condominio."""
    import frappe

    identity = _require_owner_identity()
    cedula = identity["cedula"]

    owner_row = frappe.db.get_value(
        "Condominium Owner",
        {"cedula": cedula},
        ["name", "full_name", "cedula", "email", "status"],
        as_dict=True,
    )

    active_units: list[dict[str, Any]] = []
    if owner_row and owner_row.get("status") == "Activo":
        links = frappe.get_all(
            "Unit Ownership",
            filters={"condominium_owner": owner_row["name"], "status": "Activo"},
            fields=["unit", "ownership_percent", "is_primary", "status"],
            ignore_permissions=True,
        )
        unit_ids = [link["unit"] for link in links if link.get("unit")]
        unit_map: dict[str, dict[str, Any]] = {}
        if unit_ids:
            unit_rows = frappe.get_all(
                "Condominium Unit",
                filters={"name": ["in", unit_ids], "status": "Activa"},
                fields=["name", "unit_code", "tower_block", "status"],
                ignore_permissions=True,
            )
            unit_map = {row["name"]: row for row in unit_rows}

        for link in links:
            u = unit_map.get(link["unit"])
            if not u:
                continue
            label = u.get("unit_code") or link["unit"]
            if u.get("tower_block"):
                label = f"{label} · {u['tower_block']}"
            active_units.append(
                {
                    "unit_id": link["unit"],
                    "unit_code": u.get("unit_code") or link["unit"],
                    "label": label,
                    "ownership_percent": link.get("ownership_percent") or 0,
                    "is_primary": bool(link.get("is_primary")),
                    "status": link.get("status") or "Activo",
                }
            )

    ok, payload = evaluate_owner_membership(
        owner_row,
        active_units,
        verified_email=identity.get("email"),
    )
    if not ok:
        frappe.local.response["http_status_code"] = 403
        return payload

    return payload


@_whitelist_decorator()
def get_condominium_summary() -> dict[str, Any]:
    """Resumen del condominio, tasa BCV, cuentas de pago activas y saldos de las unidades del propietario."""
    import frappe
    from frappe.utils import nowdate

    from condominium_management.condominium_management.doctype.exchange_rate_snapshot.exchange_rate_snapshot import (
        get_latest_exchange_rate,
    )

    owner_row, units, access_mode = _resolve_owner_for_portal(
        require_active_units=False, allow_historic_readonly=True
    )
    allowed_ids = [u["unit_id"] for u in units]

    # Enriquecer copropietarios por unidad (solo en modo activo)
    if allowed_ids and access_mode == "full":
        co_links = frappe.get_all(
            "Unit Ownership",
            filters={"unit": ["in", allowed_ids], "status": "Activo"},
            fields=["unit", "owner_name_snapshot", "ownership_percent", "is_primary"],
            order_by="is_primary desc, ownership_percent desc",
            ignore_permissions=True,
        )
        co_by_unit: dict[str, list[dict[str, Any]]] = {}
        for cl in co_links:
            co_by_unit.setdefault(cl["unit"], []).append(
                {
                    "full_name": str(cl.get("owner_name_snapshot") or ""),
                    "ownership_percent": float(cl.get("ownership_percent") or 0),
                    "is_primary": bool(cl.get("is_primary")),
                }
            )
        for u in units:
            u["co_owners"] = co_by_unit.get(u["unit_id"], [])

    settings = frappe.get_single("Condominium Settings")
    latest_rate = get_latest_exchange_rate(nowdate())

    accounts = frappe.get_all(
        "Treasury Account",
        filters={"status": "Activa", "accepts_owner_payments": 1},
        fields=[
            "name",
            "account_name",
            "account_type",
            "currency",
            "bank_name",
            "bank_code",
            "account_number",
            "holder_name",
            "holder_document",
            "pago_movil_phone",
            "payment_instructions",
        ],
        order_by="currency asc, account_name asc",
        ignore_permissions=True,
    )

    open_notices_count = 0
    pending_reports_count = 0
    if allowed_ids and access_mode == "full":
        open_notice_rows = frappe.get_all(
            "Condominium Notice",
            filters={
                "unit": ["in", allowed_ids],
                "docstatus": 1,
                "status": ["in", ["Emitido", "Parcial"]],
                "outstanding_usd": [">", 0],
            },
            fields=["unit"],
            ignore_permissions=True,
        )
        open_by_unit: dict[str, int] = {}
        for nr in open_notice_rows:
            uid = str(nr.get("unit") or "")
            if uid:
                open_by_unit[uid] = open_by_unit.get(uid, 0) + 1
        open_notices_count = len(open_notice_rows)

        pending_reports_rows = _fetch_owner_payment_reports_for_units(
            allowed_ids,
            statuses=["Pendiente"],
            fields=["name", "unit", "target_units_json"],
        )
        pending_reports_count = len(pending_reports_rows)
        pending_by_unit: dict[str, int] = {}
        allowed_set = set(allowed_ids)
        for r in pending_reports_rows:
            covered_units = {
                tu["unit_id"]
                for tu in parse_target_units_json(r.get("target_units_json"))
                if tu["unit_id"] in allowed_set
            }
            if r.get("unit") in allowed_set:
                covered_units.add(str(r["unit"]))
            for uid in covered_units:
                pending_by_unit[uid] = pending_by_unit.get(uid, 0) + 1

        for u in units:
            u["open_notices_count"] = open_by_unit.get(u["unit_id"], 0)
            u["pending_reports_count"] = pending_by_unit.get(u["unit_id"], 0)
    else:
        for u in units:
            u["open_notices_count"] = 0
            u["pending_reports_count"] = 0

    total_balance_usd = float(
        quantize_money(sum((to_decimal(u["current_balance_usd"]) for u in units), to_decimal(0)))
    )
    total_balance_ves = float(
        quantize_money(sum((to_decimal(u["current_balance_ves"]) for u in units), to_decimal(0)))
    )
    total_credit_usd = float(
        quantize_money(sum((to_decimal(u["credit_balance_usd"]) for u in units), to_decimal(0)))
    )

    custody_rows = frappe.get_all(
        "Treasury Account",
        filters={"custodian_owner": owner_row["name"]},
        fields=["name", "currency", "current_balance", "status"],
        ignore_permissions=True,
    )
    active_custody = [c for c in custody_rows if c.get("status") == "Activa"]
    custody_total_usd = float(
        quantize_money(
            sum((to_decimal(c.get("current_balance") or 0) for c in active_custody if c.get("currency") == "USD"), to_decimal(0))
        )
    )
    custody_total_ves = float(
        quantize_money(
            sum((to_decimal(c.get("current_balance") or 0) for c in active_custody if c.get("currency") == "VES"), to_decimal(0))
        )
    )

    return {
        "access_mode": access_mode,
        "owner": {
            "id": owner_row["name"],
            "full_name": owner_row["full_name"],
            "cedula": owner_row["cedula"],
            "email": owner_row.get("email") or "",
            "phone": owner_row.get("phone") or "",
            "address": owner_row.get("address") or "",
        },
        "condominium": {
            "condominium_name": settings.condominium_name or "Condominio",
            "rif": settings.rif or "",
            "address": settings.address or "",
            "base_currency": settings.base_currency or "USD",
            "secondary_currency": settings.secondary_currency or "VES",
        },
        "latest_exchange_rate": (
            {
                "rate_date": str(latest_rate["rate_date"]),
                "rate": float(latest_rate["rate"]),
                "source": str(latest_rate["source"]),
            }
            if latest_rate
            else None
        ),
        "units": units,
        "totals": {
            "outstanding_usd": total_balance_usd,
            "outstanding_ves": total_balance_ves,
            "credit_balance_usd": total_credit_usd,
            "open_notices_count": open_notices_count,
            "pending_reports_count": pending_reports_count,
        },
        "payment_accounts": accounts if access_mode == "full" else [],
        "custody_summary": {
            "has_custody_accounts": len(custody_rows) > 0,
            "active_accounts_count": len(active_custody),
            "total_accounts_count": len(custody_rows),
            "total_usd": custody_total_usd,
            "total_ves": custody_total_ves,
        },
    }


@_whitelist_decorator()
def list_notices(
    unit_id: str | None = None,
    status: str | None = None,
    year: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Lista los avisos de cobro emitidos para las unidades del propietario (activo o histórico acotado)."""
    import frappe
    from frappe.utils import nowdate

    _, units, access_mode = _resolve_owner_for_portal(
        require_active_units=False, allow_historic_readonly=True
    )
    if not units:
        frappe.throw(
            "Tu cuenta no posee unidades activas ni históricas para consultar avisos de cobro.",
            frappe.PermissionError,
        )
    is_historic_mode = access_mode in ("historic_only", "historic_and_custody")
    target_unit_ids = _filter_allowed_unit_ids(units, unit_id)
    unit_code_map = {u["unit_id"]: u["unit_code"] for u in units}
    historic_windows_map = {u["unit_id"]: u.get("historic_windows") or [] for u in units}

    rows = frappe.get_all(
        "Condominium Notice",
        filters={"unit": ["in", target_unit_ids], "docstatus": 1},
        fields=[
            "name",
            "is_opening_balance",
            "period_key",
            "unit",
            "unit_code_snapshot",
            "owner_snapshot",
            "issue_date",
            "due_date",
            "exchange_rate_usd_ves",
            "aliquot_percent",
            "common_share_usd",
            "reserve_share_usd",
            "exclusive_charges_usd",
            "rounding_adjustment_usd",
            "total_usd",
            "total_ves",
            "outstanding_usd",
            "status",
            "pdf_s3_key",
        ],
        order_by="period_key desc, issue_date desc, name desc",
        ignore_permissions=True,
    )

    today = str(nowdate())
    cleaned_status = (status or "").strip()
    cleaned_year = (year or "").strip()

    items = []
    for r in rows:
        issue_s = str(r.get("issue_date") or "")
        if is_historic_mode:
            if not _matches_any_historic_window(issue_s, historic_windows_map.get(r["unit"], [])):
                continue
        if cleaned_year and not str(r.get("period_key") or "").startswith(cleaned_year):
            continue
        out_usd = float(quantize_money(r.get("outstanding_usd") or 0))
        st = r.get("status") or "Emitido"
        due_s = str(r.get("due_date") or "")
        if cleaned_status and cleaned_status != "Todos":
            if cleaned_status == "Vencido":
                if not (out_usd > 0 and st != "Pagado" and due_s and due_s < today):
                    continue
            elif st != cleaned_status:
                continue

        items.append(
            {
                "notice_id": r["name"],
                "period_key": r["period_key"],
                "is_opening_balance": bool(int(r.get("is_opening_balance") or 0)),
                "unit_id": r["unit"],
                "unit_code": unit_code_map.get(r["unit"]) or r.get("unit_code_snapshot") or r["unit"],
                "owner_snapshot": r.get("owner_snapshot") or "",
                "issue_date": issue_s,
                "due_date": due_s,
                "exchange_rate_usd_ves": float(r.get("exchange_rate_usd_ves") or 0),
                "aliquot_percent": float(r.get("aliquot_percent") or 0),
                "common_share_usd": float(quantize_money(r.get("common_share_usd") or 0)),
                "reserve_share_usd": float(quantize_money(r.get("reserve_share_usd") or 0)),
                "exclusive_charges_usd": float(quantize_money(r.get("exclusive_charges_usd") or 0)),
                "rounding_adjustment_usd": float(quantize_money(r.get("rounding_adjustment_usd") or 0)),
                "total_usd": float(quantize_money(r.get("total_usd") or 0)),
                "total_ves": float(quantize_money(r.get("total_ves") or 0)),
                "outstanding_usd": out_usd,
                "status": st,
                "has_pdf": bool(str(r.get("pdf_s3_key") or "").strip()),
            }
        )

    total_count = len(items)
    res_offset = max(int(offset or 0), 0)
    res_limit = min(max(int(limit or 50), 1), 200)
    paged = items[res_offset : res_offset + res_limit]
    return {
        "items": paged,
        "total_count": total_count,
        "has_more": (res_offset + len(paged)) < total_count,
    }


@_whitelist_decorator()
def download_notice_pdf(notice_id: str | None = None, download: int = 1) -> Any:
    """Descarga el PDF inmutable del aviso de cobro verificando titularidad activa o ventana histórica."""
    import frappe
    from werkzeug.wrappers import Response

    from condominium_management.services.notice_pdf import ensure_notice_pdf

    _, units, access_mode = _resolve_owner_for_portal(
        require_active_units=False, allow_historic_readonly=True
    )
    if not units:
        frappe.throw(
            "Tu cuenta no posee unidades activas ni históricas para descargar avisos de cobro.",
            frappe.PermissionError,
        )
    is_historic_mode = access_mode in ("historic_only", "historic_and_custody")
    allowed_ids = {u["unit_id"] for u in units}
    unit_code_map = {u["unit_id"]: u["unit_code"] for u in units}
    historic_windows_map = {u["unit_id"]: u.get("historic_windows") or [] for u in units}

    resolved_notice_id = (notice_id or frappe.form_dict.get("notice_id") or "").strip()
    if not resolved_notice_id:
        frappe.throw("El parámetro notice_id es obligatorio.")

    notice_meta = frappe.db.get_value(
        "Condominium Notice",
        resolved_notice_id,
        ["name", "unit", "period_key", "issue_date", "docstatus"],
        as_dict=True,
    )
    if not notice_meta or int(notice_meta["docstatus"]) != 1:
        frappe.throw("El aviso de cobro solicitado no existe.", frappe.DoesNotExistError)
    if notice_meta["unit"] not in allowed_ids:
        frappe.throw(
            "Acceso denegado: este aviso de cobro no pertenece a ninguna de tus unidades.",
            frappe.PermissionError,
        )
    if is_historic_mode:
        if not _matches_any_historic_window(
            str(notice_meta.get("issue_date") or ""),
            historic_windows_map.get(notice_meta["unit"], []),
        ):
            frappe.throw(
                "Acceso denegado: este aviso corresponde a un período fuera de tu vigencia histórica.",
                frappe.PermissionError,
            )

    prev_user = frappe.session.user
    try:
        # La generación/caché de PDF lee gastos y configuración interna del condominio
        frappe.set_user("Administrator")
        _, pdf_bytes = ensure_notice_pdf(resolved_notice_id)
    finally:
        frappe.set_user(prev_user)

    unit_code = unit_code_map.get(notice_meta["unit"], "unidad")
    safe_unit = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in unit_code)
    filename = f"Aviso_{notice_meta['period_key']}_{safe_unit}.pdf"
    disposition = "attachment" if int(download or 0) else "inline"

    resp = Response(pdf_bytes, status=200, mimetype="application/pdf")
    resp.headers["Content-Disposition"] = f'{disposition}; filename="{filename}"'
    resp.headers["Cache-Control"] = "private, max-age=300"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


def _parse_unit_ids_arg(raw_unit_ids: Any, fallback_unit_id: str | None, units: list[dict[str, Any]]) -> list[str]:
    import frappe

    allowed_ids = {u["unit_id"] for u in units}
    parsed: list[str] = []

    if raw_unit_ids not in (None, ""):
        candidate = raw_unit_ids
        if isinstance(raw_unit_ids, str):
            trimmed = raw_unit_ids.strip()
            if trimmed.startswith("["):
                try:
                    candidate = json.loads(trimmed)
                except Exception:
                    frappe.throw("El parámetro unit_ids tiene formato JSON inválido.")
            else:
                candidate = [x.strip() for x in trimmed.split(",") if x.strip()]
        if isinstance(candidate, list):
            for item in candidate:
                uid = str(item or "").strip()
                if uid and uid not in parsed:
                    parsed.append(uid)

    if not parsed and fallback_unit_id and str(fallback_unit_id).strip():
        parsed = [str(fallback_unit_id).strip()]

    if not parsed:
        if len(units) == 1:
            parsed = [units[0]["unit_id"]]
        else:
            frappe.throw("Debes seleccionar al menos una unidad para asociar este comprobante.")

    for uid in parsed:
        if uid not in allowed_ids:
            frappe.throw(
                "Acceso denegado: una de las unidades seleccionadas no pertenece a tu cuenta activa.",
                frappe.PermissionError,
            )

    return parsed


@_whitelist_decorator()
def submit_payment_report(
    unit_id: str | None = None,
    unit_ids: Any = None,
    payment_date: str | None = None,
    payment_method: str | None = None,
    treasury_account: str | None = None,
    currency: str | None = None,
    amount_original: float | str | None = None,
    payment_type: str | None = None,
    reference_number: str = "",
    exchange_rate: float | str | None = None,
    target_notice: str = "",
    notes: str = "",
) -> dict[str, Any]:
    """Registra un comprobante de pago atómico (Borrador en BD -> subida MinIO -> Pendiente)."""
    import frappe

    owner_row, units = _resolve_active_owner_and_units()
    form = getattr(frappe.local, "form_dict", {}) or {}
    raw_unit_ids = unit_ids if unit_ids not in (None, "") else form.get("unit_ids")
    raw_unit_id = unit_id if unit_id not in (None, "") else form.get("unit_id")
    resolved_unit_ids = _parse_unit_ids_arg(raw_unit_ids, raw_unit_id, units)

    unit_code_map = {u["unit_id"]: u["unit_code"] for u in units}
    primary_unit_id = resolved_unit_ids[0]
    primary_unit_code = unit_code_map[primary_unit_id]
    target_units_payload = [
        {"unit_id": uid, "unit_code": unit_code_map[uid]} for uid in resolved_unit_ids
    ]

    cleaned_notes = str(notes if notes not in (None, "") else (form.get("notes") or "")).strip()
    cleaned_notice = str(
        target_notice if target_notice not in (None, "") else (form.get("target_notice") or "")
    ).strip()

    if cleaned_notice:
        notice_row = frappe.db.get_value(
            "Condominium Notice",
            cleaned_notice,
            ["unit", "docstatus"],
            as_dict=True,
        )
        if not notice_row or notice_row["docstatus"] != 1 or notice_row["unit"] not in resolved_unit_ids:
            frappe.throw("El aviso sugerido no corresponde a ninguna de las unidades seleccionadas.")

    req = getattr(frappe.local, "request", None)
    uploaded_file = req.files.get("file") if (req and getattr(req, "files", None)) else None
    if uploaded_file is None:
        frappe.throw("Debes adjuntar el archivo de comprobante (imagen o PDF) en el campo 'file'.")

    raw_bytes = uploaded_file.read()
    filename = getattr(uploaded_file, "filename", "") or ""
    try:
        validated_file = detect_and_validate_attachment(raw_bytes, filename)
        receipt_sha256 = compute_receipt_sha256(raw_bytes)
        object_key = build_tenant_object_key(
            frappe.local.site,
            "payments",
            validated_file.extension,
            period_or_date=payment_date or None,
            owner_scope=owner_row["name"],
        )
    except ValueError as exc:
        frappe.throw(str(exc))

    # Anti-duplicado global por huella SHA-256 (bloquea también reenvío del mismo capture entre copropietarios)
    existing_same = frappe.get_all(
        "Owner Payment Report",
        filters={
            "receipt_sha256": receipt_sha256,
            "status": ["in", ["Borrador", "Pendiente", "Aprobado"]],
        },
        fields=["name", "status", "approved_payment", "condominium_owner"],
        limit=5,
        ignore_permissions=True,
    )
    for dup in existing_same:
        if dup.get("status") == "Aprobado":
            pay_ref = f" (pago {dup['approved_payment']})" if dup.get("approved_payment") else ""
            frappe.throw(
                f"Este comprobante idéntico ya fue aprobado y contabilizado anteriormente{pay_ref}."
            )
        if dup.get("status") in ("Pendiente", "Borrador"):
            frappe.throw(
                "Este comprobante idéntico ya fue enviado y se encuentra pendiente de validación."
            )

    has_financial = bool(
        (treasury_account or "").strip()
        or (amount_original not in (None, "", 0, "0"))
        or (payment_method or "").strip()
    )

    acc_name = ""
    resolved_rate = exchange_rate
    if has_financial:
        acc = frappe.db.get_value(
            "Treasury Account",
            treasury_account,
            ["name", "account_name", "currency", "status", "accepts_owner_payments"],
            as_dict=True,
        )
        if not acc or acc["status"] != "Activa" or not int(acc.get("accepts_owner_payments") or 0):
            frappe.throw(
                "La cuenta destino seleccionada no está habilitada para recibir pagos de propietarios."
            )
        acc_name = acc["account_name"]

        from condominium_management.condominium_management.doctype.exchange_rate_snapshot.exchange_rate_snapshot import (
            get_latest_exchange_rate,
        )

        if (currency or "").strip().upper() == "VES" and not resolved_rate:
            latest = get_latest_exchange_rate(payment_date)
            if latest:
                resolved_rate = latest["rate"]

        try:
            validate_owner_payment_report_input(
                payment_type=payment_type or "Pago Total",
                payment_date=payment_date,
                payment_method=payment_method,
                currency=currency,
                account_currency=acc["currency"],
                amount_original=amount_original,
                exchange_rate=resolved_rate,
                reference_number=reference_number,
                receipt_s3_key=object_key,
            )
        except ValueError as exc:
            frappe.throw(str(exc))
    else:
        try:
            validate_owner_receipt_submission(
                unit_ids=resolved_unit_ids,
                receipt_s3_key=object_key,
                target_notice=cleaned_notice,
                notes=cleaned_notes,
            )
        except ValueError as exc:
            frappe.throw(str(exc))

    # Flujo seguro en 1 petición:
    # 1) Reservar Borrador en BD con receipt_s3_key + receipt_sha256 y confirmar (commit)
    # 2) Subir binario a MinIO
    # 3) Promover Borrador -> Pendiente y confirmar (commit)
    # Ante cualquier error en (2) o (3), limpiar MinIO y eliminar el Borrador.
    storage = _storage_from_site_settings()
    prev_user = frappe.session.user
    draft_name: str | None = None
    uploaded_to_storage = False
    try:
        frappe.set_user("Administrator")
        doc_payload: dict[str, Any] = {
            "doctype": "Owner Payment Report",
            "status": "Borrador",
            "unit": primary_unit_id,
            "unit_code_snapshot": primary_unit_code,
            "target_units_json": json.dumps(target_units_payload, ensure_ascii=False),
            "condominium_owner": owner_row["name"],
            "owner_name_snapshot": owner_row["full_name"],
            "submitted_by_cedula": owner_row["cedula"],
            "payment_type": (payment_type or "Pago Total") if has_financial else "Comprobante",
            "target_notice": cleaned_notice or None,
            "receipt_s3_key": object_key,
            "receipt_sha256": receipt_sha256,
            "owner_notes": cleaned_notes,
        }
        if has_financial:
            doc_payload.update(
                {
                    "payment_date": payment_date,
                    "payment_method": payment_method,
                    "treasury_account": treasury_account,
                    "currency": (currency or "").strip().upper(),
                    "amount_original": amount_original,
                    "exchange_rate": resolved_rate or 0,
                    "reference_number": (reference_number or "").strip(),
                }
            )
        doc = frappe.get_doc(doc_payload)
        doc.insert(ignore_permissions=True)
        draft_name = doc.name
        frappe.db.commit()

        storage.upload_bytes(
            object_key=object_key,
            payload=raw_bytes,
            content_type=validated_file.content_type,
            bucket_kind="files",
        )
        uploaded_to_storage = True

        doc.status = "Pendiente"
        doc.save(ignore_permissions=True)
        frappe.db.commit()
    except Exception:
        try:
            frappe.db.rollback()
        except Exception:
            pass
        if uploaded_to_storage:
            try:
                storage.delete_object(object_key, bucket_kind="files")
            except Exception:
                pass
        if draft_name and frappe.db.exists("Owner Payment Report", draft_name):
            try:
                frappe.delete_doc("Owner Payment Report", draft_name, ignore_permissions=True, force=True)
                frappe.db.commit()
            except Exception:
                pass
        raise
    finally:
        frappe.set_user(prev_user)

    return {
        "report_id": doc.name,
        "status": doc.status,
        "is_receipt_only": not has_financial,
        "unit_id": doc.unit,
        "unit_code": ", ".join(u["unit_code"] for u in target_units_payload),
        "target_units": target_units_payload,
        "payment_type": doc.payment_type or "Comprobante",
        "payment_date": str(doc.payment_date or ""),
        "payment_method": doc.payment_method or "",
        "treasury_account": doc.treasury_account or "",
        "treasury_account_name": acc_name,
        "currency": doc.currency or "",
        "amount_original": float(doc.amount_original or 0),
        "exchange_rate": float(doc.exchange_rate or 0),
        "amount_usd_estimated": float(doc.amount_usd_estimated or 0),
        "reference_number": doc.reference_number or "",
        "receipt_s3_key": doc.receipt_s3_key or "",
        "submitted_at": str(doc.submitted_at),
    }


def cleanup_abandoned_payment_report_drafts(max_age_minutes: int = 60) -> dict[str, int]:
    """Job de scheduler que purga borradores internos abandonados y su objeto asociado en MinIO."""
    from datetime import timedelta
    import frappe
    from frappe.utils import now_datetime

    cutoff = now_datetime() - timedelta(minutes=max(int(max_age_minutes or 60), 5))
    stale_drafts = frappe.get_all(
        "Owner Payment Report",
        filters={"status": "Borrador", "creation": ["<", cutoff]},
        fields=["name", "receipt_s3_key"],
        limit=200,
        ignore_permissions=True,
    )
    if not stale_drafts:
        return {"deleted_drafts": 0, "deleted_objects": 0}

    storage = _storage_from_site_settings()
    deleted_drafts = 0
    deleted_objects = 0

    for row in stale_drafts:
        draft_name = row["name"]
        s3_key = (row.get("receipt_s3_key") or "").strip()
        if s3_key:
            other_rep = frappe.db.exists(
                "Owner Payment Report",
                {"receipt_s3_key": s3_key, "name": ["!=", draft_name]},
            )
            other_pay = frappe.db.exists("Condominium Payment", {"receipt_s3_key": s3_key})
            if not other_rep and not other_pay:
                try:
                    storage.delete_object(s3_key, bucket_kind="files")
                    deleted_objects += 1
                except Exception:
                    pass
        try:
            frappe.delete_doc("Owner Payment Report", draft_name, ignore_permissions=True, force=True)
            deleted_drafts += 1
        except Exception:
            frappe.log_error(
                title=f"Error limpiando borrador abandonado {draft_name}",
                message=frappe.get_traceback(),
            )

    if deleted_drafts:
        frappe.db.commit()
    return {"deleted_drafts": deleted_drafts, "deleted_objects": deleted_objects}


@_whitelist_decorator()
def cancel_payment_report(report_id: str | None = None) -> dict[str, Any]:
    """Permite al propietario retirar/anular un comprobante propio mientras esté en estado Pendiente."""
    import frappe

    owner_row, units = _resolve_active_owner_and_units()
    allowed_ids = {u["unit_id"] for u in units}
    resolved_id = (report_id or frappe.form_dict.get("report_id") or "").strip()
    if not resolved_id or not frappe.db.exists("Owner Payment Report", resolved_id):
        frappe.throw("El reporte de pago solicitado no existe.", frappe.DoesNotExistError)

    rep = frappe.db.get_value(
        "Owner Payment Report",
        resolved_id,
        ["name", "status", "unit", "target_units_json", "submitted_by_cedula", "receipt_s3_key"],
        as_dict=True,
    )
    if not rep:
        frappe.throw("El reporte de pago solicitado no existe.", frappe.DoesNotExistError)

    covered = {rep["unit"]} | {
        tu["unit_id"] for tu in parse_target_units_json(rep.get("target_units_json"))
    }
    if not (covered & allowed_ids) or str(rep.get("submitted_by_cedula") or "").strip().upper() != str(
        owner_row["cedula"]
    ).strip().upper():
        frappe.throw(
            "Acceso denegado: solo puedes retirar comprobantes enviados por tu propia cuenta.",
            frappe.PermissionError,
        )

    if rep["status"] != "Pendiente":
        frappe.throw(
            f"Este comprobante ya no puede retirarse porque su estado actual es '{rep['status']}'."
        )

    prev_user = frappe.session.user
    try:
        frappe.set_user("Administrator")
        doc = frappe.get_doc("Owner Payment Report", resolved_id)
        doc.status = "Anulado"
        doc.save(ignore_permissions=True)
        frappe.db.commit()
    finally:
        frappe.set_user(prev_user)

    # Limpieza de archivo en MinIO si ningún otro documento lo referencia
    s3_key = (rep.get("receipt_s3_key") or "").strip()
    if s3_key:
        other_rep = frappe.db.exists(
            "Owner Payment Report",
            {"receipt_s3_key": s3_key, "name": ["!=", resolved_id]},
        )
        other_pay = frappe.db.exists("Condominium Payment", {"receipt_s3_key": s3_key})
        if not other_rep and not other_pay:
            try:
                _storage_from_site_settings().delete_object(s3_key, bucket_kind="files")
            except Exception:
                pass

    return {"report_id": resolved_id, "status": "Anulado"}


@_whitelist_decorator()
def update_owner_contact(
    phone: str | None = None,
    address: str | None = None,
) -> dict[str, Any]:
    """Permite al propietario autenticado actualizar teléfono y dirección (el correo es inmutable)."""
    import frappe

    owner_row, _, _ = _resolve_owner_for_portal(
        require_active_units=False, allow_historic_readonly=True
    )
    form = getattr(frappe.local, "form_dict", {}) or {}

    new_phone = phone if phone is not None else form.get("phone")
    new_address = address if address is not None else form.get("address")

    updates: dict[str, str] = {}
    try:
        if new_phone is not None:
            updates["phone"] = normalize_phone(str(new_phone), required=False)
        if new_address is not None:
            cleaned_addr = str(new_address).strip()
            if len(cleaned_addr) > 300:
                raise ValueError("La dirección no puede superar los 300 caracteres.")
            updates["address"] = cleaned_addr
    except ValueError as exc:
        frappe.throw(str(exc))

    if updates:
        prev_user = frappe.session.user
        try:
            frappe.set_user("Administrator")
            doc = frappe.get_doc("Condominium Owner", owner_row["name"])
            for field, val in updates.items():
                setattr(doc, field, val)
            doc.save(ignore_permissions=True)
            frappe.db.commit()
        finally:
            frappe.set_user(prev_user)

    refreshed = frappe.db.get_value(
        "Condominium Owner",
        owner_row["name"],
        ["name", "full_name", "cedula", "email", "phone", "address"],
        as_dict=True,
    )
    return {
        "id": refreshed["name"],
        "full_name": refreshed["full_name"],
        "cedula": refreshed["cedula"],
        "email": refreshed.get("email") or "",
        "phone": refreshed.get("phone") or "",
        "address": refreshed.get("address") or "",
    }


@_whitelist_decorator()
def apply_own_credit(unit_id: str | None = None) -> dict[str, Any]:
    """Aplica automáticamente el saldo a favor disponible de la unidad contra avisos abiertos (FIFO)."""
    import frappe
    from frappe.utils import nowdate

    owner_row, units = _resolve_active_owner_and_units()
    form = getattr(frappe.local, "form_dict", {}) or {}
    target_ids = _filter_allowed_unit_ids(units, unit_id or form.get("unit_id"))
    resolved_unit_id = target_ids[0]

    prev_user = frappe.session.user
    try:
        frappe.set_user("Administrator")
        # Bloqueo pesimista sobre la unidad para serializar doble clic o copropietarios simultáneos
        locked_rows = frappe.db.sql(
            "SELECT `name`, `unit_code`, `credit_balance_usd`, `current_balance_usd` "
            "FROM `tabCondominium Unit` WHERE `name` = %s FOR UPDATE",
            (resolved_unit_id,),
            as_dict=True,
        )
        if not locked_rows:
            frappe.throw("La unidad seleccionada no existe.", frappe.DoesNotExistError)
        unit_vals = locked_rows[0]

        avail_credit = quantize_money(to_decimal(unit_vals.get("credit_balance_usd") or 0))
        if avail_credit <= to_decimal(0):
            frappe.throw("Esta unidad no posee saldo a favor disponible para aplicar.")

        open_notices = frappe.get_all(
            "Condominium Notice",
            filters={
                "unit": resolved_unit_id,
                "docstatus": 1,
                "status": ["in", ["Emitido", "Parcial"]],
                "outstanding_usd": [">", 0],
            },
            fields=["outstanding_usd"],
            ignore_permissions=True,
        )
        open_debt = quantize_money(
            sum((to_decimal(n.get("outstanding_usd") or 0) for n in open_notices), to_decimal(0))
        )
        if open_debt <= to_decimal(0):
            frappe.throw("No tienes avisos de cobro pendientes en esta unidad para aplicar saldo a favor.")

        apply_amt = min(avail_credit, open_debt)

        pay = frappe.get_doc(
            {
                "doctype": "Condominium Payment",
                "unit": resolved_unit_id,
                "payment_date": str(nowdate()),
                "payment_method": "Saldo a Favor",
                "currency": "USD",
                "amount_original": float(apply_amt),
                "allocation_mode": "FIFO",
                "notes": f"Saldo a favor aplicado por propietario ({owner_row['cedula']})",
            }
        )
        pay.insert(ignore_permissions=True)
        pay.submit()
        frappe.db.commit()
    finally:
        frappe.set_user(prev_user)

    refreshed = frappe.db.get_value(
        "Condominium Unit",
        resolved_unit_id,
        ["credit_balance_usd", "current_balance_usd"],
        as_dict=True,
    )
    return {
        "payment_id": pay.name,
        "unit_id": resolved_unit_id,
        "unit_code": unit_vals.get("unit_code") or resolved_unit_id,
        "applied_usd": float(apply_amt),
        "remaining_credit_usd": float(quantize_money(refreshed.get("credit_balance_usd") or 0)),
        "remaining_debt_usd": float(quantize_money(refreshed.get("current_balance_usd") or 0)),
        "allocations": [
            {
                "notice": row.notice,
                "period_key": row.period_key,
                "allocated_usd": float(quantize_money(row.allocated_usd or 0)),
            }
            for row in pay.allocations
        ],
    }


@_whitelist_decorator()
def list_payment_history(
    unit_id: str | None = None,
    status: str | None = None,
    year: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Historial unificado paginado de reportes y pagos confirmados (activo o histórico acotado)."""
    import frappe

    owner_row, units, access_mode = _resolve_owner_for_portal(
        require_active_units=False, allow_historic_readonly=True
    )
    if not units:
        frappe.throw(
            "Tu cuenta no posee unidades activas ni históricas para consultar historial de pagos.",
            frappe.PermissionError,
        )
    is_historic_mode = access_mode in ("historic_only", "historic_and_custody")
    target_unit_ids = _filter_allowed_unit_ids(units, unit_id)
    target_unit_set = set(target_unit_ids)
    unit_code_map = {u["unit_id"]: u["unit_code"] for u in units}
    historic_windows_map = {u["unit_id"]: u.get("historic_windows") or [] for u in units}
    owner_cedula_upper = str(owner_row["cedula"] or "").strip().upper()

    raw_reports = _fetch_owner_payment_reports_for_units(target_unit_ids)
    reports = []
    for r in raw_reports:
        if is_historic_mode:
            if str(r.get("submitted_by_cedula") or "").strip().upper() != owner_cedula_upper:
                continue
        reports.append(r)

    raw_payments = frappe.get_all(
        "Condominium Payment",
        filters={"unit": ["in", target_unit_ids], "docstatus": 1},
        fields=[
            "name",
            "unit",
            "payment_date",
            "creation",
            "payment_method",
            "treasury_account",
            "currency",
            "amount_original",
            "exchange_rate",
            "amount_usd",
            "allocated_total_usd",
            "excess_credit_usd",
            "reference_number",
            "receipt_s3_key",
            "notes",
        ],
        order_by="payment_date desc, creation desc",
        limit=1000,
        ignore_permissions=True,
    )
    payments = []
    for p in raw_payments:
        if is_historic_mode:
            if not _matches_any_historic_window(
                str(p.get("payment_date") or ""), historic_windows_map.get(p["unit"], [])
            ):
                continue
        payments.append(p)

    allocations_by_payment: dict[str, list[dict[str, Any]]] = {}
    if payments:
        pay_names = [p["name"] for p in payments]
        alloc_rows = frappe.get_all(
            "Condominium Payment Allocation",
            filters={"parent": ["in", pay_names]},
            fields=["parent", "notice", "period_key", "allocated_usd"],
            order_by="idx asc",
            ignore_permissions=True,
        )
        for row in alloc_rows:
            allocations_by_payment.setdefault(row["parent"], []).append(row)

    account_ids = {
        str(x.get("treasury_account"))
        for x in [*reports, *payments]
        if x.get("treasury_account")
    }
    account_name_map: dict[str, str] = {}
    if account_ids:
        acc_rows = frappe.get_all(
            "Treasury Account",
            filters={"name": ["in", list(account_ids)]},
            fields=["name", "account_name"],
            ignore_permissions=True,
        )
        account_name_map = {r["name"]: r["account_name"] for r in acc_rows}

    items = build_unified_payment_history(
        reports=reports,
        confirmed_payments=payments,
        allocations_by_payment=allocations_by_payment,
        unit_code_map=unit_code_map,
        account_name_map=account_name_map,
        current_owner_cedula=owner_row["cedula"],
        target_unit_ids=target_unit_set,
    )

    cleaned_status = (status or "").strip()
    cleaned_year = (year or "").strip()
    if cleaned_status and cleaned_status != "Todos":
        items = [e for e in items if e["status"] == cleaned_status]
    if cleaned_year:
        items = [e for e in items if str(e.get("payment_date") or "").startswith(cleaned_year)]

    total_count = len(items)
    res_offset = max(int(offset or 0), 0)
    res_limit = min(max(int(limit or 50), 1), 200)
    paged = items[res_offset : res_offset + res_limit]
    return {
        "items": paged,
        "total_count": total_count,
        "has_more": (res_offset + len(paged)) < total_count,
    }


@_whitelist_decorator()
def download_payment_receipt(s3_key: str | None = None, download: int = 0) -> Any:
    """Descarga un comprobante de pago verificando titularidad activa o ventana histórica."""
    import frappe
    from werkzeug.wrappers import Response

    owner_row, units, access_mode = _resolve_owner_for_portal(
        require_active_units=False, allow_historic_readonly=True
    )
    if not units:
        frappe.throw(
            "Tu cuenta no posee unidades activas ni históricas para descargar comprobantes de pago.",
            frappe.PermissionError,
        )
    allowed_ids = [u["unit_id"] for u in units]
    allowed_set = set(allowed_ids)
    historic_windows_map = {u["unit_id"]: u.get("historic_windows") or [] for u in units}
    owner_cedula_upper = str(owner_row["cedula"] or "").strip().upper()

    key_arg = (s3_key or frappe.form_dict.get("s3_key") or "").strip()
    try:
        validated_key = validate_tenant_object_key(frappe.local.site, key_arg)
    except ValueError as exc:
        frappe.throw(str(exc), frappe.PermissionError)

    matching_reports = frappe.get_all(
        "Owner Payment Report",
        filters={"receipt_s3_key": validated_key, "status": ["!=", "Borrador"]},
        fields=["name", "unit", "target_units_json", "submitted_by_cedula"],
        ignore_permissions=True,
    )
    owned_by_report = any(
        (
            r.get("unit") in allowed_set
            or any(tu["unit_id"] in allowed_set for tu in parse_target_units_json(r.get("target_units_json")))
        )
        and (
            access_mode == "full"
            or str(r.get("submitted_by_cedula") or "").strip().upper() == owner_cedula_upper
        )
        for r in matching_reports
    )
    matching_payments = frappe.get_all(
        "Condominium Payment",
        filters={"unit": ["in", allowed_ids], "docstatus": 1, "receipt_s3_key": validated_key},
        fields=["name", "unit", "payment_date"],
        ignore_permissions=True,
    )
    owned_by_payment = any(
        access_mode == "full"
        or _matches_any_historic_window(
            str(p.get("payment_date") or ""), historic_windows_map.get(p["unit"], [])
        )
        for p in matching_payments
    )
    if not owned_by_report and not owned_by_payment:
        frappe.throw(
            "Acceso denegado: este comprobante no corresponde a tus pagos ni reportes.",
            frappe.PermissionError,
        )

    storage = _storage_from_site_settings()
    try:
        payload, content_type = storage.get_object_bytes(validated_key, bucket_kind="files")
    except FileNotFoundError as exc:
        frappe.throw(str(exc), frappe.DoesNotExistError)

    try:
        checked = detect_and_validate_attachment(payload)
        safe_content_type = checked.content_type
    except ValueError:
        safe_content_type = content_type or "application/octet-stream"

    filename = infer_download_filename(validated_key)
    disposition = "attachment" if int(download or 0) else "inline"

    resp = Response(payload, status=200, mimetype=safe_content_type)
    resp.headers["Content-Disposition"] = f'{disposition}; filename="{filename}"'
    resp.headers["Cache-Control"] = "private, max-age=300"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


# ---------------------------------------------------------------------------
# Tesorería en Custodia (solo lectura para propietarios custodios)
# ---------------------------------------------------------------------------


@_whitelist_decorator()
def list_custody_accounts() -> dict[str, Any]:
    """Lista todas las cuentas de tesorería (Activas e Inactivas) asignadas al propietario autenticado."""
    import frappe

    owner_row, _, _ = _resolve_owner_for_portal(require_active_units=False)
    rows = frappe.get_all(
        "Treasury Account",
        filters={"custodian_owner": owner_row["name"]},
        fields=[
            "name",
            "account_name",
            "account_type",
            "currency",
            "status",
            "current_balance",
            "fund",
            "notes",
        ],
        order_by="status asc, currency asc, account_name asc",
        ignore_permissions=True,
    )

    fund_ids = sorted({str(r["fund"]) for r in rows if r.get("fund")})
    fund_names: dict[str, str] = {}
    if fund_ids:
        for f in frappe.get_all(
            "Condominium Fund",
            filters={"name": ["in", fund_ids]},
            fields=["name", "fund_name"],
            ignore_permissions=True,
        ):
            fund_names[f["name"]] = str(f.get("fund_name") or "")

    items: list[dict[str, Any]] = []
    for r in rows:
        last_mov = frappe.get_all(
            "Treasury Movement",
            filters={"docstatus": 1},
            or_filters={"source_account": r["name"], "destination_account": r["name"]},
            fields=["movement_date"],
            order_by="movement_date desc, creation desc",
            limit=1,
            ignore_permissions=True,
        )
        items.append(
            {
                "account_id": r["name"],
                "account_name": str(r.get("account_name") or ""),
                "account_type": str(r.get("account_type") or ""),
                "currency": str(r.get("currency") or "USD"),
                "status": str(r.get("status") or "Activa"),
                "current_balance": float(quantize_money(r.get("current_balance") or 0)),
                "fund_name": fund_names.get(str(r.get("fund") or ""), ""),
                "notes": str(r.get("notes") or ""),
                "last_movement_date": str(last_mov[0]["movement_date"]) if last_mov else None,
            }
        )

    return {"items": items}


@_whitelist_decorator()
def get_custody_ledger(account_id: str | None = None, limit: int = 200) -> dict[str, Any]:
    """Devuelve el historial con saldo corrido de una cuenta en custodia asignada al propietario."""
    import frappe

    owner_row, _, _ = _resolve_owner_for_portal(require_active_units=False)
    resolved_id = (account_id or frappe.form_dict.get("account_id") or "").strip()
    if not resolved_id:
        frappe.throw("Debe indicar el identificador de la cuenta en custodia (account_id).")

    acc = frappe.db.get_value(
        "Treasury Account",
        resolved_id,
        ["name", "account_name", "account_type", "currency", "status", "current_balance", "fund", "notes", "custodian_owner"],
        as_dict=True,
    )
    if not acc or str(acc.get("custodian_owner") or "") != owner_row["name"]:
        frappe.throw(
            "Acceso denegado: esta cuenta de tesorería no está asignada a tu custodia.",
            frappe.PermissionError,
        )

    movements = frappe.get_all(
        "Treasury Movement",
        filters={"docstatus": 1},
        or_filters={"source_account": acc["name"], "destination_account": acc["name"]},
        fields=[
            "name",
            "creation",
            "movement_date",
            "movement_type",
            "source_account",
            "source_currency",
            "source_amount",
            "bank_fee_amount",
            "destination_account",
            "destination_currency",
            "destination_amount",
            "exchange_rate",
            "reference_doctype",
            "reference_name",
            "reference_number",
            "receipt_s3_key",
            "notes",
        ],
        order_by="movement_date asc, creation asc",
        ignore_permissions=True,
    )

    counterparty_ids = sorted(
        {
            str(cid)
            for m in movements
            for cid in (m.get("source_account"), m.get("destination_account"))
            if cid and str(cid) != acc["name"]
        }
    )
    account_name_map: dict[str, str] = {}
    if counterparty_ids:
        for row in frappe.get_all(
            "Treasury Account",
            filters={"name": ["in", counterparty_ids]},
            fields=["name", "account_name"],
            ignore_permissions=True,
        ):
            account_name_map[row["name"]] = str(row.get("account_name") or row["name"])

    expense_ids = sorted(
        {
            str(m["reference_name"])
            for m in movements
            if m.get("reference_doctype") == "Condominium Expense" and m.get("reference_name")
        }
    )
    expense_map: dict[str, dict[str, Any]] = {}
    if expense_ids:
        for exp in frappe.get_all(
            "Condominium Expense",
            filters={"name": ["in", expense_ids]},
            fields=["name", "supplier_name", "description", "invoice_number", "receipt_s3_key"],
            ignore_permissions=True,
        ):
            expense_map[exp["name"]] = exp

    fund_name = ""
    if acc.get("fund"):
        fund_name = str(frappe.db.get_value("Condominium Fund", acc["fund"], "fund_name") or "")

    ledger = build_custody_account_ledger(
        account_id=acc["name"],
        currency=str(acc.get("currency") or "USD"),
        movements=movements,
        account_name_map=account_name_map,
        expense_map=expense_map,
        limit=int(limit or 200),
    )

    return {
        "account": {
            "account_id": acc["name"],
            "account_name": str(acc.get("account_name") or ""),
            "account_type": str(acc.get("account_type") or ""),
            "currency": str(acc.get("currency") or "USD"),
            "status": str(acc.get("status") or "Activa"),
            "current_balance": float(quantize_money(acc.get("current_balance") or 0)),
            "fund_name": fund_name,
            "notes": str(acc.get("notes") or ""),
        },
        **ledger,
    }


@_whitelist_decorator()
def download_custody_receipt(s3_key: str | None = None, download: int = 0) -> Any:
    """Descarga un comprobante de un movimiento de custodia perteneciente al propietario autenticado."""
    import frappe
    from werkzeug.wrappers import Response

    owner_row, _, _ = _resolve_owner_for_portal(require_active_units=False)
    key_arg = (s3_key or frappe.form_dict.get("s3_key") or "").strip()
    try:
        validated_key = validate_tenant_object_key(frappe.local.site, key_arg)
    except ValueError as exc:
        frappe.throw(str(exc), frappe.PermissionError)

    custody_account_ids = frappe.get_all(
        "Treasury Account",
        filters={"custodian_owner": owner_row["name"]},
        pluck="name",
        ignore_permissions=True,
    )
    if not custody_account_ids:
        frappe.throw(
            "Acceso denegado: no posees cuentas de tesorería en custodia.",
            frappe.PermissionError,
        )

    direct_match = frappe.get_all(
        "Treasury Movement",
        filters={"docstatus": 1, "receipt_s3_key": validated_key},
        or_filters={
            "source_account": ["in", custody_account_ids],
            "destination_account": ["in", custody_account_ids],
        },
        pluck="name",
        limit=1,
        ignore_permissions=True,
    )

    expense_match = False
    if not direct_match:
        linked_expenses = frappe.get_all(
            "Condominium Expense",
            filters={"docstatus": 1, "receipt_s3_key": validated_key},
            pluck="name",
            limit=10,
            ignore_permissions=True,
        )
        if linked_expenses:
            tm_exp = frappe.get_all(
                "Treasury Movement",
                filters={
                    "docstatus": 1,
                    "reference_doctype": "Condominium Expense",
                    "reference_name": ["in", linked_expenses],
                    "source_account": ["in", custody_account_ids],
                },
                pluck="name",
                limit=1,
                ignore_permissions=True,
            )
            expense_match = bool(tm_exp)

    if not direct_match and not expense_match:
        frappe.throw(
            "Acceso denegado: este comprobante no corresponde a tus movimientos en custodia.",
            frappe.PermissionError,
        )

    storage = _storage_from_site_settings()
    try:
        payload, content_type = storage.get_object_bytes(validated_key, bucket_kind="files")
    except FileNotFoundError as exc:
        frappe.throw(str(exc), frappe.DoesNotExistError)

    try:
        checked = detect_and_validate_attachment(payload)
        safe_content_type = checked.content_type
    except ValueError:
        safe_content_type = content_type or "application/octet-stream"

    filename = infer_download_filename(validated_key)
    disposition = "attachment" if int(download or 0) else "inline"

    resp = Response(payload, status=200, mimetype=safe_content_type)
    resp.headers["Content-Disposition"] = f'{disposition}; filename="{filename}"'
    resp.headers["Cache-Control"] = "private, max-age=300"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp
