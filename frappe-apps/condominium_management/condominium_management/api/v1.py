"""Fachada API REST interna versionada v1 para Condominium Management.

Nota: En esta fase utiliza la autenticación estándar de Frappe (sin capa APISIX,
sin endpoints de propietarios ni matriz de roles RF-09 todavía).
"""

from __future__ import annotations

import base64
import json
from typing import Any

import frappe
from frappe.utils import nowdate

from condominium_management import __version__
from condominium_management.condominium_management.doctype.condominium_payment.condominium_payment import (
    _fetch_open_notices,
)
from condominium_management.condominium_management.doctype.condominium_payroll_run.condominium_payroll_run import (
    compute_payroll_run_preview_for_site,
    resolve_payroll_fund,
)
from condominium_management.condominium_management.doctype.condominium_owner.condominium_owner import (
    check_owner_deletable,
)
from condominium_management.condominium_management.doctype.condominium_settings.condominium_settings import (
    get_lottt_params_from_settings,
)
from condominium_management.condominium_management.doctype.condominium_unit.condominium_unit import (
    check_unit_deletable,
    compute_dynamic_aliquots_for_active_units,
)
from condominium_management.condominium_management.doctype.exchange_rate_snapshot.exchange_rate_snapshot import (
    get_latest_exchange_rate,
)
from condominium_management.condominium_management.doctype.labor_liability_movement.labor_liability_movement import (
    _get_fund_cash_usd,
)
from condominium_management.condominium_management.doctype.monthly_settlement.monthly_settlement import (
    compute_settlement_preview_for_site,
)
from condominium_management.condominium_management.doctype.payroll_concept.payroll_concept import (
    seed_default_venezuelan_concepts,
)
from condominium_management.condominium_management.doctype.unit_ownership.unit_ownership import (
    format_owners_label,
    get_active_owners_map,
)
from condominium_management.services.aliquot import calculate_aliquots_by_area, validate_aliquot_sum
from condominium_management.services.collections import (
    ManualAllocationInput,
    StatementNoticeInput,
    StatementPaymentInput,
    allocate_payment_to_notices,
    build_delinquency_summary,
    build_unit_statement,
)
from condominium_management.services.exchange_rate_sync import (
    is_auto_sync_bcv_enabled,
    resolve_bcv_api_url,
    sync_bcv_rate_for_current_site,
)
from condominium_management.services.exporters import (
    export_rows_to_csv,
    export_sheets_to_xlsx,
    report_to_workbook_sheets,
)
from condominium_management.services.labor_liability import calculate_final_settlement
from condominium_management.services.money import ZERO, quantize_money, to_decimal
from condominium_management.services.opening_import import validate_opening_payload
from condominium_management.services.refs import (
    get_account_name_map,
    get_fund_name_map,
    get_unit_code_map,
    get_worker_code_map,
    resolve_account_id,
    resolve_fund_id,
    resolve_unit_id,
    resolve_worker_id,
)
from condominium_management.services.reports import (
    ReportExpenseInput,
    ReportFundInput,
    ReportNoticeSummaryInput,
    ReportTreasuryAccountInput,
    ReportTreasuryMovementInput,
    ReportWorkerLiabilityInput,
    build_assembly_financial_package,
    build_expenses_by_category_report,
    build_funds_reconciliation_report,
    build_income_vs_expense_report,
    build_labor_liability_report,
)
from condominium_management.services.storage import MinioConfig, MinioStorageService


def _storage_from_site_settings() -> MinioStorageService:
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


@frappe.whitelist()
def health() -> dict[str, Any]:
    storage = _storage_from_site_settings()
    return {
        "app": "condominium_management",
        "version": __version__,
        "site": frappe.local.site,
        "status": "ok",
        "minio": storage.check_health(),
    }


@frappe.whitelist()
def get_session_context() -> dict[str, Any]:
    """Devuelve contexto del usuario autenticado y parámetros básicos del condominio para el panel."""
    settings = frappe.get_single("Condominium Settings")
    latest_rate = get_latest_exchange_rate(nowdate())
    user_email = frappe.session.user
    full_name = frappe.db.get_value("User", user_email, "full_name") or user_email
    return {
        "user": user_email,
        "full_name": full_name,
        "site": frappe.local.site,
        "app_version": __version__,
        "condominium": {
            "condominium_name": settings.condominium_name or frappe.local.site,
            "rif": settings.rif or "",
            "base_currency": settings.base_currency or "USD",
            "secondary_currency": settings.secondary_currency or "VES",
            "reserve_fund_percent": settings.reserve_fund_percent,
            "cutoff_day": settings.cutoff_day,
            "due_days": settings.due_days,
        },
        "latest_exchange_rate": latest_rate,
    }


@frappe.whitelist()
def list_owners(status: str | None = None, search: str | None = None) -> dict[str, Any]:
    """Lista propietarios registrados independientemente junto con sus unidades activas."""
    filters: dict[str, Any] = {}
    if status:
        filters["status"] = status

    items = frappe.get_all(
        "Condominium Owner",
        filters=filters,
        fields=[
            "name",
            "full_name",
            "cedula",
            "email",
            "phone",
            "address",
            "status",
            "erpnext_customer",
            "notes",
        ],
        order_by="full_name asc",
    )

    if search and search.strip():
        needle = search.strip().lower()
        items = [
            o
            for o in items
            if needle in (o.get("full_name") or "").lower()
            or needle in (o.get("cedula") or "").lower()
            or needle in (o.get("email") or "").lower()
            or needle in (o.get("phone") or "").lower()
        ]

    owner_ids = [o["name"] for o in items]
    units_by_owner: dict[str, list[dict[str, Any]]] = {}
    if owner_ids:
        links = frappe.get_all(
            "Unit Ownership",
            filters={"condominium_owner": ["in", owner_ids], "status": "Activo"},
            fields=[
                "name",
                "unit",
                "condominium_owner",
                "ownership_percent",
                "is_primary",
                "start_date",
            ],
            order_by="unit asc",
        )
        unit_codes = sorted({l["unit"] for l in links if l.get("unit")})
        unit_meta: dict[str, dict[str, Any]] = {}
        if unit_codes:
            for u in frappe.get_all(
                "Condominium Unit",
                filters={"name": ["in", unit_codes]},
                fields=["name", "unit_code", "tower_block", "area_m2", "status"],
            ):
                unit_meta[u["name"]] = u

        for l in links:
            um = unit_meta.get(l["unit"], {})
            units_by_owner.setdefault(l["condominium_owner"], []).append(
                {
                    "ownership_name": l["name"],
                    "unit_id": l["unit"],
                    "unit_code": um.get("unit_code") or l["unit"],
                    "tower_block": um.get("tower_block") or "",
                    "area_m2": float(um.get("area_m2") or 0),
                    "unit_status": um.get("status") or "",
                    "ownership_percent": float(l.get("ownership_percent") or 0),
                    "is_primary": int(l.get("is_primary") or 0),
                    "start_date": str(l["start_date"]) if l.get("start_date") else "",
                }
            )

    for o in items:
        o["units"] = units_by_owner.get(o["name"], [])

    return {"items": items}


@frappe.whitelist()
def create_owner(
    full_name: str,
    cedula: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    address: str | None = None,
    notes: str | None = None,
    erpnext_customer: str | None = None,
    status: str = "Activo",
) -> dict[str, Any]:
    doc = frappe.get_doc(
        {
            "doctype": "Condominium Owner",
            "full_name": full_name,
            "cedula": cedula or None,
            "email": email or "",
            "phone": phone or "",
            "address": address or "",
            "notes": notes or "",
            "erpnext_customer": erpnext_customer or None,
            "status": status,
        }
    )
    doc.insert()
    return doc.as_dict()


def _resolve_arg(value: str | None, arg_name: str) -> str:
    """Obtiene un identificador desde el argumento directo o desde query string (REST PUT/DELETE con body JSON)."""
    if value is not None and str(value).strip():
        return str(value).strip()
    req = getattr(frappe.local, "request", None)
    if req and getattr(req, "args", None):
        from_qs = req.args.get(arg_name)
        if from_qs and str(from_qs).strip():
            return str(from_qs).strip()
    return ""


@frappe.whitelist()
def update_owner(owner_id: str | None = None, **kwargs: Any) -> dict[str, Any]:
    cleaned_id = _resolve_arg(owner_id, "owner_id")
    if not cleaned_id or not frappe.db.exists("Condominium Owner", cleaned_id):
        frappe.throw(f"No se encontró el propietario '{cleaned_id}'.", frappe.DoesNotExistError)
    allowed = {"full_name", "cedula", "email", "phone", "address", "notes", "erpnext_customer", "status"}
    doc = frappe.get_doc("Condominium Owner", cleaned_id)
    for field, value in kwargs.items():
        if field in allowed:
            setattr(doc, field, value)
    doc.save()
    return doc.as_dict()


@frappe.whitelist()
def get_owner(owner_id: str | None = None) -> dict[str, Any]:
    """Devuelve el detalle completo de un propietario, sus unidades (activas e históricas) y estado de borrado."""
    cleaned_id = _resolve_arg(owner_id, "owner_id")
    if not cleaned_id or not frappe.db.exists("Condominium Owner", cleaned_id):
        frappe.throw(f"No se encontró el propietario '{cleaned_id}'.", frappe.DoesNotExistError)

    doc = frappe.get_doc("Condominium Owner", cleaned_id)
    links = frappe.get_all(
        "Unit Ownership",
        filters={"condominium_owner": cleaned_id},
        fields=[
            "name",
            "unit",
            "status",
            "ownership_percent",
            "is_primary",
            "start_date",
            "end_date",
            "cutoff_balance_usd",
            "cutoff_balance_ves",
            "cutoff_credit_usd",
            "notes",
        ],
        order_by="status asc, is_primary desc, start_date desc, creation desc",
    )

    unit_codes = sorted({l["unit"] for l in links if l.get("unit")})
    unit_meta: dict[str, dict[str, Any]] = {}
    if unit_codes:
        for u in frappe.get_all(
            "Condominium Unit",
            filters={"name": ["in", unit_codes]},
            fields=["name", "unit_code", "tower_block", "floor", "area_m2", "status", "current_balance_usd"],
        ):
            unit_meta[u["name"]] = u

    active_units: list[dict[str, Any]] = []
    historic_units: list[dict[str, Any]] = []
    for l in links:
        um = unit_meta.get(l["unit"], {})
        entry = {
            "ownership_name": l["name"],
            "unit_id": l["unit"],
            "unit_code": um.get("unit_code") or l["unit"],
            "tower_block": um.get("tower_block") or "",
            "floor": um.get("floor") or "",
            "area_m2": float(um.get("area_m2") or 0),
            "unit_status": um.get("status") or "",
            "current_balance_usd": float(um.get("current_balance_usd") or 0),
            "status": l["status"],
            "ownership_percent": float(l.get("ownership_percent") or 0),
            "is_primary": int(l.get("is_primary") or 0),
            "start_date": str(l["start_date"]) if l.get("start_date") else "",
            "end_date": str(l["end_date"]) if l.get("end_date") else "",
            "cutoff_balance_usd": float(l.get("cutoff_balance_usd") or 0),
            "cutoff_balance_ves": float(l.get("cutoff_balance_ves") or 0),
            "cutoff_credit_usd": float(l.get("cutoff_credit_usd") or 0),
            "notes": l.get("notes") or "",
        }
        if l["status"] == "Activo":
            active_units.append(entry)
        else:
            historic_units.append(entry)

    del_check = check_owner_deletable(cleaned_id)
    result = doc.as_dict()
    result["units"] = active_units
    result["active_units"] = active_units
    result["historic_units"] = historic_units
    result["can_delete"] = del_check["can_delete"]
    result["delete_block_reason"] = del_check["reason"]
    return result


@frappe.whitelist()
def delete_owner(owner_id: str | None = None) -> dict[str, Any]:
    """Elimina físicamente un propietario solo si no posee vínculos activos ni históricos."""
    cleaned_id = _resolve_arg(owner_id, "owner_id")
    if not cleaned_id or not frappe.db.exists("Condominium Owner", cleaned_id):
        frappe.throw(f"No se encontró el propietario '{cleaned_id}'.", frappe.DoesNotExistError)

    del_check = check_owner_deletable(cleaned_id)
    if not del_check["can_delete"]:
        frappe.throw(del_check["reason"])

    frappe.delete_doc("Condominium Owner", cleaned_id)
    return {"deleted": True, "owner_id": cleaned_id}


@frappe.whitelist()
def create_unit(
    unit_code: str,
    area_m2: float | str,
    tower_block: str | None = None,
    floor: str | None = None,
    status: str = "Activa",
    owners: Any = None,
) -> dict[str, Any]:
    """Registra una unidad guardando únicamente m² y opcionalmente vincula propietarios existentes vía Unit Ownership."""
    doc = frappe.get_doc(
        {
            "doctype": "Condominium Unit",
            "unit_code": unit_code.strip().upper(),
            "tower_block": tower_block or "",
            "floor": floor or "",
            "area_m2": area_m2,
            "status": status,
        }
    )
    doc.insert()

    if owners is not None and owners != "":
        parsed_owners = _parse_json_arg(owners)
        if isinstance(parsed_owners, list) and parsed_owners:
            count = len(parsed_owners)
            default_pct = quantize_money(to_decimal(100) / to_decimal(count))
            for idx, item in enumerate(parsed_owners):
                if isinstance(item, str):
                    owner_id = item.strip()
                    raw_pct = None
                    is_primary = 1 if idx == 0 else 0
                    start_date = nowdate()
                    notes = ""
                else:
                    owner_id = (item.get("owner_id") or item.get("condominium_owner") or "").strip()
                    raw_pct = item.get("ownership_percent")
                    is_primary = int(item.get("is_primary", 1 if idx == 0 else 0))
                    start_date = item.get("start_date") or nowdate()
                    notes = item.get("notes") or ""

                if not owner_id:
                    continue
                if raw_pct in (None, ""):
                    if idx == count - 1 and count > 1:
                        pct = quantize_money(to_decimal(100) - default_pct * to_decimal(count - 1))
                    else:
                        pct = default_pct
                else:
                    pct = quantize_money(to_decimal(raw_pct, "ownership_percent"))

                frappe.get_doc(
                    {
                        "doctype": "Unit Ownership",
                        "unit": doc.name,
                        "condominium_owner": owner_id,
                        "status": "Activo",
                        "ownership_percent": float(pct),
                        "is_primary": is_primary,
                        "start_date": start_date,
                        "notes": notes,
                    }
                ).insert()

    aliquots, _ = compute_dynamic_aliquots_for_active_units()
    active_owners = get_active_owners_map([doc.name]).get(doc.name, [])
    result = doc.as_dict()
    result["aliquot_percent"] = float(aliquots.get(doc.name, ZERO))
    result["owners"] = active_owners
    result["owner_name"] = format_owners_label(active_owners)
    result["owner_cedula"] = active_owners[0]["cedula"] if active_owners else ""
    return result


@frappe.whitelist()
def update_unit(
    unit_id: str | None = None,
    unit_code: str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    ref = _resolve_arg(unit_id, "unit_id") or _resolve_arg(unit_code, "unit_code")
    resolved_id = resolve_unit_id(ref)
    allowed = {"unit_code", "tower_block", "floor", "area_m2", "status"}
    doc = frappe.get_doc("Condominium Unit", resolved_id)
    if unit_code is not None and _resolve_arg(unit_id, "unit_id"):
        doc.unit_code = unit_code
    for field, value in kwargs.items():
        if field in allowed:
            setattr(doc, field, value)
    doc.save()

    aliquots, _ = compute_dynamic_aliquots_for_active_units()
    active_owners = get_active_owners_map([doc.name]).get(doc.name, [])
    result = doc.as_dict()
    result["aliquot_percent"] = float(aliquots.get(doc.name, ZERO))
    result["owners"] = active_owners
    result["owner_name"] = format_owners_label(active_owners)
    result["owner_cedula"] = active_owners[0]["cedula"] if active_owners else ""
    return result


@frappe.whitelist()
def get_unit(
    unit_id: str | None = None,
    unit_code: str | None = None,
    as_of_date: str | None = None,
) -> dict[str, Any]:
    """Devuelve el detalle completo de una unidad por UUID (o código): inmueble, alícuota dinámica, titularidad N:M, estado de cuenta y borrado."""
    ref = _resolve_arg(unit_id, "unit_id") or _resolve_arg(unit_code, "unit_code")
    resolved_id = resolve_unit_id(ref)

    doc = frappe.get_doc("Condominium Unit", resolved_id)
    aliquots_map, total_area_m2 = compute_dynamic_aliquots_for_active_units()
    active_owners = get_active_owners_map([resolved_id]).get(resolved_id, [])
    ownership_records = list_unit_ownerships(unit_code=resolved_id)["items"]

    resolved_date = as_of_date or nowdate()
    latest_rate = get_latest_exchange_rate(resolved_date)
    rate_val = latest_rate["rate"] if latest_rate else None
    statement = _compute_unit_statement(
        {
            "name": doc.name,
            "unit_code": doc.unit_code,
            "owner_name": format_owners_label(active_owners),
            "credit_balance_usd": doc.credit_balance_usd,
        },
        resolved_date,
        rate_val,
    )
    del_check = check_unit_deletable(resolved_id)

    result = doc.as_dict()
    result["aliquot_percent"] = float(aliquots_map.get(doc.name, ZERO))
    result["total_area_m2"] = str(total_area_m2)
    result["active_units_count"] = len(aliquots_map)
    result["owners"] = active_owners
    result["owner_name"] = format_owners_label(active_owners)
    result["owner_cedula"] = active_owners[0]["cedula"] if active_owners else ""
    result["owner_email"] = active_owners[0]["email"] if active_owners else ""
    result["owner_phone"] = active_owners[0]["phone"] if active_owners else ""
    result["ownership_records"] = ownership_records
    result["statement"] = statement
    result["can_delete"] = del_check["can_delete"]
    result["delete_block_reason"] = del_check["reason"]
    result["active_links_count"] = del_check["active_links_count"]
    return result


@frappe.whitelist()
def delete_unit(unit_id: str | None = None, unit_code: str | None = None) -> dict[str, Any]:
    """Elimina físicamente una unidad sin historial financiero ni traspasos (removiendo vínculos activos de error si existen)."""
    ref = _resolve_arg(unit_id, "unit_id") or _resolve_arg(unit_code, "unit_code")
    resolved_id = resolve_unit_id(ref)
    unit_code_val = frappe.db.get_value("Condominium Unit", resolved_id, "unit_code") or ""

    del_check = check_unit_deletable(resolved_id)
    if not del_check["can_delete"]:
        frappe.throw(del_check["reason"])

    active_links = frappe.get_all(
        "Unit Ownership",
        filters={"unit": resolved_id, "status": "Activo"},
        pluck="name",
    )
    for link_name in active_links:
        frappe.delete_doc("Unit Ownership", link_name)

    frappe.delete_doc("Condominium Unit", resolved_id)
    return {
        "deleted": True,
        "unit_id": resolved_id,
        "unit_code": unit_code_val,
        "removed_active_links": len(active_links),
    }


@frappe.whitelist()
def list_unit_ownerships(
    unit_code: str | None = None,
    owner_id: str | None = None,
    status: str | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    """Lista vínculos N:M de Unit Ownership (activos e históricos)."""
    filters: dict[str, Any] = {}
    if unit_code:
        filters["unit"] = resolve_unit_id(unit_code)
    if owner_id:
        filters["condominium_owner"] = owner_id.strip()
    if status:
        filters["status"] = status

    rows = frappe.get_all(
        "Unit Ownership",
        filters=filters,
        fields=[
            "name",
            "unit",
            "condominium_owner",
            "owner_name_snapshot",
            "owner_cedula_snapshot",
            "status",
            "ownership_percent",
            "is_primary",
            "start_date",
            "end_date",
            "cutoff_balance_usd",
            "cutoff_balance_ves",
            "cutoff_credit_usd",
            "notes",
        ],
        order_by="status asc, is_primary desc, start_date desc, creation desc",
        limit=int(limit),
    )

    owner_ids = sorted({r["condominium_owner"] for r in rows if r.get("condominium_owner")})
    owner_map: dict[str, dict[str, Any]] = {}
    if owner_ids:
        for o in frappe.get_all(
            "Condominium Owner",
            filters={"name": ["in", owner_ids]},
            fields=["name", "full_name", "cedula", "email", "phone"],
        ):
            owner_map[o["name"]] = o
    unit_code_map = get_unit_code_map(r.get("unit") for r in rows)

    items: list[dict[str, Any]] = []
    for r in rows:
        od = owner_map.get(r["condominium_owner"], {})
        items.append(
            {
                "name": r["name"],
                "unit": r["unit"],
                "unit_id": r["unit"],
                "unit_code": unit_code_map.get(r["unit"], r["unit"]),
                "owner_id": r["condominium_owner"],
                "full_name": od.get("full_name") or r.get("owner_name_snapshot") or "",
                "cedula": od.get("cedula") or r.get("owner_cedula_snapshot") or "",
                "email": od.get("email") or "",
                "phone": od.get("phone") or "",
                "status": r["status"],
                "ownership_percent": float(r.get("ownership_percent") or 0),
                "is_primary": int(r.get("is_primary") or 0),
                "start_date": str(r["start_date"]) if r.get("start_date") else "",
                "end_date": str(r["end_date"]) if r.get("end_date") else "",
                "cutoff_balance_usd": float(r.get("cutoff_balance_usd") or 0),
                "cutoff_balance_ves": float(r.get("cutoff_balance_ves") or 0),
                "cutoff_credit_usd": float(r.get("cutoff_credit_usd") or 0),
                "notes": r.get("notes") or "",
            }
        )
    return {"items": items}


@frappe.whitelist()
def assign_unit_owner(
    unit_code: str,
    owner_id: str,
    ownership_percent: float | str = 100,
    is_primary: int = 0,
    start_date: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Vincula un propietario registrado a una unidad (soporta copropietarios)."""
    resolved_unit_id = resolve_unit_id(unit_code)
    doc = frappe.get_doc(
        {
            "doctype": "Unit Ownership",
            "unit": resolved_unit_id,
            "condominium_owner": owner_id.strip(),
            "status": "Activo",
            "ownership_percent": ownership_percent,
            "is_primary": int(is_primary),
            "start_date": start_date or nowdate(),
            "notes": notes or "",
        }
    )
    doc.insert()
    return doc.as_dict()


@frappe.whitelist()
def update_unit_ownership(
    ownership_name: str,
    ownership_percent: float | str | None = None,
    is_primary: int | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    doc = frappe.get_doc("Unit Ownership", ownership_name.strip())
    if ownership_percent is not None and ownership_percent != "":
        doc.ownership_percent = ownership_percent
    if is_primary is not None and is_primary != "":
        doc.is_primary = int(is_primary)
    if notes is not None:
        doc.notes = notes
    doc.save()
    return doc.as_dict()


@frappe.whitelist()
def remove_unit_owner(
    ownership_name: str,
    end_date: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Cierra un vínculo activo Unit Ownership pasándolo a Histórico con saldo LPH al corte."""
    doc = frappe.get_doc("Unit Ownership", ownership_name.strip())
    if doc.status == "Histórico":
        return doc.as_dict()
    doc.status = "Histórico"
    doc.end_date = end_date or nowdate()
    if notes:
        doc.notes = f"{doc.notes}\n{notes}".strip() if doc.notes else notes
    doc.save()
    return doc.as_dict()


@frappe.whitelist()
def list_ownership_history(unit_code: str | None = None, limit: int = 100) -> dict[str, Any]:
    filters: dict[str, Any] = {}
    if unit_code:
        filters["unit"] = resolve_unit_id(unit_code)
    items = frappe.get_all(
        "Ownership History",
        filters=filters,
        fields=[
            "name",
            "unit",
            "transfer_date",
            "previous_owner_name",
            "new_owner_name",
            "cutoff_balance_usd",
            "cutoff_balance_ves",
            "cutoff_credit_usd",
            "notes",
        ],
        order_by="transfer_date desc, creation desc",
        limit=int(limit),
    )
    unit_map = get_unit_code_map(r.get("unit") for r in items)
    for r in items:
        r["unit_code"] = unit_map.get(r["unit"], r["unit"])
    return {"items": items}


@frappe.whitelist()
def list_exchange_rates(limit: int = 30) -> dict[str, Any]:
    items = frappe.get_all(
        "Exchange Rate Snapshot",
        fields=["name", "rate_date", "from_currency", "to_currency", "rate", "source", "reference_note"],
        order_by="rate_date desc, creation desc",
        limit=int(limit),
    )
    for r in items:
        r["notes"] = r.get("reference_note") or ""
    return {"items": items}


@frappe.whitelist()
def create_exchange_rate(
    rate_date: str,
    rate: float | str,
    source: str = "BCV",
    notes: str | None = None,
) -> dict[str, Any]:
    doc = frappe.get_doc(
        {
            "doctype": "Exchange Rate Snapshot",
            "rate_date": rate_date,
            "from_currency": "USD",
            "to_currency": "VES",
            "rate": rate,
            "source": source,
            "reference_note": notes or "",
        }
    )
    doc.insert()
    return doc.as_dict()


@frappe.whitelist()
def sync_bcv_exchange_rate(force_refresh: int = 1) -> dict[str, Any]:
    """Dispara una sincronización inmediata de la tasa oficial BCV desde la API configurada."""
    try:
        return sync_bcv_rate_for_current_site(
            manual_trigger=True,
            force_refresh=bool(int(force_refresh)),
        )
    except Exception as exc:
        frappe.throw(str(exc))


@frappe.whitelist()
def create_fund(
    fund_name: str,
    fund_type: str = "Especial",
    is_default_reserve: int = 0,
    description: str | None = None,
) -> dict[str, Any]:
    doc = frappe.get_doc(
        {
            "doctype": "Condominium Fund",
            "fund_name": fund_name.strip(),
            "fund_type": fund_type,
            "is_default_reserve": int(is_default_reserve),
            "status": "Activo",
            "description": description or "",
        }
    )
    doc.insert()
    return doc.as_dict()


@frappe.whitelist()
def create_expense(
    period_key: str,
    expense_date: str,
    description: str,
    supplier_name: str,
    original_amount: float | str,
    original_currency: str = "USD",
    expense_type: str = "Común",
    category: str = "Mantenimiento",
    target_unit: str | None = None,
    invoice_number: str | None = None,
    exchange_rate: float | str | None = None,
    fund: str | None = None,
    notes: str | None = None,
    submit: int = 1,
) -> dict[str, Any]:
    doc = frappe.get_doc(
        {
            "doctype": "Condominium Expense",
            "period_key": period_key.strip(),
            "expense_date": expense_date,
            "expense_type": expense_type,
            "target_unit": resolve_unit_id(target_unit) if target_unit else None,
            "category": category or "Otros",
            "description": description,
            "supplier_name": supplier_name,
            "invoice_number": invoice_number or "",
            "original_currency": original_currency,
            "original_amount": original_amount,
            "exchange_rate": exchange_rate or 0,
            "fund": resolve_fund_id(fund) if fund else None,
            "notes": notes or "",
        }
    )
    doc.insert()
    if int(submit):
        doc.submit()
    return doc.as_dict()


@frappe.whitelist()
def cancel_expense(expense_name: str) -> dict[str, Any]:
    doc = frappe.get_doc("Condominium Expense", expense_name)
    if doc.docstatus == 1:
        doc.cancel()
    return doc.as_dict()


@frappe.whitelist()
def list_payroll_slips(
    payroll_run_name: str | None = None,
    worker_code: str | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    filters: dict[str, Any] = {"docstatus": 1}
    if payroll_run_name:
        filters["payroll_run"] = payroll_run_name
    if worker_code:
        filters["worker"] = resolve_worker_id(worker_code)
    items = frappe.get_all(
        "Condominium Payroll Slip",
        filters=filters,
        fields=[
            "name",
            "payroll_run",
            "period_key",
            "pay_frequency",
            "worker",
            "worker_name",
            "position_snapshot",
            "daily_base_salary_usd",
            "daily_integral_salary_usd",
            "gross_earnings_usd",
            "total_deductions_usd",
            "net_pay_usd",
            "net_pay_ves",
            "employer_contributions_usd",
            "vacation_provision_usd",
            "profit_sharing_provision_usd",
            "paid_usd",
            "outstanding_usd",
            "payment_status",
        ],
        order_by="period_key desc, worker_name asc",
        limit=int(limit),
    )
    w_map = get_worker_code_map(r.get("worker") for r in items)
    for r in items:
        r["worker_code"] = w_map.get(r["worker"], {}).get("worker_code", r["worker"])
    return {"items": items}


@frappe.whitelist()
def get_settings() -> dict[str, Any]:
    doc = frappe.get_single("Condominium Settings")
    data = doc.as_dict()
    data["auto_sync_bcv_rate"] = 1 if is_auto_sync_bcv_enabled() else 0
    data["effective_bcv_rate_api_url"] = resolve_bcv_api_url(doc)
    return data


@frappe.whitelist()
def update_settings(**kwargs: Any) -> dict[str, Any]:
    allowed_fields = {
        "condominium_name",
        "rif",
        "address",
        "logo",
        "letterhead_name",
        "email_sender",
        "secondary_currency",
        "reserve_fund_percent",
        "cutoff_day",
        "due_days",
        "aliquot_tolerance",
        "company",
        "default_receivable_account",
        "default_income_account",
        "default_reserve_account",
        "minio_endpoint",
        "minio_files_bucket",
        "minio_backups_bucket",
        "default_payroll_fund",
        "lottt_vacation_base_days",
        "lottt_vacation_extra_days_per_year",
        "lottt_vacation_bonus_base_days",
        "lottt_vacation_bonus_extra_per_year",
        "lottt_profit_sharing_days",
        "lottt_guarantee_days_per_quarter",
        "lottt_additional_days_per_year",
        "lottt_retroactive_days_per_year",
        "lottt_max_advance_percent",
        "lottt_annual_interest_rate",
        "auto_sync_bcv_rate",
        "bcv_rate_api_url",
    }
    doc = frappe.get_single("Condominium Settings")
    for field, value in kwargs.items():
        if field in allowed_fields:
            if field == "auto_sync_bcv_rate":
                setattr(doc, field, 1 if value in (1, "1", True, "true", "True") else 0)
            else:
                setattr(doc, field, value)
    doc.save()
    data = doc.as_dict()
    data["effective_bcv_rate_api_url"] = resolve_bcv_api_url(doc)
    return data


@frappe.whitelist()
def list_units(status: str | None = "Activa") -> dict[str, Any]:
    filters: dict[str, Any] = {}
    if status:
        filters["status"] = status
    items = frappe.get_all(
        "Condominium Unit",
        filters=filters,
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
            "last_transfer_date",
        ],
        order_by="unit_code asc",
    )

    aliquots_map, total_area_m2 = compute_dynamic_aliquots_for_active_units()
    owners_map = get_active_owners_map([u["name"] for u in items])

    for u in items:
        unit_owners = owners_map.get(u["name"], [])
        u["aliquot_percent"] = float(aliquots_map.get(u["name"], ZERO))
        u["owners"] = unit_owners
        u["owner_name"] = format_owners_label(unit_owners)
        u["owner_cedula"] = unit_owners[0]["cedula"] if unit_owners else ""
        u["owner_email"] = unit_owners[0]["email"] if unit_owners else ""
        u["owner_phone"] = unit_owners[0]["phone"] if unit_owners else ""

    settings = frappe.get_single("Condominium Settings")
    tolerance = settings.aliquot_tolerance if settings.aliquot_tolerance is not None else "0.0100"
    active_pairs = [(uid, pct) for uid, pct in aliquots_map.items()]
    validation = validate_aliquot_sum(active_pairs, tolerance=tolerance)
    return {
        "items": items,
        "total_area_m2": str(total_area_m2),
        "active_units_count": len(aliquots_map),
        "aliquot_summary": {
            "valid": validation.valid,
            "total_percent": str(validation.total_percent),
            "difference": str(validation.difference),
            "tolerance": str(validation.tolerance),
            "error": validation.error,
        },
    }


@frappe.whitelist()
def recalculate_aliquots() -> dict[str, Any]:
    """Devuelve las alícuotas calculadas dinámicamente desde area_m2 (no se almacenan en la unidad)."""
    aliquots_map, total_area_m2 = compute_dynamic_aliquots_for_active_units()
    if not aliquots_map:
        frappe.throw("No existen unidades activas para calcular alícuotas.")

    code_map = get_unit_code_map(aliquots_map.keys())
    computed_items = sorted(
        [
            {"unit_id": uid, "unit_code": code_map.get(uid, uid), "aliquot_percent": str(pct)}
            for uid, pct in aliquots_map.items()
        ],
        key=lambda row: row["unit_code"],
    )
    return {
        "updated_count": len(computed_items),
        "total_area_m2": str(total_area_m2),
        "total_percent": "100.0000",
        "items": computed_items,
    }


@frappe.whitelist()
def transfer_ownership(
    unit_code: str,
    transfer_date: str | None = None,
    new_owner_id: str | None = None,
    new_owners: Any = None,
    document_s3_key: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Traspasa una unidad a uno o más propietarios registrados (cierra vínculos activos y crea nuevos)."""
    parsed_new_owners: list[dict[str, Any]] = []
    if new_owners is not None and new_owners != "":
        raw = _parse_json_arg(new_owners)
        if isinstance(raw, list):
            for entry in raw:
                if isinstance(entry, str):
                    parsed_new_owners.append({"owner_id": entry})
                elif isinstance(entry, dict):
                    parsed_new_owners.append(entry)
    elif new_owner_id:
        parsed_new_owners = [{"owner_id": new_owner_id.strip(), "ownership_percent": 100, "is_primary": 1}]

    unit_id = resolve_unit_id(unit_code)
    unit_doc = frappe.get_doc("Condominium Unit", unit_id)
    res = unit_doc.transfer_ownership(
        new_owners=parsed_new_owners,
        transfer_date=transfer_date or nowdate(),
        document_s3_key=document_s3_key,
        notes=notes,
    )
    return {
        "unit": unit_doc.as_dict(),
        "ownership_links": res["ownership_links"],
        "ownership_history": res["ownership_history"],
    }


@frappe.whitelist()
def list_funds() -> dict[str, Any]:
    items = frappe.get_all(
        "Condominium Fund",
        fields=[
            "name",
            "fund_name",
            "fund_type",
            "status",
            "is_default_reserve",
            "accounting_balance_usd",
            "available_cash_usd",
            "available_cash_ves",
            "erpnext_account",
        ],
        order_by="fund_name asc",
    )
    return {"items": items}


@frappe.whitelist()
def list_expenses(period_key: str | None = None, include_settled: int = 1) -> dict[str, Any]:
    filters: dict[str, Any] = {"docstatus": ["!=", 2]}
    if period_key:
        filters["period_key"] = period_key.strip()
    if not int(include_settled):
        filters["settled_in"] = ["in", ["", None]]

    items = frappe.get_all(
        "Condominium Expense",
        filters=filters,
        fields=[
            "name",
            "period_key",
            "expense_date",
            "expense_type",
            "target_unit",
            "category",
            "supplier_name",
            "invoice_number",
            "original_currency",
            "original_amount",
            "exchange_rate",
            "amount_usd",
            "treasury_account",
            "payment_movement",
            "settled_in",
            "docstatus",
        ],
        order_by="expense_date desc, name desc",
    )
    unit_map = get_unit_code_map(r.get("target_unit") for r in items)
    for r in items:
        r["target_unit_code"] = unit_map.get(r["target_unit"], r.get("target_unit") or "") if r.get("target_unit") else ""
    return {"items": items}


@frappe.whitelist()
def preview_monthly_settlement(
    period_key: str,
    exchange_rate_usd_ves: float | str | None = None,
    reserve_fund_percent: float | str | None = None,
    closing_date: str | None = None,
) -> dict[str, Any]:
    preview, expense_rows, meta = compute_settlement_preview_for_site(
        period_key=period_key,
        exchange_rate_usd_ves=exchange_rate_usd_ves,
        reserve_fund_percent=reserve_fund_percent,
        closing_date=closing_date,
    )
    return {
        "period_key": preview.period_key,
        "closing_date": meta["closing_date"],
        "due_date": meta["due_date"],
        "exchange_rate_usd_ves": str(preview.exchange_rate_usd_ves),
        "exchange_rate_source": meta["exchange_rate_source"],
        "exchange_rate_date": meta["exchange_rate_date"],
        "reserve_fund_percent": str(preview.reserve_fund_percent),
        "total_aliquot_percent": str(preview.total_aliquot_percent),
        "common_expenses_usd": str(preview.common_expenses_usd),
        "reserve_contribution_usd": str(preview.reserve_contribution_usd),
        "exclusive_expenses_usd": str(preview.exclusive_expenses_usd),
        "grand_total_usd": str(preview.grand_total_usd),
        "grand_total_ves": str(preview.grand_total_ves),
        "expense_count": len(expense_rows),
        "lines": [
            {
                "unit_code": line.unit_code,
                "owner_snapshot": line.owner_snapshot,
                "aliquot_percent": str(line.aliquot_percent),
                "common_share_usd": str(line.common_share_usd),
                "reserve_share_usd": str(line.reserve_share_usd),
                "exclusive_charges_usd": str(line.exclusive_charges_usd),
                "rounding_adjustment_usd": str(line.rounding_adjustment_usd),
                "total_usd": str(line.total_usd),
                "total_ves": str(line.total_ves),
            }
            for line in preview.lines
        ],
    }


@frappe.whitelist()
def create_monthly_settlement(
    period_key: str,
    exchange_rate_usd_ves: float | str | None = None,
    reserve_fund_percent: float | str | None = None,
    closing_date: str | None = None,
    due_date: str | None = None,
) -> dict[str, Any]:
    doc = frappe.get_doc(
        {
            "doctype": "Monthly Settlement",
            "period_key": period_key.strip(),
            "exchange_rate_usd_ves": exchange_rate_usd_ves,
            "reserve_fund_percent": reserve_fund_percent,
            "closing_date": closing_date,
            "due_date": due_date,
        }
    )
    doc.insert()
    return doc.as_dict()


@frappe.whitelist()
def submit_monthly_settlement(period_key: str) -> dict[str, Any]:
    doc = frappe.get_doc("Monthly Settlement", period_key.strip())
    if doc.docstatus == 1:
        return doc.as_dict()
    doc.submit()
    return doc.as_dict()


@frappe.whitelist()
def list_notices(period_key: str | None = None, unit: str | None = None) -> dict[str, Any]:
    filters: dict[str, Any] = {"docstatus": 1}
    if period_key:
        filters["period_key"] = period_key.strip()
    if unit:
        filters["unit"] = resolve_unit_id(unit)
    items = frappe.get_all(
        "Condominium Notice",
        filters=filters,
        fields=[
            "name",
            "is_opening_balance",
            "settlement",
            "opening_batch",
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
            "total_usd",
            "total_ves",
            "outstanding_usd",
            "status",
            "pdf_s3_key",
        ],
        order_by="period_key desc, unit_code_snapshot asc",
    )
    unit_map = get_unit_code_map(r.get("unit") for r in items)
    for r in items:
        r["unit_code"] = unit_map.get(r["unit"]) or r.get("unit_code_snapshot") or r["unit"]
    return {"items": items}


# ---------------------------------------------------------------------------
# Tesorería (RF-07 / A09)
# ---------------------------------------------------------------------------


@frappe.whitelist()
def list_treasury_accounts(status: str | None = "Activa") -> dict[str, Any]:
    filters: dict[str, Any] = {}
    if status:
        filters["status"] = status
    items = frappe.get_all(
        "Treasury Account",
        filters=filters,
        fields=[
            "name",
            "account_name",
            "account_type",
            "currency",
            "bank_name",
            "account_number",
            "holder_name",
            "fund",
            "current_balance",
            "status",
        ],
        order_by="currency asc, account_name asc",
    )
    fund_map = get_fund_name_map(r.get("fund") for r in items)
    for r in items:
        r["fund_name"] = fund_map.get(r["fund"], "") if r.get("fund") else ""
    return {"items": items}


@frappe.whitelist()
def create_treasury_account(
    account_name: str,
    account_type: str = "Banco",
    currency: str = "USD",
    bank_name: str | None = None,
    account_number: str | None = None,
    holder_name: str | None = None,
    fund: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    doc = frappe.get_doc(
        {
            "doctype": "Treasury Account",
            "account_name": account_name,
            "account_type": account_type,
            "currency": currency,
            "bank_name": bank_name or "",
            "account_number": account_number or "",
            "holder_name": holder_name or "",
            "fund": resolve_fund_id(fund) if fund else None,
            "status": "Activa",
            "notes": notes or "",
        }
    )
    doc.insert()
    return doc.as_dict()


@frappe.whitelist()
def create_treasury_movement(
    movement_type: str,
    movement_date: str | None = None,
    source_account: str | None = None,
    source_amount: float | str | None = None,
    destination_account: str | None = None,
    destination_amount: float | str | None = None,
    exchange_rate: float | str | None = None,
    fund: str | None = None,
    reference_number: str | None = None,
    receipt_s3_key: str | None = None,
    notes: str | None = None,
    allow_overdraft: int = 0,
    submit: int = 1,
) -> dict[str, Any]:
    doc = frappe.get_doc(
        {
            "doctype": "Treasury Movement",
            "movement_date": movement_date or nowdate(),
            "movement_type": movement_type,
            "source_account": resolve_account_id(source_account) if source_account else None,
            "source_amount": source_amount or 0,
            "destination_account": resolve_account_id(destination_account) if destination_account else None,
            "destination_amount": destination_amount or 0,
            "exchange_rate": exchange_rate or 0,
            "fund": resolve_fund_id(fund) if fund else None,
            "reference_number": reference_number or "",
            "receipt_s3_key": receipt_s3_key or "",
            "notes": notes or "",
            "allow_overdraft": int(allow_overdraft),
        }
    )
    doc.insert()
    if int(submit):
        doc.submit()
    return doc.as_dict()


@frappe.whitelist()
def list_treasury_movements(
    account: str | None = None,
    movement_type: str | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    filters: dict[str, Any] = {"docstatus": 1}
    if movement_type:
        filters["movement_type"] = movement_type
    resolved_acc = resolve_account_id(account) if account else None
    or_filters = (
        {"source_account": resolved_acc, "destination_account": resolved_acc} if resolved_acc else None
    )
    items = frappe.get_all(
        "Treasury Movement",
        filters=filters,
        or_filters=or_filters,
        fields=[
            "name",
            "movement_date",
            "movement_type",
            "source_account",
            "source_currency",
            "source_amount",
            "destination_account",
            "destination_currency",
            "destination_amount",
            "exchange_rate",
            "fund",
            "reference_doctype",
            "reference_name",
            "reference_number",
            "notes",
        ],
        order_by="movement_date desc, creation desc",
        limit=int(limit),
    )
    acc_map = get_account_name_map(
        [r.get("source_account") for r in items] + [r.get("destination_account") for r in items]
    )
    fund_map = get_fund_name_map(r.get("fund") for r in items)
    for r in items:
        r["source_account_name"] = acc_map.get(r["source_account"], "") if r.get("source_account") else ""
        r["destination_account_name"] = (
            acc_map.get(r["destination_account"], "") if r.get("destination_account") else ""
        )
        r["fund_name"] = fund_map.get(r["fund"], "") if r.get("fund") else ""
    return {"items": items}


@frappe.whitelist()
def pay_expense(
    expense_name: str,
    treasury_account: str | None = None,
    movement_date: str | None = None,
    reference_number: str | None = None,
) -> dict[str, Any]:
    exp_doc = frappe.get_doc("Condominium Expense", expense_name)
    tm = exp_doc.register_disbursement(
        treasury_account=resolve_account_id(treasury_account) if treasury_account else None,
        movement_date=movement_date,
        reference_number=reference_number,
    )
    return {"expense": exp_doc.name, "treasury_movement": tm.as_dict()}


# ---------------------------------------------------------------------------
# Cobranza, Estado de Cuenta y Morosidad (RF-06 / A10)
# ---------------------------------------------------------------------------


def _parse_json_arg(value: Any) -> Any:
    if isinstance(value, str):
        return json.loads(value)
    return value


@frappe.whitelist()
def preview_payment_allocation(
    unit_code: str,
    payment_amount_usd: float | str,
    manual_allocations: Any = None,
) -> dict[str, Any]:
    unit_id = resolve_unit_id(unit_code)
    resolved_code = frappe.db.get_value("Condominium Unit", unit_id, "unit_code") or unit_code
    open_notices = _fetch_open_notices(unit_id)
    manual: list[ManualAllocationInput] | None = None
    if manual_allocations is not None and manual_allocations != "":
        parsed = _parse_json_arg(manual_allocations)
        manual = [
            ManualAllocationInput(
                notice_id=row["notice"],
                allocated_usd=to_decimal(row["allocated_usd"]),
            )
            for row in parsed
        ]
    try:
        res = allocate_payment_to_notices(payment_amount_usd, open_notices, manual_allocations=manual)
    except ValueError as exc:
        frappe.throw(str(exc))

    return {
        "unit_id": unit_id,
        "unit_code": resolved_code,
        "allocated_total_usd": str(res.allocated_total_usd),
        "excess_credit_usd": str(res.excess_credit_usd),
        "allocations": [
            {
                "notice": line.notice_id,
                "period_key": line.period_key,
                "allocated_usd": str(line.allocated_usd),
                "outstanding_before_usd": str(line.outstanding_before_usd),
                "outstanding_after_usd": str(line.outstanding_after_usd),
            }
            for line in res.allocations
        ],
    }


@frappe.whitelist()
def register_payment(
    unit_code: str,
    payment_method: str,
    amount_original: float | str,
    currency: str = "USD",
    treasury_account: str | None = None,
    payment_date: str | None = None,
    exchange_rate: float | str | None = None,
    allocation_mode: str = "FIFO",
    manual_allocations: Any = None,
    reference_number: str | None = None,
    receipt_s3_key: str | None = None,
    notes: str | None = None,
    submit: int = 1,
) -> dict[str, Any]:
    unit_id = resolve_unit_id(unit_code)
    payload: dict[str, Any] = {
        "doctype": "Condominium Payment",
        "unit": unit_id,
        "payment_date": payment_date or nowdate(),
        "payment_method": payment_method,
        "treasury_account": resolve_account_id(treasury_account) if treasury_account else None,
        "currency": currency,
        "amount_original": amount_original,
        "exchange_rate": exchange_rate or 0,
        "allocation_mode": allocation_mode,
        "reference_number": reference_number or "",
        "receipt_s3_key": receipt_s3_key or "",
        "notes": notes or "",
    }
    if allocation_mode == "Manual" and manual_allocations:
        parsed = _parse_json_arg(manual_allocations)
        payload["allocations"] = [
            {"notice": row["notice"], "allocated_usd": row["allocated_usd"]} for row in parsed
        ]

    doc = frappe.get_doc(payload)
    doc.insert()
    if int(submit):
        doc.submit()
    return doc.as_dict()


@frappe.whitelist()
def cancel_payment(payment_name: str) -> dict[str, Any]:
    doc = frappe.get_doc("Condominium Payment", payment_name)
    if doc.docstatus == 1:
        doc.cancel()
    return doc.as_dict()


@frappe.whitelist()
def list_payments(unit_code: str | None = None, limit: int = 100) -> dict[str, Any]:
    filters: dict[str, Any] = {"docstatus": ["!=", 2]}
    if unit_code:
        filters["unit"] = resolve_unit_id(unit_code)
    items = frappe.get_all(
        "Condominium Payment",
        filters=filters,
        fields=[
            "name",
            "unit",
            "payment_date",
            "payment_method",
            "treasury_account",
            "currency",
            "amount_original",
            "exchange_rate",
            "amount_usd",
            "allocation_mode",
            "allocated_total_usd",
            "excess_credit_usd",
            "reference_number",
            "treasury_movement",
            "docstatus",
        ],
        order_by="payment_date desc, creation desc",
        limit=int(limit),
    )
    unit_map = get_unit_code_map(r.get("unit") for r in items)
    acc_map = get_account_name_map(r.get("treasury_account") for r in items)
    for r in items:
        r["unit_code"] = unit_map.get(r["unit"], r["unit"])
        r["treasury_account_name"] = (
            acc_map.get(r["treasury_account"], "") if r.get("treasury_account") else ""
        )
    return {"items": items}


def _compute_unit_statement(
    unit_row: dict[str, Any],
    as_of_date: str,
    rate_usd_ves: Any,
) -> dict[str, Any]:
    unit_id = unit_row["name"]
    unit_code = unit_row["unit_code"]
    notice_rows = frappe.get_all(
        "Condominium Notice",
        filters={"unit": unit_id, "docstatus": 1},
        fields=[
            "name",
            "period_key",
            "issue_date",
            "due_date",
            "total_usd",
            "total_ves",
            "outstanding_usd",
            "status",
            "is_opening_balance",
        ],
        order_by="issue_date asc, name asc",
    )
    payment_rows = frappe.get_all(
        "Condominium Payment",
        filters={"unit": unit_id, "docstatus": 1},
        fields=[
            "name",
            "payment_date",
            "payment_method",
            "currency",
            "amount_original",
            "amount_usd",
            "allocated_total_usd",
            "excess_credit_usd",
            "reference_number",
        ],
        order_by="payment_date asc, name asc",
    )

    return build_unit_statement(
        unit_code=unit_code,
        owner_name=unit_row.get("owner_name") or "",
        notices=[
            StatementNoticeInput(
                notice_id=r["name"],
                period_key=r["period_key"],
                issue_date=str(r["issue_date"]),
                due_date=str(r["due_date"]),
                total_usd=to_decimal(r["total_usd"]),
                total_ves=to_decimal(r["total_ves"]),
                outstanding_usd=to_decimal(r["outstanding_usd"]),
                status=r["status"],
                is_opening_balance=bool(r.get("is_opening_balance")),
            )
            for r in notice_rows
        ],
        payments=[
            StatementPaymentInput(
                payment_id=p["name"],
                payment_date=str(p["payment_date"]),
                payment_method=p["payment_method"],
                currency=p["currency"],
                amount_original=to_decimal(p["amount_original"]),
                amount_usd=to_decimal(p["amount_usd"]),
                allocated_total_usd=to_decimal(p["allocated_total_usd"]),
                excess_credit_usd=to_decimal(p["excess_credit_usd"]),
                reference_number=p.get("reference_number") or "",
            )
            for p in payment_rows
        ],
        credit_balance_usd=to_decimal(unit_row.get("credit_balance_usd") or 0),
        as_of_date=as_of_date,
        exchange_rate_usd_ves=rate_usd_ves,
    )


@frappe.whitelist()
def get_unit_statement(
    unit_code: str,
    as_of_date: str | None = None,
    exchange_rate_usd_ves: float | str | None = None,
) -> dict[str, Any]:
    resolved_date = as_of_date or nowdate()
    rate_val = exchange_rate_usd_ves
    if not rate_val:
        latest = get_latest_exchange_rate(resolved_date)
        if latest:
            rate_val = latest["rate"]

    unit_id = resolve_unit_id(unit_code)
    unit_row = frappe.db.get_value(
        "Condominium Unit",
        unit_id,
        ["name", "unit_code", "credit_balance_usd"],
        as_dict=True,
    )
    if not unit_row:
        frappe.throw(f"La unidad '{unit_code}' no existe.")
    owners_map = get_active_owners_map([unit_row["name"]])
    unit_row["owner_name"] = format_owners_label(owners_map.get(unit_row["name"]))
    return _compute_unit_statement(unit_row, resolved_date, rate_val)


@frappe.whitelist()
def get_delinquency_summary(
    as_of_date: str | None = None,
    exchange_rate_usd_ves: float | str | None = None,
) -> dict[str, Any]:
    resolved_date = as_of_date or nowdate()
    rate_val = exchange_rate_usd_ves
    if not rate_val:
        latest = get_latest_exchange_rate(resolved_date)
        if latest:
            rate_val = latest["rate"]

    units = frappe.get_all(
        "Condominium Unit",
        filters={"status": "Activa"},
        fields=["name", "unit_code", "credit_balance_usd"],
        order_by="unit_code asc",
    )
    owners_map = get_active_owners_map([u["name"] for u in units])
    for u in units:
        u["owner_name"] = format_owners_label(owners_map.get(u["name"]))
    statements = [_compute_unit_statement(u, resolved_date, rate_val) for u in units]
    summary = build_delinquency_summary(statements)
    summary["as_of_date"] = resolved_date
    summary["exchange_rate_usd_ves"] = str(rate_val) if rate_val else None
    return summary


# ---------------------------------------------------------------------------
# Saldos Iniciales / Migración (RF-10 / A07)
# ---------------------------------------------------------------------------


@frappe.whitelist()
def validate_opening_balances(
    units: Any = None,
    accounts: Any = None,
    funds: Any = None,
    auto_calculate_aliquots: int = 0,
) -> dict[str, Any]:
    settings = frappe.get_single("Condominium Settings")
    tolerance = settings.aliquot_tolerance if settings.aliquot_tolerance is not None else "0.0100"

    parsed_units = _parse_json_arg(units) if isinstance(units, str) and units.strip().startswith("[") else units
    parsed_accounts = (
        _parse_json_arg(accounts) if isinstance(accounts, str) and accounts.strip().startswith("[") else accounts
    )
    parsed_funds = _parse_json_arg(funds) if isinstance(funds, str) and funds.strip().startswith("[") else funds

    res = validate_opening_payload(
        units=parsed_units,
        accounts=parsed_accounts,
        funds=parsed_funds,
        aliquot_tolerance=tolerance,
        auto_calculate_aliquots=bool(int(auto_calculate_aliquots)),
    )
    return {
        "valid": res.valid,
        "errors": list(res.errors),
        "unit_count": len(res.units),
        "account_count": len(res.accounts),
        "fund_count": len(res.funds),
        "total_aliquot_percent": str(res.total_aliquot_percent),
        "total_units_receivable_usd": str(res.total_units_receivable_usd),
        "total_units_credit_usd": str(res.total_units_credit_usd),
        "total_treasury_usd": str(res.total_treasury_usd),
        "total_treasury_ves": str(res.total_treasury_ves),
    }


@frappe.whitelist()
def import_opening_balances(
    batch_key: str,
    cutoff_date: str,
    exchange_rate_usd_ves: float | str,
    units: Any = None,
    accounts: Any = None,
    funds: Any = None,
    source_note: str | None = None,
    auto_calculate_aliquots: int = 0,
    submit: int = 1,
) -> dict[str, Any]:
    cleaned_key = batch_key.strip().upper()
    if frappe.db.exists("Opening Balance Batch", cleaned_key):
        existing = frappe.get_doc("Opening Balance Batch", cleaned_key)
        return {"idempotent_hit": True, "batch": existing.as_dict()}

    parsed_units = _parse_json_arg(units) if isinstance(units, str) and units.strip().startswith("[") else units
    parsed_accounts = (
        _parse_json_arg(accounts) if isinstance(accounts, str) and accounts.strip().startswith("[") else accounts
    )
    parsed_funds = _parse_json_arg(funds) if isinstance(funds, str) and funds.strip().startswith("[") else funds

    doc = frappe.get_doc(
        {
            "doctype": "Opening Balance Batch",
            "batch_key": cleaned_key,
            "cutoff_date": cutoff_date,
            "exchange_rate_usd_ves": exchange_rate_usd_ves,
            "auto_calculate_aliquots": int(auto_calculate_aliquots),
            "source_note": source_note or "",
            "payload_json": json.dumps(
                {"units": parsed_units or [], "accounts": parsed_accounts or [], "funds": parsed_funds or []},
                ensure_ascii=False,
            ),
        }
    )
    doc.insert()
    if int(submit):
        doc.submit()
    return {"idempotent_hit": False, "batch": doc.as_dict()}


# ---------------------------------------------------------------------------
# Nómina y Pasivo Laboral LOTTT (RF-08 / A11)
# ---------------------------------------------------------------------------


@frappe.whitelist()
def seed_payroll_concepts() -> dict[str, Any]:
    return seed_default_venezuelan_concepts()


@frappe.whitelist()
def list_payroll_concepts(only_active: int = 1) -> dict[str, Any]:
    filters: dict[str, Any] = {}
    if int(only_active):
        filters["is_active"] = 1
    items = frappe.get_all(
        "Payroll Concept",
        filters=filters,
        fields=[
            "name",
            "concept_code",
            "concept_name",
            "concept_type",
            "calc_mode",
            "default_currency",
            "default_rate_or_amount",
            "affects_integral_salary",
            "is_statutory",
            "is_active",
        ],
        order_by="concept_type asc, concept_code asc",
    )
    return {"items": items}


@frappe.whitelist()
def list_workers(status: str | None = "Activo") -> dict[str, Any]:
    filters: dict[str, Any] = {}
    if status:
        filters["status"] = status
    items = frappe.get_all(
        "Condominium Worker",
        filters=filters,
        fields=[
            "name",
            "worker_code",
            "full_name",
            "cedula",
            "position",
            "status",
            "hire_date",
            "termination_date",
            "pay_frequency",
            "salary_currency",
            "base_salary_monthly",
            "cestaticket_monthly_usd",
            "erpnext_employee",
            "accumulated_guarantee_usd",
            "accumulated_interest_usd",
            "accumulated_advances_usd",
            "accumulated_vacation_provision_usd",
            "accumulated_profit_sharing_provision_usd",
        ],
        order_by="worker_code asc",
    )
    return {"items": items}


@frappe.whitelist()
def create_worker(
    worker_code: str,
    full_name: str,
    cedula: str,
    position: str,
    hire_date: str,
    base_salary_monthly: float | str,
    salary_currency: str = "USD",
    pay_frequency: str = "Quincenal",
    cestaticket_monthly_usd: float | str = 0,
    profit_sharing_days_override: int = 0,
    erpnext_employee: str | None = None,
    phone: str | None = None,
    email: str | None = None,
    bank_account_info: str | None = None,
    concepts: Any = None,
    assign_default_statutory: int = 1,
) -> dict[str, Any]:
    concept_rows: list[dict[str, Any]] = []
    if concepts is not None and concepts != "":
        parsed = _parse_json_arg(concepts)
        for row in parsed:
            concept_rows.append(
                {
                    "concept": row["concept"],
                    "currency": row.get("currency") or "USD",
                    "rate_or_amount": row.get("rate_or_amount") or 0,
                    "prorate_by_frequency": int(row.get("prorate_by_frequency", 1)),
                    "is_active": int(row.get("is_active", 1)),
                }
            )
    elif int(assign_default_statutory):
        statutory_codes = ("IVSS_EMP", "RPE_EMP", "FAOV_EMP", "IVSS_PAT", "RPE_PAT", "FAOV_PAT")
        existing = frappe.get_all(
            "Payroll Concept",
            filters={"concept_code": ["in", list(statutory_codes)], "is_active": 1},
            fields=["concept_code", "default_currency"],
        )
        for c in existing:
            concept_rows.append(
                {
                    "concept": c["concept_code"],
                    "currency": c["default_currency"] or "USD",
                    "rate_or_amount": 0,
                    "prorate_by_frequency": 1,
                    "is_active": 1,
                }
            )

    doc = frappe.get_doc(
        {
            "doctype": "Condominium Worker",
            "worker_code": worker_code.strip().upper(),
            "full_name": full_name,
            "cedula": cedula,
            "position": position,
            "hire_date": hire_date,
            "status": "Activo",
            "pay_frequency": pay_frequency,
            "salary_currency": salary_currency,
            "base_salary_monthly": base_salary_monthly,
            "cestaticket_monthly_usd": cestaticket_monthly_usd or 0,
            "profit_sharing_days_override": int(profit_sharing_days_override or 0),
            "erpnext_employee": erpnext_employee or None,
            "phone": phone or "",
            "email": email or "",
            "bank_account_info": bank_account_info or "",
            "concepts": concept_rows,
        }
    )
    doc.insert()
    return doc.as_dict()


@frappe.whitelist()
def update_worker_salary(
    worker_code: str,
    new_salary_monthly: float | str,
    effective_date: str,
    salary_currency: str | None = None,
    exchange_rate_usd_ves: float | str | None = None,
    reason: str = "Ajuste Salarial",
    notes: str = "",
) -> dict[str, Any]:
    worker = frappe.get_doc("Condominium Worker", resolve_worker_id(worker_code))
    hist = worker.change_salary(
        new_salary_monthly=new_salary_monthly,
        effective_date=effective_date,
        salary_currency=salary_currency,
        exchange_rate_usd_ves=exchange_rate_usd_ves,
        reason=reason,
        notes=notes,
    )
    return {"worker": worker.as_dict(), "salary_history": hist.as_dict()}


@frappe.whitelist()
def list_worker_salary_history(worker_code: str) -> dict[str, Any]:
    items = frappe.get_all(
        "Worker Salary History",
        filters={"worker": resolve_worker_id(worker_code)},
        fields=[
            "name",
            "worker",
            "effective_date",
            "salary_currency",
            "previous_salary_monthly",
            "new_salary_monthly",
            "exchange_rate_usd_ves",
            "new_salary_usd",
            "reason",
            "notes",
        ],
        order_by="effective_date desc, creation desc",
    )
    return {"items": items}


@frappe.whitelist()
def preview_payroll_run(
    period_key: str,
    pay_frequency: str = "Quincenal",
    as_of_date: str | None = None,
    exchange_rate_usd_ves: float | str | None = None,
    worker_codes: Any = None,
    include_employer_contributions_in_expense: int = 1,
    include_provisions_in_expense: int = 0,
) -> dict[str, Any]:
    parsed_workers = _parse_json_arg(worker_codes) if isinstance(worker_codes, str) and worker_codes.strip().startswith("[") else worker_codes
    result, meta = compute_payroll_run_preview_for_site(
        period_key=period_key,
        pay_frequency=pay_frequency,
        as_of_date=as_of_date,
        exchange_rate_usd_ves=exchange_rate_usd_ves,
        worker_codes=parsed_workers,
        include_employer_contributions_in_expense=bool(int(include_employer_contributions_in_expense)),
        include_provisions_in_expense=bool(int(include_provisions_in_expense)),
    )
    return {
        "period_key": result.period_key,
        "pay_frequency": result.pay_frequency,
        "as_of_date": meta["as_of_date"],
        "exchange_rate_usd_ves": str(result.exchange_rate_usd_ves),
        "exchange_rate_source": meta["exchange_rate_source"],
        "total_earnings_usd": str(result.total_earnings_usd),
        "total_deductions_usd": str(result.total_deductions_usd),
        "total_net_pay_usd": str(result.total_net_pay_usd),
        "total_net_pay_ves": str(result.total_net_pay_ves),
        "total_employer_contributions_usd": str(result.total_employer_contributions_usd),
        "total_provisions_usd": str(result.total_provisions_usd),
        "total_condominium_cost_usd": str(result.total_condominium_cost_usd),
        "slips": [
            {
                "worker_code": s.worker_code,
                "full_name": s.full_name,
                "position": s.position,
                "completed_years": s.completed_years,
                "daily_base_salary_usd": str(s.daily_base_salary_usd),
                "daily_integral_salary_usd": str(s.daily_integral_salary_usd),
                "gross_earnings_usd": str(s.gross_earnings_usd),
                "total_deductions_usd": str(s.total_deductions_usd),
                "net_pay_usd": str(s.net_pay_usd),
                "net_pay_ves": str(s.net_pay_ves),
                "employer_contributions_usd": str(s.employer_contributions_usd),
                "vacation_provision_usd": str(s.vacation_provision_usd),
                "profit_sharing_provision_usd": str(s.profit_sharing_provision_usd),
                "items": [
                    {
                        "concept_code": it.concept_code,
                        "concept_name": it.concept_name,
                        "concept_type": it.concept_type,
                        "currency": it.currency,
                        "amount_original": str(it.amount_original),
                        "amount_usd": str(it.amount_usd),
                        "amount_ves": str(it.amount_ves),
                    }
                    for it in s.items
                ],
            }
            for s in result.slips
        ],
    }


@frappe.whitelist()
def create_payroll_run(
    period_key: str,
    start_date: str,
    end_date: str,
    payment_date: str | None = None,
    pay_frequency: str = "Quincenal",
    period_sequence: str = "1ra Quincena",
    exchange_rate_usd_ves: float | str | None = None,
    expense_category: str = "Nómina",
    include_employer_contributions_in_expense: int = 1,
    include_provisions_in_expense: int = 0,
    worker_codes: Any = None,
    submit: int = 0,
) -> dict[str, Any]:
    parsed_workers = _parse_json_arg(worker_codes) if isinstance(worker_codes, str) and worker_codes.strip().startswith("[") else worker_codes
    payload: dict[str, Any] = {
        "doctype": "Condominium Payroll Run",
        "period_key": period_key.strip(),
        "pay_frequency": pay_frequency,
        "period_sequence": period_sequence,
        "start_date": start_date,
        "end_date": end_date,
        "payment_date": payment_date or end_date,
        "exchange_rate_usd_ves": exchange_rate_usd_ves or 0,
        "expense_category": expense_category or "Nómina",
        "include_employer_contributions_in_expense": int(include_employer_contributions_in_expense),
        "include_provisions_in_expense": int(include_provisions_in_expense),
    }
    if parsed_workers:
        payload["lines"] = [{"worker": resolve_worker_id(c)} for c in parsed_workers]

    doc = frappe.get_doc(payload)
    doc.insert()
    if int(submit):
        doc.submit()
    return doc.as_dict()


@frappe.whitelist()
def submit_payroll_run(payroll_run_name: str) -> dict[str, Any]:
    doc = frappe.get_doc("Condominium Payroll Run", payroll_run_name)
    if doc.docstatus == 0:
        doc.submit()
    return doc.as_dict()


@frappe.whitelist()
def cancel_payroll_run(payroll_run_name: str) -> dict[str, Any]:
    doc = frappe.get_doc("Condominium Payroll Run", payroll_run_name)
    if doc.docstatus == 1:
        doc.cancel()
    return doc.as_dict()


@frappe.whitelist()
def list_payroll_runs(period_key: str | None = None) -> dict[str, Any]:
    filters: dict[str, Any] = {"docstatus": ["!=", 2]}
    if period_key:
        filters["period_key"] = period_key.strip()
    items = frappe.get_all(
        "Condominium Payroll Run",
        filters=filters,
        fields=[
            "name",
            "period_key",
            "pay_frequency",
            "period_sequence",
            "start_date",
            "end_date",
            "payment_date",
            "exchange_rate_usd_ves",
            "total_earnings_usd",
            "total_deductions_usd",
            "total_net_pay_usd",
            "total_net_pay_ves",
            "total_employer_contributions_usd",
            "total_provisions_usd",
            "total_condominium_cost_usd",
            "paid_usd",
            "outstanding_pay_usd",
            "payment_status",
            "generated_expense",
            "docstatus",
        ],
        order_by="period_key desc, creation desc",
    )
    return {"items": items}


@frappe.whitelist()
def pay_payroll_run(
    payroll_run_name: str,
    treasury_account: str,
    amount_original: float | str | None = None,
    movement_date: str | None = None,
    reference_number: str | None = None,
    worker_code: str | None = None,
    exchange_rate: float | str | None = None,
) -> dict[str, Any]:
    run_doc = frappe.get_doc("Condominium Payroll Run", payroll_run_name)
    tm = run_doc.register_disbursement(
        treasury_account=resolve_account_id(treasury_account, required=True),
        amount_original=amount_original,
        movement_date=movement_date,
        reference_number=reference_number,
        worker_code=worker_code,
        exchange_rate=exchange_rate,
    )
    run_doc.reload()
    return {"payroll_run": run_doc.as_dict(), "treasury_movement": tm.as_dict()}


@frappe.whitelist()
def preview_worker_settlement(
    worker_code: str,
    termination_date: str | None = None,
    exchange_rate_usd_ves: float | str | None = None,
    fund: str | None = None,
) -> dict[str, Any]:
    resolved_date = termination_date or nowdate()
    worker = frappe.get_doc("Condominium Worker", resolve_worker_id(worker_code))
    settings = frappe.get_single("Condominium Settings")
    params = get_lottt_params_from_settings(settings)
    resolved_fund = resolve_fund_id(fund) if fund else resolve_payroll_fund(settings)

    rate_val = exchange_rate_usd_ves
    if not rate_val:
        latest = get_latest_exchange_rate(resolved_date)
        if latest:
            rate_val = latest["rate"]
    rate = to_decimal(rate_val) if rate_val else None

    base_monthly_usd = worker.get_base_monthly_usd(exchange_rate_usd_ves=rate, as_of_date=resolved_date)
    fund_cash = _get_fund_cash_usd(resolved_fund, rate)
    res = calculate_final_settlement(
        hire_date=worker.hire_date,
        termination_date=resolved_date,
        base_monthly_usd=base_monthly_usd,
        accumulated_guarantee_usd=worker.accumulated_guarantee_usd,
        accumulated_interest_usd=worker.accumulated_interest_usd,
        accumulated_advances_usd=worker.accumulated_advances_usd,
        accumulated_vacation_provision_usd=worker.accumulated_vacation_provision_usd,
        accumulated_profit_sharing_provision_usd=worker.accumulated_profit_sharing_provision_usd,
        profit_sharing_days_override=int(worker.profit_sharing_days_override or 0),
        available_fund_cash_usd=fund_cash,
        params=params,
    )
    return {
        "worker_code": worker.worker_code,
        "full_name": worker.full_name,
        "termination_date": resolved_date,
        "fund": resolved_fund,
        "completed_years": res.completed_years,
        "remaining_months": res.remaining_months,
        "remaining_days": res.remaining_days,
        "retroactive_years": res.retroactive_years,
        "daily_base_usd": str(res.daily_base_usd),
        "daily_integral_usd": str(res.daily_integral_usd),
        "accumulated_guarantee_usd": str(res.accumulated_guarantee_usd),
        "retroactive_prestaciones_usd": str(res.retroactive_prestaciones_usd),
        "selected_regime": res.selected_regime,
        "applicable_prestaciones_usd": str(res.applicable_prestaciones_usd),
        "accumulated_interest_usd": str(res.accumulated_interest_usd),
        "fractional_vacation_usd": str(res.fractional_vacation_usd),
        "fractional_profit_sharing_usd": str(res.fractional_profit_sharing_usd),
        "accumulated_advances_usd": str(res.accumulated_advances_usd),
        "gross_settlement_usd": str(res.gross_settlement_usd),
        "net_settlement_usd": str(res.net_settlement_usd),
        "available_fund_cash_usd": str(res.available_fund_cash_usd),
        "funding_shortfall_usd": str(res.funding_shortfall_usd),
        "is_fully_funded": res.is_fully_funded,
    }


@frappe.whitelist()
def settle_worker_liquidation(
    worker_code: str,
    termination_date: str | None = None,
    exchange_rate_usd_ves: float | str | None = None,
    fund: str | None = None,
    treasury_account: str | None = None,
    reference_number: str | None = None,
    allow_underfunded_settlement: int = 0,
    notes: str | None = None,
    submit: int = 1,
) -> dict[str, Any]:
    return create_labor_liability_movement(
        worker_code=worker_code,
        movement_type="Liquidación Final",
        movement_date=termination_date or nowdate(),
        exchange_rate_usd_ves=exchange_rate_usd_ves,
        fund=fund,
        treasury_account=treasury_account,
        reference_number=reference_number,
        allow_underfunded_settlement=int(allow_underfunded_settlement),
        notes=notes or "Liquidación final LOTTT",
        submit=int(submit),
    )


@frappe.whitelist()
def create_labor_liability_movement(
    worker_code: str,
    movement_type: str,
    movement_date: str | None = None,
    amount_usd: float | str = 0,
    days_applied: int = 0,
    annual_interest_rate: float | str = 0,
    exchange_rate_usd_ves: float | str | None = None,
    fund: str | None = None,
    treasury_account: str | None = None,
    reference_number: str | None = None,
    allow_underfunded_settlement: int = 0,
    guarantee_delta_usd: float | str = 0,
    interest_delta_usd: float | str = 0,
    advances_delta_usd: float | str = 0,
    vacation_delta_usd: float | str = 0,
    profit_sharing_delta_usd: float | str = 0,
    notes: str | None = None,
    submit: int = 1,
) -> dict[str, Any]:
    doc = frappe.get_doc(
        {
            "doctype": "Labor Liability Movement",
            "worker": resolve_worker_id(worker_code),
            "movement_date": movement_date or nowdate(),
            "movement_type": movement_type,
            "amount_usd": amount_usd or 0,
            "days_applied": int(days_applied or 0),
            "annual_interest_rate": annual_interest_rate or 0,
            "exchange_rate_usd_ves": exchange_rate_usd_ves or 0,
            "fund": resolve_fund_id(fund) if fund else None,
            "treasury_account": resolve_account_id(treasury_account) if treasury_account else None,
            "reference_number": reference_number or "",
            "allow_underfunded_settlement": int(allow_underfunded_settlement),
            "guarantee_delta_usd": guarantee_delta_usd or 0,
            "interest_delta_usd": interest_delta_usd or 0,
            "advances_delta_usd": advances_delta_usd or 0,
            "vacation_delta_usd": vacation_delta_usd or 0,
            "profit_sharing_delta_usd": profit_sharing_delta_usd or 0,
            "notes": notes or "",
        }
    )
    doc.insert()
    if int(submit):
        doc.submit()
    return doc.as_dict()


@frappe.whitelist()
def pay_labor_liability_movement(
    movement_name: str,
    treasury_account: str,
    movement_date: str | None = None,
    reference_number: str | None = None,
) -> dict[str, Any]:
    doc = frappe.get_doc("Labor Liability Movement", movement_name)
    tm = doc.register_disbursement(
        treasury_account=resolve_account_id(treasury_account, required=True),
        movement_date=movement_date,
        reference_number=reference_number,
    )
    return {"labor_liability_movement": doc.name, "treasury_movement": tm.as_dict()}


@frappe.whitelist()
def list_labor_liability_movements(worker_code: str | None = None, limit: int = 100) -> dict[str, Any]:
    filters: dict[str, Any] = {"docstatus": 1}
    if worker_code:
        filters["worker"] = resolve_worker_id(worker_code)
    items = frappe.get_all(
        "Labor Liability Movement",
        filters=filters,
        fields=[
            "name",
            "worker",
            "movement_date",
            "movement_type",
            "days_applied",
            "daily_integral_salary_usd",
            "amount_usd",
            "selected_regime",
            "funding_shortfall_usd",
            "treasury_account",
            "treasury_movement",
        ],
        order_by="movement_date desc, creation desc",
        limit=int(limit),
    )
    w_map = get_worker_code_map(r.get("worker") for r in items)
    for r in items:
        info = w_map.get(r["worker"], {})
        r["worker_code"] = info.get("worker_code", r["worker"])
        r["worker_name"] = info.get("full_name", "")
    return {"items": items}


# ---------------------------------------------------------------------------
# Reportes Financieros para Asamblea y Exportación CSV/XLSX (RF-11 / A14)
# ---------------------------------------------------------------------------


def _resolve_report_rate(as_of_date: str, exchange_rate_usd_ves: float | str | None = None) -> Any:
    if exchange_rate_usd_ves is not None and exchange_rate_usd_ves != "":
        return exchange_rate_usd_ves
    latest = get_latest_exchange_rate(as_of_date)
    return latest["rate"] if latest else None


@frappe.whitelist()
def get_income_vs_expense_report(
    period_key: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    exchange_rate_usd_ves: float | str | None = None,
) -> dict[str, Any]:
    resolved_to = to_date or nowdate()
    rate = _resolve_report_rate(resolved_to, exchange_rate_usd_ves)

    tm_filters: dict[str, Any] = {"docstatus": 1, "movement_type": ["in", ["Ingreso", "Egreso"]]}
    if from_date and to_date:
        tm_filters["movement_date"] = ["between", [from_date, to_date]]
    elif from_date:
        tm_filters["movement_date"] = [">=", from_date]
    elif to_date:
        tm_filters["movement_date"] = ["<=", to_date]

    tm_rows = frappe.get_all(
        "Treasury Movement",
        filters=tm_filters,
        fields=[
            "name",
            "movement_date",
            "movement_type",
            "source_currency",
            "source_amount",
            "destination_currency",
            "destination_amount",
            "exchange_rate",
        ],
    )

    exp_filters: dict[str, Any] = {"docstatus": 1}
    notice_filters: dict[str, Any] = {"docstatus": 1}
    if period_key:
        exp_filters["period_key"] = period_key.strip()
        notice_filters["period_key"] = period_key.strip()
    else:
        if from_date and to_date:
            exp_filters["expense_date"] = ["between", [from_date, to_date]]
            notice_filters["issue_date"] = ["between", [from_date, to_date]]
        elif from_date:
            exp_filters["expense_date"] = [">=", from_date]
            notice_filters["issue_date"] = [">=", from_date]
        elif to_date:
            exp_filters["expense_date"] = ["<=", to_date]
            notice_filters["issue_date"] = ["<=", to_date]

    exp_rows = frappe.get_all(
        "Condominium Expense",
        filters=exp_filters,
        fields=[
            "name",
            "period_key",
            "expense_date",
            "expense_type",
            "category",
            "supplier_name",
            "original_currency",
            "original_amount",
            "amount_usd",
            "payment_movement",
        ],
    )
    notice_rows = frappe.get_all(
        "Condominium Notice",
        filters=notice_filters,
        fields=["name", "period_key", "total_usd", "outstanding_usd", "is_opening_balance"],
    )

    return build_income_vs_expense_report(
        movements=[
            ReportTreasuryMovementInput(
                movement_id=r["name"],
                movement_date=str(r["movement_date"]),
                movement_type=r["movement_type"],
                source_currency=r.get("source_currency") or "",
                source_amount=to_decimal(r.get("source_amount") or 0),
                destination_currency=r.get("destination_currency") or "",
                destination_amount=to_decimal(r.get("destination_amount") or 0),
                exchange_rate=to_decimal(r["exchange_rate"]) if r.get("exchange_rate") else None,
            )
            for r in tm_rows
        ],
        expenses=[
            ReportExpenseInput(
                expense_id=e["name"],
                period_key=e["period_key"],
                expense_date=str(e["expense_date"]),
                expense_type=e["expense_type"],
                category=e.get("category") or "",
                supplier_name=e.get("supplier_name") or "",
                original_currency=e.get("original_currency") or "USD",
                original_amount=to_decimal(e.get("original_amount") or 0),
                amount_usd=to_decimal(e.get("amount_usd") or 0),
                is_paid=bool(e.get("payment_movement")),
            )
            for e in exp_rows
        ],
        notices=[
            ReportNoticeSummaryInput(
                notice_id=n["name"],
                period_key=n["period_key"],
                total_usd=to_decimal(n.get("total_usd") or 0),
                outstanding_usd=to_decimal(n.get("outstanding_usd") or 0),
                is_opening_balance=bool(n.get("is_opening_balance")),
            )
            for n in notice_rows
        ],
        from_date=from_date,
        to_date=to_date,
        period_key=period_key,
        exchange_rate_usd_ves=rate,
    )


@frappe.whitelist()
def get_expenses_by_category_report(
    period_key: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict[str, Any]:
    exp_filters: dict[str, Any] = {"docstatus": 1}
    if period_key:
        exp_filters["period_key"] = period_key.strip()
    elif from_date and to_date:
        exp_filters["expense_date"] = ["between", [from_date, to_date]]
    elif from_date:
        exp_filters["expense_date"] = [">=", from_date]
    elif to_date:
        exp_filters["expense_date"] = ["<=", to_date]

    exp_rows = frappe.get_all(
        "Condominium Expense",
        filters=exp_filters,
        fields=[
            "name",
            "period_key",
            "expense_date",
            "expense_type",
            "category",
            "supplier_name",
            "original_currency",
            "original_amount",
            "amount_usd",
            "payment_movement",
        ],
    )
    return build_expenses_by_category_report(
        expenses=[
            ReportExpenseInput(
                expense_id=e["name"],
                period_key=e["period_key"],
                expense_date=str(e["expense_date"]),
                expense_type=e["expense_type"],
                category=e.get("category") or "",
                supplier_name=e.get("supplier_name") or "",
                original_currency=e.get("original_currency") or "USD",
                original_amount=to_decimal(e.get("original_amount") or 0),
                amount_usd=to_decimal(e.get("amount_usd") or 0),
                is_paid=bool(e.get("payment_movement")),
            )
            for e in exp_rows
        ],
        period_key=period_key,
        from_date=from_date,
        to_date=to_date,
    )


@frappe.whitelist()
def get_funds_reconciliation_report(
    as_of_date: str | None = None,
    exchange_rate_usd_ves: float | str | None = None,
) -> dict[str, Any]:
    resolved_date = as_of_date or nowdate()
    rate = _resolve_report_rate(resolved_date, exchange_rate_usd_ves)

    funds = frappe.get_all(
        "Condominium Fund",
        fields=[
            "name",
            "fund_name",
            "fund_type",
            "status",
            "accounting_balance_usd",
            "available_cash_usd",
            "available_cash_ves",
        ],
        order_by="fund_name asc",
    )
    fund_id_to_name = {f["name"]: f["fund_name"] for f in funds}
    accounts = frappe.get_all(
        "Treasury Account",
        fields=[
            "name",
            "account_name",
            "account_type",
            "currency",
            "bank_name",
            "fund",
            "current_balance",
            "status",
        ],
        order_by="currency asc, account_name asc",
    )
    return build_funds_reconciliation_report(
        funds=[
            ReportFundInput(
                fund_name=f["fund_name"],
                fund_type=f["fund_type"],
                status=f["status"],
                accounting_balance_usd=to_decimal(f.get("accounting_balance_usd") or 0),
                available_cash_usd=to_decimal(f.get("available_cash_usd") or 0),
                available_cash_ves=to_decimal(f.get("available_cash_ves") or 0),
            )
            for f in funds
        ],
        accounts=[
            ReportTreasuryAccountInput(
                account_name=a["account_name"],
                account_type=a["account_type"],
                currency=a["currency"],
                bank_name=a.get("bank_name") or "",
                fund=fund_id_to_name.get(a["fund"], a.get("fund")) if a.get("fund") else None,
                current_balance=to_decimal(a.get("current_balance") or 0),
                status=a["status"],
            )
            for a in accounts
        ],
        as_of_date=resolved_date,
        exchange_rate_usd_ves=rate,
    )


@frappe.whitelist()
def get_labor_liability_report(
    as_of_date: str | None = None,
    exchange_rate_usd_ves: float | str | None = None,
    hide_individual_salaries: int = 0,
) -> dict[str, Any]:
    resolved_date = as_of_date or nowdate()
    rate_val = _resolve_report_rate(resolved_date, exchange_rate_usd_ves)
    rate_dec = to_decimal(rate_val) if rate_val else None

    settings = frappe.get_single("Condominium Settings")
    params = get_lottt_params_from_settings(settings)
    payroll_fund = resolve_payroll_fund(settings)
    fund_cash = _get_fund_cash_usd(payroll_fund, rate_dec)

    worker_names = frappe.get_all(
        "Condominium Worker",
        filters={"status": ["!=", "Liquidado"]},
        pluck="name",
        order_by="worker_code asc",
    )
    worker_inputs: list[ReportWorkerLiabilityInput] = []
    for w_name in worker_names:
        w = frappe.get_doc("Condominium Worker", w_name)
        base_usd = w.get_base_monthly_usd(exchange_rate_usd_ves=rate_dec, as_of_date=resolved_date)
        worker_inputs.append(
            ReportWorkerLiabilityInput(
                worker_code=w.worker_code,
                full_name=w.full_name,
                position=w.position,
                hire_date=str(w.hire_date),
                status=w.status,
                base_monthly_usd=base_usd,
                accumulated_guarantee_usd=to_decimal(w.accumulated_guarantee_usd or 0),
                accumulated_interest_usd=to_decimal(w.accumulated_interest_usd or 0),
                accumulated_advances_usd=to_decimal(w.accumulated_advances_usd or 0),
                accumulated_vacation_provision_usd=to_decimal(w.accumulated_vacation_provision_usd or 0),
                accumulated_profit_sharing_provision_usd=to_decimal(
                    w.accumulated_profit_sharing_provision_usd or 0
                ),
                profit_sharing_days_override=int(w.profit_sharing_days_override or 0),
            )
        )

    return build_labor_liability_report(
        workers=worker_inputs,
        as_of_date=resolved_date,
        payroll_fund_cash_usd=fund_cash,
        exchange_rate_usd_ves=rate_dec,
        params=params,
        hide_individual_salaries=bool(int(hide_individual_salaries)),
    )


@frappe.whitelist()
def get_assembly_financial_report(
    period_key: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    as_of_date: str | None = None,
    exchange_rate_usd_ves: float | str | None = None,
    hide_individual_salaries: int = 1,
) -> dict[str, Any]:
    resolved_as_of = as_of_date or to_date or nowdate()
    rate = _resolve_report_rate(resolved_as_of, exchange_rate_usd_ves)
    settings = frappe.get_single("Condominium Settings")
    condo_name = settings.condominium_name or frappe.local.site

    delinq = get_delinquency_summary(as_of_date=resolved_as_of, exchange_rate_usd_ves=rate)
    inc_exp = get_income_vs_expense_report(
        period_key=period_key,
        from_date=from_date,
        to_date=to_date,
        exchange_rate_usd_ves=rate,
    )
    exp_cat = get_expenses_by_category_report(
        period_key=period_key,
        from_date=from_date,
        to_date=to_date,
    )
    funds = get_funds_reconciliation_report(as_of_date=resolved_as_of, exchange_rate_usd_ves=rate)
    labor = get_labor_liability_report(
        as_of_date=resolved_as_of,
        exchange_rate_usd_ves=rate,
        hide_individual_salaries=int(hide_individual_salaries),
    )

    return build_assembly_financial_package(
        condominium_name=condo_name,
        as_of_date=resolved_as_of,
        delinquency=delinq,
        income_vs_expense=inc_exp,
        expenses_by_category=exp_cat,
        funds_reconciliation=funds,
        labor_liability=labor,
        period_key=period_key,
    )


@frappe.whitelist()
def export_financial_report(
    report_type: str,
    file_format: str = "xlsx",
    period_key: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    as_of_date: str | None = None,
    exchange_rate_usd_ves: float | str | None = None,
    unit_code: str | None = None,
    hide_individual_salaries: int = 1,
    sheet_index: int = 0,
    as_base64: int = 0,
) -> dict[str, Any] | None:
    fmt = (file_format or "xlsx").strip().lower()
    if fmt not in ("xlsx", "csv"):
        frappe.throw("Formato no soportado. Usa 'xlsx' o 'csv'.")

    rtype = (report_type or "").strip().lower()
    if rtype == "assembly":
        data = get_assembly_financial_report(
            period_key=period_key,
            from_date=from_date,
            to_date=to_date,
            as_of_date=as_of_date,
            exchange_rate_usd_ves=exchange_rate_usd_ves,
            hide_individual_salaries=int(hide_individual_salaries),
        )
    elif rtype == "income_vs_expense":
        data = get_income_vs_expense_report(
            period_key=period_key,
            from_date=from_date,
            to_date=to_date,
            exchange_rate_usd_ves=exchange_rate_usd_ves,
        )
    elif rtype == "expenses_by_category":
        data = get_expenses_by_category_report(
            period_key=period_key, from_date=from_date, to_date=to_date
        )
    elif rtype == "delinquency":
        data = get_delinquency_summary(
            as_of_date=as_of_date, exchange_rate_usd_ves=exchange_rate_usd_ves
        )
    elif rtype == "funds_reconciliation":
        data = get_funds_reconciliation_report(
            as_of_date=as_of_date, exchange_rate_usd_ves=exchange_rate_usd_ves
        )
    elif rtype == "labor_liability":
        data = get_labor_liability_report(
            as_of_date=as_of_date,
            exchange_rate_usd_ves=exchange_rate_usd_ves,
            hide_individual_salaries=int(hide_individual_salaries),
        )
    elif rtype == "unit_statement":
        if not unit_code:
            frappe.throw("El reporte 'unit_statement' requiere el parámetro unit_code.")
        data = get_unit_statement(
            unit_code=unit_code,
            as_of_date=as_of_date,
            exchange_rate_usd_ves=exchange_rate_usd_ves,
        )
    else:
        frappe.throw(f"Tipo de reporte no soportado: '{report_type}'.")

    sheets = report_to_workbook_sheets(rtype, data)
    resolved_date = as_of_date or to_date or nowdate()
    if fmt == "csv":
        idx = max(0, min(int(sheet_index or 0), len(sheets) - 1))
        content = export_rows_to_csv(sheets[idx].columns, sheets[idx].rows, include_bom=True)
        content_type = "text/csv; charset=utf-8"
        filename = f"{rtype}_{resolved_date}.csv"
    else:
        content = export_sheets_to_xlsx(sheets)
        content_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        filename = f"{rtype}_{resolved_date}.xlsx"

    if int(as_base64):
        return {
            "filename": filename,
            "content_type": content_type,
            "size_bytes": len(content),
            "sheet_names": [s.name for s in sheets],
            "content_base64": base64.b64encode(content).decode("ascii"),
        }

    frappe.local.response.filename = filename
    frappe.local.response.filecontent = content
    frappe.local.response.type = "download"
    return None
