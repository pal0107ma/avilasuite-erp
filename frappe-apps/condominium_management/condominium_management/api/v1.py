"""Fachada API REST interna versionada v1 para Condominium Management.

Nota: En esta fase utiliza la autenticación estándar de Frappe (sin capa APISIX,
sin endpoints de propietarios ni matriz de roles RF-09 todavía).
"""

from __future__ import annotations

import base64
from decimal import Decimal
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
    get_worker_monthly_integral_bonuses_usd,
    recalculate_payroll_run_payment_state,
    resolve_payroll_fund,
)
from condominium_management.condominium_management.doctype.condominium_expense.condominium_expense import (
    _movement_usd_value,
    recalculate_expense_payment_state,
)
from condominium_management.condominium_management.doctype.condominium_fund.condominium_fund import (
    check_fund_accounting_editable,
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
from condominium_management.services.attachments import (
    DOCTYPE_CATEGORY_MAP,
    build_tenant_object_key,
    detect_and_validate_attachment,
    infer_download_filename,
    validate_tenant_object_key,
)
from condominium_management.services.collections import (
    ManualAllocationInput,
    StatementNoticeInput,
    StatementPaymentInput,
    allocate_payment_to_notices,
    build_delinquency_summary,
    build_unit_statement,
)
from condominium_management.services.erpnext_accounting import (
    LINKED_JE_DOCTYPES,
    create_custom_accounting_account as _create_custom_accounting_account,
    create_manual_journal_entry as _create_manual_je,
    ensure_erpnext_accounting_ready,
    get_account_ledger as _get_account_ledger,
    get_accounting_lock_date,
    get_accounting_reconciliation_health as _get_accounting_reconciliation_health,
    get_financial_statements,
    list_chart_of_accounts_with_balances,
    list_journal_entries_for_company,
    post_fiscal_year_close as _post_fiscal_year_close,
    post_ves_revaluation as _post_ves_revaluation,
    preview_fiscal_year_close as _preview_fiscal_year_close,
    preview_ves_revaluation as _preview_ves_revaluation,
    toggle_accounting_account_disabled as _toggle_accounting_account_disabled,
)
from condominium_management.services.exchange_rate_sync import (
    is_auto_sync_bcv_enabled,
    resolve_bcv_api_url,
    sync_bcv_rate_for_current_site,
)
from condominium_management.services.exporters import (
    accounting_report_to_workbook_sheets,
    export_rows_to_csv,
    export_sheets_to_xlsx,
    report_to_workbook_sheets,
)
from condominium_management.services.labor_liability import (
    calculate_additional_seniority_amount,
    calculate_final_settlement,
    calculate_prestaciones_interest,
    calculate_quarterly_guarantee,
    derive_default_reference_period,
)
from condominium_management.services.money import (
    ZERO,
    quantize_money,
    quantize_rate,
    to_decimal,
    validate_period_key,
    ves_to_usd,
)
from condominium_management.services.payroll import (
    compute_completed_service_years,
    compute_integral_daily_salary,
)
from condominium_management.services.payroll_pdf import (
    generate_labor_settlement_pdf_bytes,
    generate_payroll_slip_pdf_bytes,
)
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


def _validate_optional_s3_key(s3_key: str | None) -> str:
    if not s3_key or not str(s3_key).strip():
        return ""
    try:
        return validate_tenant_object_key(frappe.local.site, str(s3_key))
    except ValueError as exc:
        frappe.throw(str(exc))


def _delete_s3_key_if_unreferenced(s3_key: str | None) -> bool:
    """Elimina un objeto de MinIO solo si ningún documento del sitio lo referencia."""
    cleaned = (s3_key or "").strip()
    if not cleaned:
        return False
    for dt in DOCTYPE_CATEGORY_MAP:
        if frappe.db.exists(dt, {"receipt_s3_key": cleaned}):
            return False
    try:
        validated = validate_tenant_object_key(frappe.local.site, cleaned)
        _storage_from_site_settings().delete_object(validated, bucket_kind="files")
        return True
    except Exception:
        return False


@frappe.whitelist()
def upload_attachment(
    category: str = "expenses",
    doctype: str | None = None,
    docname: str | None = None,
    period_or_date: str | None = None,
) -> dict[str, Any]:
    """Sube una factura o comprobante (PDF/JPG/PNG/WEBP <= 10 MB) al bucket privado MinIO del sitio.

    Si se envían `doctype` y `docname`, vincula inmediatamente `receipt_s3_key` al documento
    (incluso si está aprobado `docstatus=1`) y limpia el objeto previo en MinIO si quedó huérfano.
    """
    req = getattr(frappe.local, "request", None)
    uploaded_file = req.files.get("file") if (req and getattr(req, "files", None)) else None
    if uploaded_file is None:
        frappe.throw("Debe adjuntar un archivo en el campo 'file'.")

    resolved_doctype = (doctype or "").strip()
    resolved_docname = (docname or "").strip()
    resolved_category = (category or "expenses").strip().lower()

    if resolved_doctype:
        if resolved_doctype not in DOCTYPE_CATEGORY_MAP:
            frappe.throw(f"Tipo de documento no soportado para comprobantes: '{resolved_doctype}'.")
        if not resolved_docname or not frappe.db.exists(resolved_doctype, resolved_docname):
            frappe.throw(f"No se encontró el documento '{resolved_doctype}' '{resolved_docname}'.")
        resolved_category = DOCTYPE_CATEGORY_MAP[resolved_doctype]

    raw_bytes = uploaded_file.read()
    filename = getattr(uploaded_file, "filename", "") or ""
    try:
        validated = detect_and_validate_attachment(raw_bytes, filename)
        object_key = build_tenant_object_key(
            frappe.local.site,
            resolved_category,
            validated.extension,
            period_or_date=period_or_date,
        )
    except ValueError as exc:
        frappe.throw(str(exc))

    storage = _storage_from_site_settings()
    uploaded = storage.upload_bytes(
        object_key=object_key,
        payload=raw_bytes,
        content_type=validated.content_type,
        bucket_kind="files",
    )

    previous_key = ""
    if resolved_doctype and resolved_docname:
        previous_key = str(
            frappe.db.get_value(resolved_doctype, resolved_docname, "receipt_s3_key") or ""
        )
        frappe.db.set_value(resolved_doctype, resolved_docname, "receipt_s3_key", object_key)
        if previous_key and previous_key != object_key:
            _delete_s3_key_if_unreferenced(previous_key)

    return {
        "s3_key": object_key,
        "bucket": uploaded["bucket"],
        "content_type": validated.content_type,
        "extension": validated.extension,
        "size": validated.size,
        "filename": infer_download_filename(object_key),
        "doctype": resolved_doctype or None,
        "docname": resolved_docname or None,
    }


@frappe.whitelist()
def download_attachment(s3_key: str | None = None, download: int = 0) -> Any:
    """Devuelve en streaming el archivo almacenado en MinIO validando aislamiento estricto por sitio."""
    from werkzeug.wrappers import Response

    key_arg = _resolve_arg(s3_key, "s3_key")
    try:
        validated_key = validate_tenant_object_key(frappe.local.site, key_arg)
    except ValueError as exc:
        frappe.throw(str(exc), frappe.PermissionError)

    storage = _storage_from_site_settings()
    try:
        payload, content_type = storage.get_object_bytes(validated_key, bucket_kind="files")
    except FileNotFoundError as exc:
        frappe.throw(str(exc), frappe.DoesNotExistError)

    # Re-verificar magic bytes para asegurar Content-Type real e inmutable
    try:
        checked = detect_and_validate_attachment(payload)
        safe_content_type = checked.content_type
    except ValueError:
        safe_content_type = content_type or "application/octet-stream"

    filename = infer_download_filename(validated_key)
    disposition = "attachment" if int(download or 0) else "inline"

    resp = Response(payload, status=200, mimetype=safe_content_type)
    resp.headers["Content-Disposition"] = f'{disposition}; filename="{filename}"'
    resp.headers["Content-Length"] = str(len(payload))
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Cache-Control"] = "private, max-age=300"
    return resp


@frappe.whitelist()
def delete_document_attachment(doctype: str, docname: str) -> dict[str, Any]:
    """Desvincula el comprobante de un gasto, pago o movimiento y lo borra de MinIO si nadie más lo usa."""
    resolved_doctype = (doctype or "").strip()
    resolved_docname = (docname or "").strip()
    if resolved_doctype not in DOCTYPE_CATEGORY_MAP:
        frappe.throw(f"Tipo de documento no soportado para comprobantes: '{resolved_doctype}'.")
    if not resolved_docname or not frappe.db.exists(resolved_doctype, resolved_docname):
        frappe.throw(f"No se encontró el documento '{resolved_doctype}' '{resolved_docname}'.")

    old_key = str(frappe.db.get_value(resolved_doctype, resolved_docname, "receipt_s3_key") or "")
    frappe.db.set_value(resolved_doctype, resolved_docname, "receipt_s3_key", "")
    removed_from_minio = _delete_s3_key_if_unreferenced(old_key) if old_key else False
    return {
        "deleted": True,
        "doctype": resolved_doctype,
        "docname": resolved_docname,
        "previous_s3_key": old_key,
        "removed_from_minio": removed_from_minio,
    }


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
        "ai_status": _safe_get_site_ai_status(),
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
                fields=["name", "unit_code", "tower_block", "area_m2", "status", "current_balance_usd"],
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
                    "current_balance_usd": float(um.get("current_balance_usd") or 0),
                    "ownership_percent": float(l.get("ownership_percent") or 0),
                    "is_primary": int(l.get("is_primary") or 0),
                    "start_date": str(l["start_date"]) if l.get("start_date") else "",
                }
            )

    custody_counts: dict[str, int] = {}
    if owner_ids:
        for acc_row in frappe.get_all(
            "Treasury Account",
            filters={"custodian_owner": ["in", owner_ids]},
            fields=["custodian_owner"],
        ):
            oid = str(acc_row.get("custodian_owner") or "")
            if oid:
                custody_counts[oid] = custody_counts.get(oid, 0) + 1

    for o in items:
        owner_units = units_by_owner.get(o["name"], [])
        o["units"] = owner_units
        o["total_balance_usd"] = float(
            quantize_money(
                sum(
                    (
                        to_decimal(u.get("current_balance_usd") or 0)
                        for u in owner_units
                        if u.get("unit_status") == "Activa"
                    ),
                    Decimal("0"),
                )
            )
        )
        o["custody_accounts_count"] = custody_counts.get(o["name"], 0)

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
            fields=[
                "name",
                "unit_code",
                "tower_block",
                "floor",
                "area_m2",
                "status",
                "current_balance_usd",
                "credit_balance_usd",
            ],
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
            "credit_balance_usd": float(um.get("credit_balance_usd") or 0),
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

    custody_accounts = frappe.get_all(
        "Treasury Account",
        filters={"custodian_owner": cleaned_id},
        fields=["name", "account_name", "account_type", "currency", "status", "current_balance", "notes"],
        order_by="status asc, currency asc, account_name asc",
    )
    for ca in custody_accounts:
        ca["current_balance"] = float(quantize_money(ca.get("current_balance") or 0))

    recent_reports = frappe.get_all(
        "Owner Payment Report",
        filters={"condominium_owner": cleaned_id, "status": ["!=", "Borrador"]},
        fields=[
            "name",
            "status",
            "unit",
            "unit_code_snapshot",
            "target_units_json",
            "submitted_at",
            "payment_date",
            "payment_method",
            "currency",
            "amount_original",
            "amount_usd_estimated",
            "reference_number",
            "receipt_s3_key",
            "approved_payment",
            "rejection_reason",
            "reversal_reason",
        ],
        order_by="creation desc",
        limit=20,
    )
    from condominium_management.services.owner_payments import parse_target_units_json

    rep_unit_map = get_unit_code_map(r.get("unit") for r in recent_reports)
    for rr in recent_reports:
        t_units = parse_target_units_json(rr.get("target_units_json"))
        rr["target_units"] = t_units
        rr["unit_code"] = (
            ", ".join(tu["unit_code"] for tu in t_units)
            if t_units
            else (rep_unit_map.get(rr["unit"]) or rr.get("unit_code_snapshot") or rr["unit"])
        )
        rr["is_receipt_only"] = float(rr.get("amount_original") or 0) <= 0 and not (
            rr.get("payment_method") or ""
        ).strip()

    consolidated_balance_usd = float(
        quantize_money(
            sum(
                (
                    to_decimal(u.get("current_balance_usd") or 0)
                    for u in active_units
                    if u.get("unit_status") == "Activa"
                ),
                Decimal("0"),
            )
        )
    )
    consolidated_credit_usd = float(
        quantize_money(
            sum(
                (
                    to_decimal(u.get("credit_balance_usd") or 0)
                    for u in active_units
                    if u.get("unit_status") == "Activa"
                ),
                Decimal("0"),
            )
        )
    )

    del_check = check_owner_deletable(cleaned_id)
    result = doc.as_dict()
    result["units"] = active_units
    result["active_units"] = active_units
    result["historic_units"] = historic_units
    result["consolidated_balance_usd"] = consolidated_balance_usd
    result["consolidated_credit_usd"] = consolidated_credit_usd
    result["custody_accounts"] = custody_accounts
    result["recent_payment_reports"] = recent_reports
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

    pending_reports = frappe.get_all(
        "Owner Payment Report",
        filters={"status": "Pendiente", "condominium_owner": doc.condominium_owner},
        fields=["name", "unit", "target_units_json"],
    )
    blocking = [
        r["name"]
        for r in pending_reports
        if r.get("unit") == doc.unit or (doc.unit and doc.unit in str(r.get("target_units_json") or ""))
    ]
    if blocking:
        frappe.throw(
            f"No se puede desvincular a este propietario porque tiene {len(blocking)} reporte(s) de pago "
            f"pendientes de validación en esta unidad ({', '.join(blocking[:3])}). Apruébalos o recházalos primero."
        )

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
    accounting_balance_usd: float | str = 0,
    description: str | None = None,
) -> dict[str, Any]:
    doc = frappe.get_doc(
        {
            "doctype": "Condominium Fund",
            "fund_name": fund_name.strip(),
            "fund_type": fund_type,
            "is_default_reserve": int(is_default_reserve),
            "accounting_balance_usd": accounting_balance_usd or 0,
            "status": "Activo",
            "description": description or "",
        }
    )
    doc.insert()
    res = doc.as_dict()
    edit_check = check_fund_accounting_editable(doc.name)
    res["can_edit_accounting_balance"] = bool(edit_check["editable"])
    res["accounting_lock_reason"] = edit_check["reason"]
    return res


@frappe.whitelist()
def update_fund(
    fund_id: str,
    fund_name: str | None = None,
    description: str | None = None,
    is_default_reserve: int | None = None,
    status: str | None = None,
    accounting_balance_usd: float | str | None = None,
) -> dict[str, Any]:
    resolved_id = resolve_fund_id(fund_id)
    doc = frappe.get_doc("Condominium Fund", resolved_id)

    if fund_name is not None and str(fund_name).strip():
        doc.fund_name = str(fund_name).strip()
    if description is not None:
        doc.description = str(description).strip()
    if is_default_reserve is not None and is_default_reserve != "":
        doc.is_default_reserve = 1 if is_default_reserve in (1, "1", True, "true", "True") else 0
    if status is not None and str(status).strip():
        doc.status = str(status).strip()

    if accounting_balance_usd is not None and accounting_balance_usd != "":
        new_acc = quantize_money(to_decimal(accounting_balance_usd, "accounting_balance_usd"))
        prev_acc = quantize_money(to_decimal(doc.accounting_balance_usd or 0))
        if new_acc != prev_acc:
            edit_check = check_fund_accounting_editable(doc.name)
            if not edit_check["editable"]:
                frappe.throw(
                    f"No se puede modificar la obligación contable inicial de este fondo: {edit_check['reason']}"
                )
            doc.accounting_balance_usd = float(new_acc)

    doc.save()
    res = doc.as_dict()
    edit_check = check_fund_accounting_editable(doc.name)
    res["can_edit_accounting_balance"] = bool(edit_check["editable"])
    res["accounting_lock_reason"] = edit_check["reason"]
    return res


def _to_bool_flag(value: Any, default: int = 0) -> int:
    if value is None or value == "":
        return default
    return 1 if value in (1, "1", True, "true", "True", "yes", "Yes") else 0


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
    allocation_basis: str = "Alícuota",
    target_tower: str | None = None,
    apply_reserve_fund: int | str | bool | None = None,
    invoice_number: str | None = None,
    exchange_rate: float | str | None = None,
    fund: str | None = None,
    charge_to_fund: int | str | bool | None = 0,
    exclude_from_settlement: int | str | bool | None = None,
    is_deferred: int | str | bool | None = 0,
    installment_count: int | str | None = 1,
    installments: Any = None,
    is_reimbursement: int | str | bool | None = 0,
    reimbursement_unit: str | None = None,
    reimbursement_person_name: str | None = None,
    reimbursement_mode: str | None = None,
    recurring_template: str | None = None,
    initial_payment_mode: str = "Por Pagar",
    initial_payment_account: str | None = None,
    initial_payment_amount: float | str | None = None,
    initial_payment_date: str | None = None,
    initial_payment_exchange_rate: float | str | None = None,
    initial_payment_reference: str | None = None,
    initial_payment_notes: str | None = None,
    receipt_s3_key: str | None = None,
    notes: str | None = None,
    submit: int = 1,
) -> dict[str, Any]:
    validated_s3_key = _validate_optional_s3_key(receipt_s3_key)
    charge_flag = _to_bool_flag(charge_to_fund, default=0)
    exclude_flag = _to_bool_flag(exclude_from_settlement, default=1 if charge_flag else 0)
    reserve_default = 1 if expense_type == "Común" else 0
    reserve_flag = _to_bool_flag(apply_reserve_fund, default=reserve_default)
    deferred_flag = _to_bool_flag(is_deferred, default=0)
    reimb_flag = _to_bool_flag(is_reimbursement, default=0)

    pay_mode = (initial_payment_mode or "Por Pagar").strip()
    if pay_mode not in {"Por Pagar", "Pagado", "Parcial"}:
        frappe.throw(f"Condición de pago inicial no soportada: '{pay_mode}'.")

    if pay_mode in {"Pagado", "Parcial"}:
        if reimb_flag and (reimbursement_mode or "").strip() == "Saldo a Favor":
            frappe.throw(
                "Un reembolso en modo 'Saldo a Favor' se liquida automáticamente al crédito de la unidad; no requiere egreso de tesorería."
            )
        if not int(submit):
            frappe.throw("Para registrar un pago al contado o con inicial, el gasto debe aprobarse (submit=1).")
        if not initial_payment_account:
            frappe.throw("Selecciona la cuenta de tesorería para registrar el pago inicial del gasto.")
        if pay_mode == "Parcial" and (initial_payment_amount is None or str(initial_payment_amount).strip() == ""):
            frappe.throw("Indica el monto del inicial / abono parcial.")

    payload: dict[str, Any] = {
        "doctype": "Condominium Expense",
        "period_key": period_key.strip(),
        "expense_date": expense_date,
        "expense_type": expense_type,
        "allocation_basis": (allocation_basis or "Alícuota").strip(),
        "target_tower": (target_tower or "").strip(),
        "target_unit": resolve_unit_id(target_unit) if target_unit else None,
        "apply_reserve_fund": reserve_flag,
        "category": category or "Otros",
        "description": description,
        "supplier_name": supplier_name,
        "invoice_number": invoice_number or "",
        "original_currency": original_currency,
        "original_amount": original_amount,
        "exchange_rate": exchange_rate or 0,
        "fund": resolve_fund_id(fund) if fund else None,
        "charge_to_fund": charge_flag,
        "exclude_from_settlement": exclude_flag,
        "is_deferred": deferred_flag,
        "installment_count": int(installment_count or 1) if deferred_flag else 1,
        "is_reimbursement": reimb_flag,
        "reimbursement_unit": resolve_unit_id(reimbursement_unit) if (reimb_flag and reimbursement_unit) else None,
        "reimbursement_person_name": (reimbursement_person_name or "").strip() if reimb_flag else "",
        "reimbursement_mode": (reimbursement_mode or "").strip() if reimb_flag else "",
        "recurring_template": (recurring_template or "").strip() or None,
        "receipt_s3_key": validated_s3_key,
    }
    if deferred_flag and installments is not None and installments != "":
        parsed_inst = _parse_json_arg(installments)
        if isinstance(parsed_inst, list) and parsed_inst:
            payload["installments"] = [
                {
                    "period_key": str(row.get("period_key") or "").strip(),
                    "amount_usd": row.get("amount_usd"),
                }
                for row in parsed_inst
            ]

    doc = frappe.get_doc(payload)
    doc.insert()
    if int(submit):
        doc.submit()

    initial_movement: dict[str, Any] | None = None
    if pay_mode in {"Pagado", "Parcial"}:
        resolved_acc = resolve_account_id(initial_payment_account, required=True)
        tm = doc.register_disbursement(
            treasury_account=resolved_acc,
            amount=None if pay_mode == "Pagado" else initial_payment_amount,
            movement_date=initial_payment_date or expense_date,
            exchange_rate=initial_payment_exchange_rate,
            reference_number=initial_payment_reference or invoice_number or "",
            receipt_s3_key=validated_s3_key,
            notes=initial_payment_notes or notes or "",
        )
        initial_movement = tm.as_dict()
        doc.reload()

    result = doc.as_dict()
    if initial_movement is not None:
        result["initial_movement"] = initial_movement
    return result


@frappe.whitelist()
def cancel_expense(expense_name: str) -> dict[str, Any]:
    doc = frappe.get_doc("Condominium Expense", expense_name)
    if doc.docstatus == 1:
        doc.cancel()
    return doc.as_dict()


# ---------------------------------------------------------------------------
# Plantillas de Gastos Recurrentes Mensuales
# ---------------------------------------------------------------------------


@frappe.whitelist()
def list_recurring_expense_templates(status: str | None = None) -> dict[str, Any]:
    filters: dict[str, Any] = {}
    if status:
        filters["status"] = status.strip()
    rows = frappe.get_all(
        "Recurring Expense Template",
        filters=filters,
        fields=[
            "name",
            "template_name",
            "status",
            "expense_type",
            "allocation_basis",
            "target_tower",
            "target_unit",
            "apply_reserve_fund",
            "category",
            "supplier_name",
            "description",
            "original_currency",
            "default_amount",
            "is_variable_amount",
            "default_day_of_month",
            "fund",
            "charge_to_fund",
            "exclude_from_settlement",
            "default_payment_mode",
            "default_treasury_account",
        ],
        order_by="status asc, template_name asc",
    )
    unit_map = get_unit_code_map(r.get("target_unit") for r in rows)
    fund_map = get_fund_name_map(r.get("fund") for r in rows)
    acc_map = get_account_name_map(r.get("default_treasury_account") for r in rows)
    for r in rows:
        r["target_unit_code"] = unit_map.get(r["target_unit"], "") if r.get("target_unit") else ""
        r["fund_name"] = fund_map.get(r["fund"], "") if r.get("fund") else ""
        r["default_treasury_account_name"] = (
            acc_map.get(r["default_treasury_account"], "") if r.get("default_treasury_account") else ""
        )
        r["apply_reserve_fund"] = int(r.get("apply_reserve_fund") or 0)
        r["is_variable_amount"] = int(r.get("is_variable_amount") or 0)
        r["charge_to_fund"] = int(r.get("charge_to_fund") or 0)
        r["exclude_from_settlement"] = int(r.get("exclude_from_settlement") or 0)
    return {"items": rows}


@frappe.whitelist()
def create_recurring_expense_template(
    template_name: str,
    category: str,
    supplier_name: str,
    description: str,
    default_amount: float | str,
    original_currency: str = "USD",
    expense_type: str = "Común",
    allocation_basis: str = "Alícuota",
    target_tower: str | None = None,
    target_unit: str | None = None,
    apply_reserve_fund: int | str | bool | None = None,
    is_variable_amount: int | str | bool = 0,
    default_day_of_month: int | str = 1,
    fund: str | None = None,
    charge_to_fund: int | str | bool = 0,
    exclude_from_settlement: int | str | bool | None = None,
    default_payment_mode: str = "Por Pagar",
    default_treasury_account: str | None = None,
    status: str = "Activo",
) -> dict[str, Any]:
    charge_flag = _to_bool_flag(charge_to_fund, default=0)
    exclude_flag = _to_bool_flag(exclude_from_settlement, default=1 if charge_flag else 0)
    reserve_flag = _to_bool_flag(apply_reserve_fund, default=1 if expense_type == "Común" else 0)
    doc = frappe.get_doc(
        {
            "doctype": "Recurring Expense Template",
            "template_name": template_name.strip(),
            "status": status or "Activo",
            "expense_type": expense_type,
            "allocation_basis": (allocation_basis or "Alícuota").strip(),
            "target_tower": (target_tower or "").strip(),
            "target_unit": resolve_unit_id(target_unit) if target_unit else None,
            "apply_reserve_fund": reserve_flag,
            "category": category.strip(),
            "supplier_name": supplier_name.strip(),
            "description": description.strip(),
            "original_currency": original_currency,
            "default_amount": default_amount,
            "is_variable_amount": _to_bool_flag(is_variable_amount, default=0),
            "default_day_of_month": int(default_day_of_month or 1),
            "fund": resolve_fund_id(fund) if fund else None,
            "charge_to_fund": charge_flag,
            "exclude_from_settlement": exclude_flag,
            "default_payment_mode": (default_payment_mode or "Por Pagar").strip(),
            "default_treasury_account": (
                resolve_account_id(default_treasury_account) if default_treasury_account else None
            ),
        }
    )
    doc.insert()
    return doc.as_dict()


@frappe.whitelist()
def update_recurring_expense_template(
    template_id: str,
    **kwargs: Any,
) -> dict[str, Any]:
    if not template_id or not frappe.db.exists("Recurring Expense Template", template_id):
        frappe.throw(f"No se encontró la plantilla '{template_id}'.", frappe.DoesNotExistError)
    doc = frappe.get_doc("Recurring Expense Template", template_id)
    simple_fields = {
        "template_name",
        "status",
        "expense_type",
        "allocation_basis",
        "target_tower",
        "category",
        "supplier_name",
        "description",
        "original_currency",
        "default_amount",
        "default_day_of_month",
        "default_payment_mode",
    }
    flag_fields = {"apply_reserve_fund", "is_variable_amount", "charge_to_fund", "exclude_from_settlement"}
    for key, val in kwargs.items():
        if key in simple_fields and val is not None:
            setattr(doc, key, val)
        elif key in flag_fields and val is not None and val != "":
            setattr(doc, key, _to_bool_flag(val))
        elif key == "target_unit":
            doc.target_unit = resolve_unit_id(val) if val else None
        elif key == "fund":
            doc.fund = resolve_fund_id(val) if val else None
        elif key == "default_treasury_account":
            doc.default_treasury_account = resolve_account_id(val) if val else None
    doc.save()
    return doc.as_dict()


@frappe.whitelist()
def delete_recurring_expense_template(template_id: str) -> dict[str, Any]:
    if not template_id or not frappe.db.exists("Recurring Expense Template", template_id):
        frappe.throw(f"No se encontró la plantilla '{template_id}'.", frappe.DoesNotExistError)
    used_count = frappe.db.count("Condominium Expense", {"recurring_template": template_id})
    if used_count > 0:
        frappe.db.set_value("Recurring Expense Template", template_id, "status", "Inactivo")
        return {"deleted": False, "deactivated": True, "template_id": template_id}
    frappe.delete_doc("Recurring Expense Template", template_id)
    return {"deleted": True, "deactivated": False, "template_id": template_id}


@frappe.whitelist()
def preview_recurring_expenses_for_period(period_key: str) -> dict[str, Any]:
    year, month = validate_period_key(period_key)
    cleaned_period = f"{year:04d}-{month:02d}"
    templates = list_recurring_expense_templates(status="Activo")["items"]

    existing_rows = frappe.get_all(
        "Condominium Expense",
        filters={
            "period_key": cleaned_period,
            "docstatus": ["!=", 2],
            "recurring_template": ["is", "set"],
        },
        fields=["name", "recurring_template", "amount_usd"],
    )
    existing_by_tpl = {r["recurring_template"]: r for r in existing_rows}

    preview_items: list[dict[str, Any]] = []
    for tpl in templates:
        day = max(1, min(28, int(tpl.get("default_day_of_month") or 1)))
        suggested_date = f"{year:04d}-{month:02d}-{day:02d}"
        existing = existing_by_tpl.get(tpl["name"])
        preview_items.append(
            {
                **tpl,
                "suggested_expense_date": suggested_date,
                "already_generated": bool(existing),
                "existing_expense": existing["name"] if existing else None,
            }
        )
    return {"period_key": cleaned_period, "items": preview_items}


@frappe.whitelist()
def generate_recurring_expenses(period_key: str, items: Any) -> dict[str, Any]:
    year, month = validate_period_key(period_key)
    cleaned_period = f"{year:04d}-{month:02d}"
    parsed = _parse_json_arg(items)
    if not isinstance(parsed, list) or not parsed:
        frappe.throw("Selecciona al menos una plantilla recurrente para generar gastos.")

    created: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for row in parsed:
        if not isinstance(row, dict):
            continue
        tpl_id = str(row.get("template_id") or row.get("name") or "").strip()
        if not tpl_id or not frappe.db.exists("Recurring Expense Template", tpl_id):
            continue
        existing = frappe.db.get_value(
            "Condominium Expense",
            {"period_key": cleaned_period, "docstatus": ["!=", 2], "recurring_template": tpl_id},
            "name",
        )
        if existing:
            skipped.append({"template_id": tpl_id, "reason": f"Ya generado en {cleaned_period} ({existing})"})
            continue

        tpl = frappe.get_doc("Recurring Expense Template", tpl_id)
        day = max(1, min(28, int(tpl.default_day_of_month or 1)))
        exp_date = str(row.get("expense_date") or "").strip() or f"{year:04d}-{month:02d}-{day:02d}"
        amount = row.get("original_amount") if row.get("original_amount") not in (None, "") else tpl.default_amount
        currency = str(row.get("original_currency") or tpl.original_currency or "USD").strip().upper()
        pay_mode = str(row.get("initial_payment_mode") or tpl.default_payment_mode or "Por Pagar").strip()
        pay_acc = row.get("initial_payment_account") or tpl.default_treasury_account or None

        exp_res = create_expense(
            period_key=cleaned_period,
            expense_date=exp_date,
            description=str(row.get("description") or tpl.description).strip(),
            supplier_name=str(row.get("supplier_name") or tpl.supplier_name).strip(),
            original_amount=amount,
            original_currency=currency,
            expense_type=tpl.expense_type,
            category=tpl.category,
            target_unit=tpl.target_unit,
            allocation_basis=tpl.allocation_basis or "Alícuota",
            target_tower=tpl.target_tower or "",
            apply_reserve_fund=int(tpl.apply_reserve_fund or 0),
            invoice_number=str(row.get("invoice_number") or "").strip(),
            exchange_rate=row.get("exchange_rate") or None,
            fund=tpl.fund,
            charge_to_fund=int(tpl.charge_to_fund or 0),
            exclude_from_settlement=int(tpl.exclude_from_settlement or 0),
            recurring_template=tpl.name,
            initial_payment_mode=pay_mode,
            initial_payment_account=pay_acc if pay_mode in {"Pagado", "Parcial"} else None,
            initial_payment_amount=row.get("initial_payment_amount") if pay_mode == "Parcial" else None,
            initial_payment_reference=str(row.get("initial_payment_reference") or "").strip(),
            submit=1,
        )
        created.append(exp_res)

    return {
        "period_key": cleaned_period,
        "created_count": len(created),
        "skipped_count": len(skipped),
        "created": created,
        "skipped": skipped,
    }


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
    ai_st = _safe_get_site_ai_status()
    data["ai_enabled"] = 1 if ai_st.get("enabled", True) else 0
    data["ai_daily_limit"] = int(ai_st.get("daily_limit") or 500)
    data["ai_extra_budget_usd"] = float(ai_st.get("extra_budget_cap_usd") or 0.0)
    data["ai_status"] = ai_st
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
        "ai_enabled",
        "ai_extra_budget_usd",
        "ai_daily_limit",
    }
    doc = frappe.get_single("Condominium Settings")
    extra_budget_updated: Decimal | None = None
    for field, value in kwargs.items():
        if field in allowed_fields:
            if field in ("auto_sync_bcv_rate", "ai_enabled"):
                setattr(doc, field, 1 if value in (1, "1", True, "true", "True") else 0)
            elif field == "ai_extra_budget_usd":
                try:
                    budget_dec = quantize_money(to_decimal(value))
                except Exception:
                    frappe.throw("El tope mensual de crédito adicional IA debe ser un monto USD válido.")
                if budget_dec < ZERO or budget_dec > Decimal("10000.00"):
                    frappe.throw("El tope mensual de crédito adicional IA debe estar entre $0.00 y $10,000.00 USD.")
                setattr(doc, field, float(budget_dec))
                extra_budget_updated = budget_dec
            elif field == "ai_daily_limit":
                try:
                    setattr(doc, field, max(1, min(5000, int(value))))
                except (TypeError, ValueError):
                    frappe.throw("La salvaguarda diaria de consultas IA debe ser un número entero entre 1 y 5000.")
            else:
                setattr(doc, field, value)
    doc.save()
    if extra_budget_updated is not None:
        try:
            from condominium_management.services.ai_billing import update_current_period_budget_cap

            update_current_period_budget_cap(extra_budget_updated)
        except Exception:
            pass
    data = doc.as_dict()
    data["effective_bcv_rate_api_url"] = resolve_bcv_api_url(doc)
    data["ai_status"] = _safe_get_site_ai_status()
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
            "description",
        ],
        order_by="fund_name asc",
    )
    for item in items:
        edit_check = check_fund_accounting_editable(item["name"])
        item["can_edit_accounting_balance"] = bool(edit_check["editable"])
        item["accounting_lock_reason"] = edit_check["reason"]
    return {"items": items}


@frappe.whitelist()
def list_expenses(period_key: str | None = None, include_settled: int = 1) -> dict[str, Any]:
    cleaned_period = period_key.strip() if period_key else None
    expense_fields = [
        "name",
        "period_key",
        "expense_date",
        "expense_type",
        "allocation_basis",
        "target_tower",
        "target_unit",
        "apply_reserve_fund",
        "category",
        "description",
        "supplier_name",
        "invoice_number",
        "original_currency",
        "original_amount",
        "exchange_rate",
        "amount_usd",
        "paid_usd",
        "outstanding_usd",
        "payment_status",
        "fund",
        "charge_to_fund",
        "exclude_from_settlement",
        "is_deferred",
        "installment_count",
        "is_reimbursement",
        "reimbursement_unit",
        "reimbursement_person_name",
        "reimbursement_mode",
        "recurring_template",
        "treasury_account",
        "payment_movement",
        "receipt_s3_key",
        "settled_in",
        "docstatus",
    ]

    filters: dict[str, Any] = {"docstatus": ["!=", 2]}
    if cleaned_period:
        filters["period_key"] = cleaned_period
    if not int(include_settled):
        filters["settled_in"] = ["in", ["", None]]

    direct_items = frappe.get_all(
        "Condominium Expense",
        filters=filters,
        fields=expense_fields,
        order_by="expense_date desc, name desc",
    )

    items_by_name = {r["name"]: r for r in direct_items}

    # Incluir gastos diferidos que posean una cuota correspondiente al período consultado
    if cleaned_period:
        inst_filters: dict[str, Any] = {
            "parenttype": "Condominium Expense",
            "period_key": cleaned_period,
        }
        if not int(include_settled):
            inst_filters["settled_in"] = ["in", ["", None]]
        inst_parents = frappe.get_all(
            "Condominium Expense Installment",
            filters=inst_filters,
            pluck="parent",
        )
        missing_parents = sorted({p for p in inst_parents if p and p not in items_by_name})
        if missing_parents:
            extra_items = frappe.get_all(
                "Condominium Expense",
                filters={"name": ["in", missing_parents], "docstatus": ["!=", 2]},
                fields=expense_fields,
            )
            for row in extra_items:
                items_by_name[row["name"]] = row

    items = sorted(
        items_by_name.values(),
        key=lambda r: (str(r.get("expense_date") or ""), str(r.get("name") or "")),
        reverse=True,
    )

    # Cargar cronogramas de cuotas de gastos diferidos en bloque
    deferred_names = [r["name"] for r in items if int(r.get("is_deferred") or 0)]
    installments_by_parent: dict[str, list[dict[str, Any]]] = {}
    if deferred_names:
        all_insts = frappe.get_all(
            "Condominium Expense Installment",
            filters={"parenttype": "Condominium Expense", "parent": ["in", deferred_names]},
            fields=[
                "name",
                "parent",
                "installment_number",
                "installment_total",
                "period_key",
                "amount_usd",
                "settled_in",
            ],
            order_by="parent asc, installment_number asc",
        )
        for inst in all_insts:
            installments_by_parent.setdefault(inst["parent"], []).append(
                {
                    "name": inst["name"],
                    "installment_number": int(inst["installment_number"]),
                    "installment_total": int(inst["installment_total"]),
                    "period_key": inst["period_key"],
                    "amount_usd": float(quantize_money(inst["amount_usd"] or 0)),
                    "settled_in": inst.get("settled_in") or None,
                }
            )

    unit_ids = [
        uid
        for r in items
        for uid in (r.get("target_unit"), r.get("reimbursement_unit"))
        if uid
    ]
    unit_map = get_unit_code_map(unit_ids)
    fund_map = get_fund_name_map(r.get("fund") for r in items)

    for r in items:
        r["target_unit_code"] = (
            unit_map.get(r["target_unit"], r.get("target_unit") or "") if r.get("target_unit") else ""
        )
        r["reimbursement_unit_code"] = (
            unit_map.get(r["reimbursement_unit"], r.get("reimbursement_unit") or "")
            if r.get("reimbursement_unit")
            else ""
        )
        r["fund_name"] = fund_map.get(r["fund"], "") if r.get("fund") else ""
        r["allocation_basis"] = r.get("allocation_basis") or "Alícuota"
        r["target_tower"] = r.get("target_tower") or ""
        r["apply_reserve_fund"] = int(r.get("apply_reserve_fund") or 0)
        r["charge_to_fund"] = int(r.get("charge_to_fund") or 0)
        r["exclude_from_settlement"] = int(r.get("exclude_from_settlement") or 0)
        r["is_deferred"] = int(r.get("is_deferred") or 0)
        r["installment_count"] = int(r.get("installment_count") or 1)
        r["is_reimbursement"] = int(r.get("is_reimbursement") or 0)

        inst_list = installments_by_parent.get(r["name"], [])
        r["installments"] = inst_list
        r["installment_for_period"] = (
            next((i for i in inst_list if i["period_key"] == cleaned_period), None)
            if cleaned_period and inst_list
            else None
        )

        # Compatibilidad con gastos legados anteriores a paid_usd/outstanding_usd/payment_status
        total_u = float(quantize_money(r.get("amount_usd") or 0))
        paid_u = float(quantize_money(r.get("paid_usd") or 0))
        out_u = float(quantize_money(r.get("outstanding_usd") or 0))
        if not r.get("payment_status"):
            if r.get("payment_movement"):
                r["paid_usd"] = total_u
                r["outstanding_usd"] = 0.0
                r["payment_status"] = "Pagado"
            else:
                r["paid_usd"] = 0.0
                r["outstanding_usd"] = total_u
                r["payment_status"] = "Por Pagar"
        elif r["payment_status"] == "Por Pagar" and paid_u == 0.0 and out_u == 0.0 and total_u > 0:
            r["outstanding_usd"] = total_u

        has_settled_installment = any(bool(i.get("settled_in")) for i in inst_list)
        is_credit_reimb = bool(r["is_reimbursement"] and r.get("reimbursement_mode") == "Saldo a Favor")
        r["can_cancel"] = bool(
            int(r.get("docstatus") or 0) == 1
            and not r.get("settled_in")
            and not has_settled_installment
            and (r["payment_status"] == "Por Pagar" or is_credit_reimb)
        )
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
        "extraordinary_expenses_usd": str(preview.extraordinary_expenses_usd),
        "reserve_eligible_base_usd": str(preview.reserve_eligible_base_usd),
        "reserve_contribution_usd": str(preview.reserve_contribution_usd),
        "exclusive_expenses_usd": str(preview.exclusive_expenses_usd),
        "grand_total_usd": str(preview.grand_total_usd),
        "grand_total_ves": str(preview.grand_total_ves),
        "expense_count": len(expense_rows),
        "excluded_fund_expense_count": meta.get("excluded_fund_expense_count", 0),
        "excluded_fund_expense_total_usd": meta.get("excluded_fund_expense_total_usd", "0.00"),
        "deferred_installments_count": meta.get("deferred_installments_count", 0),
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


@frappe.whitelist()
def download_notice_pdf(notice_id: str | None = None, download: int = 0) -> Any:
    """Descarga o previsualiza el PDF permanente de un aviso de cobro (generándolo al vuelo si falta)."""
    from werkzeug.wrappers import Response

    from condominium_management.services.notice_pdf import ensure_notice_pdf

    resolved_id = _resolve_arg(notice_id, "notice_id")
    notice_meta = frappe.db.get_value(
        "Condominium Notice",
        resolved_id,
        ["name", "unit", "unit_code_snapshot", "period_key", "docstatus"],
        as_dict=True,
    )
    if not notice_meta or int(notice_meta["docstatus"]) != 1:
        frappe.throw("El aviso de cobro solicitado no existe o no está emitido.", frappe.DoesNotExistError)

    _, pdf_bytes = ensure_notice_pdf(resolved_id)
    unit_code = (
        frappe.db.get_value("Condominium Unit", notice_meta["unit"], "unit_code")
        or notice_meta.get("unit_code_snapshot")
        or "unidad"
    )
    safe_unit = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in str(unit_code))
    filename = f"Aviso_{notice_meta['period_key']}_{safe_unit}.pdf"
    disposition = "attachment" if int(download or 0) else "inline"

    resp = Response(pdf_bytes, status=200, mimetype="application/pdf")
    resp.headers["Content-Disposition"] = f'{disposition}; filename="{filename}"'
    resp.headers["Cache-Control"] = "private, max-age=300"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@frappe.whitelist()
def generate_settlement_pdfs(period_key: str, force_regenerate: int = 0) -> dict[str, Any]:
    """Genera (o regenera) los PDFs inmutables en MinIO de todos los avisos de un cierre emitido."""
    from condominium_management.services.notice_pdf import generate_settlement_notice_pdfs

    cleaned_period = (period_key or "").strip()
    if not frappe.db.exists("Monthly Settlement", {"name": cleaned_period, "docstatus": 1}):
        frappe.throw(f"No existe un cierre mensual emitido para el período {cleaned_period}.")

    return generate_settlement_notice_pdfs(
        settlement_name=cleaned_period,
        force_regenerate=bool(int(force_regenerate or 0)),
    )


# ---------------------------------------------------------------------------
# Tesorería (RF-07 / A09)
# ---------------------------------------------------------------------------


@frappe.whitelist()
def list_treasury_accounts(status: str | None = "Activa") -> dict[str, Any]:
    filters: dict[str, Any] = {}
    if status and str(status).strip().lower() not in {"all", "todas"}:
        filters["status"] = status
    items = frappe.get_all(
        "Treasury Account",
        filters=filters,
        fields=[
            "name",
            "account_name",
            "account_type",
            "custodian_owner",
            "currency",
            "bank_name",
            "bank_code",
            "account_number",
            "holder_name",
            "holder_document",
            "pago_movil_phone",
            "payment_instructions",
            "accepts_owner_payments",
            "fund",
            "current_balance",
            "status",
            "notes",
        ],
        order_by="currency asc, account_name asc",
    )
    fund_map = get_fund_name_map(r.get("fund") for r in items)
    custodian_ids = sorted({str(r["custodian_owner"]) for r in items if r.get("custodian_owner")})
    custodian_map: dict[str, dict[str, Any]] = {}
    if custodian_ids:
        for o in frappe.get_all(
            "Condominium Owner",
            filters={"name": ["in", custodian_ids]},
            fields=["name", "full_name", "cedula", "status"],
        ):
            custodian_map[o["name"]] = o

    for r in items:
        r["fund_name"] = fund_map.get(r["fund"], "") if r.get("fund") else ""
        r["accepts_owner_payments"] = int(r.get("accepts_owner_payments") or 0)
        cust = custodian_map.get(r.get("custodian_owner") or "", {})
        r["custodian_owner"] = r.get("custodian_owner") or ""
        r["custodian_owner_name"] = cust.get("full_name") or ""
        r["custodian_owner_cedula"] = cust.get("cedula") or ""
        from condominium_management.condominium_management.doctype.treasury_account.treasury_account import (
            check_treasury_account_locks,
        )

        r.update(check_treasury_account_locks(r["name"]))
    return {"items": items}


@frappe.whitelist()
def create_treasury_account(
    account_name: str,
    account_type: str = "Banco",
    currency: str = "USD",
    custodian_owner: str | None = None,
    bank_name: str | None = None,
    bank_code: str | None = None,
    account_number: str | None = None,
    holder_name: str | None = None,
    holder_document: str | None = None,
    pago_movil_phone: str | None = None,
    payment_instructions: str | None = None,
    accepts_owner_payments: int | str | bool | None = None,
    fund: str | None = None,
    notes: str | None = None,
    opening_balance: float | str = 0,
    opening_date: str | None = None,
    opening_exchange_rate: float | str | None = None,
    opening_reference: str | None = None,
    opening_receipt_s3_key: str | None = None,
) -> dict[str, Any]:
    from condominium_management.condominium_management.doctype.treasury_account.treasury_account import (
        default_accepts_owner_payments_for_type,
    )

    opening_dec = quantize_money(to_decimal(opening_balance or 0, "opening_balance"))
    if opening_dec < ZERO:
        frappe.throw("El saldo inicial de la cuenta no puede ser negativo.")
    validated_receipt = _validate_optional_s3_key(opening_receipt_s3_key)
    cleaned_custodian = (custodian_owner or "").strip() or None

    resolved_accepts = (
        0
        if cleaned_custodian
        else (
            default_accepts_owner_payments_for_type(account_type)
            if accepts_owner_payments in (None, "")
            else (1 if accepts_owner_payments in (1, "1", True, "true", "True") else 0)
        )
    )

    doc = frappe.get_doc(
        {
            "doctype": "Treasury Account",
            "account_name": account_name,
            "account_type": account_type,
            "custodian_owner": cleaned_custodian,
            "currency": currency,
            "bank_name": bank_name or "",
            "bank_code": bank_code or "",
            "account_number": account_number or "",
            "holder_name": holder_name or "",
            "holder_document": holder_document or "",
            "pago_movil_phone": pago_movil_phone or "",
            "payment_instructions": payment_instructions or "",
            "accepts_owner_payments": resolved_accepts,
            "fund": resolve_fund_id(fund) if fund else None,
            "status": "Activa",
            "notes": notes or "",
        }
    )
    doc.insert()

    opening_movement: dict[str, Any] | None = None
    if opening_dec > ZERO:
        tm = frappe.get_doc(
            {
                "doctype": "Treasury Movement",
                "movement_date": opening_date or nowdate(),
                "movement_type": "Saldo Inicial",
                "destination_account": doc.name,
                "destination_amount": float(opening_dec),
                "exchange_rate": opening_exchange_rate or 0,
                "fund": doc.fund or None,
                "reference_number": (opening_reference or "").strip() or "SALDO-INICIAL",
                "receipt_s3_key": validated_receipt,
                "notes": f"Saldo inicial de cuenta {doc.account_name}",
            }
        )
        tm.insert()
        tm.submit()
        opening_movement = tm.as_dict()
        doc.reload()

    result = doc.as_dict()
    result["opening_movement"] = opening_movement
    return result


@frappe.whitelist()
def update_treasury_account(
    account_id: str,
    account_name: str | None = None,
    account_type: str | None = None,
    custodian_owner: str | None = None,
    status: str | None = None,
    bank_name: str | None = None,
    bank_code: str | None = None,
    account_number: str | None = None,
    holder_name: str | None = None,
    holder_document: str | None = None,
    pago_movil_phone: str | None = None,
    payment_instructions: str | None = None,
    accepts_owner_payments: int | str | bool | None = None,
    fund: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Actualiza los datos de pago, custodia y visibilidad de una cuenta de tesorería existente."""
    resolved_id = resolve_account_id(account_id, required=True)
    doc = frappe.get_doc("Treasury Account", resolved_id)

    if account_name is not None:
        doc.account_name = account_name
    if account_type is not None:
        doc.account_type = account_type
        if account_type not in ("Custodia Terceros", "Caja") and custodian_owner is None:
            doc.custodian_owner = None
    if custodian_owner is not None:
        doc.custodian_owner = (custodian_owner or "").strip() or None
    if status is not None:
        doc.status = status
    if bank_name is not None:
        doc.bank_name = bank_name
    if bank_code is not None:
        doc.bank_code = bank_code
    if account_number is not None:
        doc.account_number = account_number
    if holder_name is not None:
        doc.holder_name = holder_name
    if holder_document is not None:
        doc.holder_document = holder_document
    if pago_movil_phone is not None:
        doc.pago_movil_phone = pago_movil_phone
    if payment_instructions is not None:
        doc.payment_instructions = payment_instructions
    if accepts_owner_payments is not None and accepts_owner_payments != "":
        doc.accepts_owner_payments = (
            1 if accepts_owner_payments in (1, "1", True, "true", "True") else 0
        )
    if fund is not None:
        doc.fund = resolve_fund_id(fund) if fund else None
    if notes is not None:
        doc.notes = notes

    doc.save()
    return doc.as_dict()


@frappe.whitelist()
def create_treasury_movement(
    movement_type: str,
    movement_date: str | None = None,
    movement_category: str | None = None,
    source_account: str | None = None,
    source_amount: float | str | None = None,
    bank_fee_amount: float | str | None = 0,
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
            "movement_category": (movement_category or "").strip(),
            "source_account": resolve_account_id(source_account) if source_account else None,
            "source_amount": source_amount or 0,
            "bank_fee_amount": bank_fee_amount or 0,
            "destination_account": resolve_account_id(destination_account) if destination_account else None,
            "destination_amount": destination_amount or 0,
            "exchange_rate": exchange_rate or 0,
            "fund": resolve_fund_id(fund) if fund else None,
            "reference_number": reference_number or "",
            "receipt_s3_key": _validate_optional_s3_key(receipt_s3_key),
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
    from_date: str | None = None,
    to_date: str | None = None,
    reconciled: str | int | None = None,
    limit: int = 150,
) -> dict[str, Any]:
    filters: dict[str, Any] = {"docstatus": 1}
    if movement_type:
        filters["movement_type"] = movement_type
    if from_date and to_date:
        filters["movement_date"] = ["between", [from_date.strip(), to_date.strip()]]
    elif from_date:
        filters["movement_date"] = [">=", from_date.strip()]
    elif to_date:
        filters["movement_date"] = ["<=", to_date.strip()]
    if reconciled is not None and str(reconciled).strip() != "":
        rec_s = str(reconciled).strip().lower()
        if rec_s in ("1", "true", "reconciled"):
            filters["is_reconciled"] = 1
        elif rec_s in ("0", "false", "pending"):
            filters["is_reconciled"] = 0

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
            "movement_category",
            "source_account",
            "source_currency",
            "source_amount",
            "bank_fee_amount",
            "destination_account",
            "destination_currency",
            "destination_amount",
            "exchange_rate",
            "fund",
            "reference_doctype",
            "reference_name",
            "reference_number",
            "receipt_s3_key",
            "is_reconciled",
            "reconciled_at",
            "reconciled_by",
            "notes",
        ],
        order_by="movement_date desc, creation desc",
        limit=min(max(int(limit or 150), 1), 500),
    )
    acc_map = get_account_name_map(
        [r.get("source_account") for r in items] + [r.get("destination_account") for r in items]
    )
    fund_map = get_fund_name_map(r.get("fund") for r in items)
    protected_refs = {"Condominium Payment", "Condominium Payroll Slip", "Labor Liability Movement"}
    for r in items:
        r["source_account_name"] = acc_map.get(r["source_account"], "") if r.get("source_account") else ""
        r["destination_account_name"] = (
            acc_map.get(r["destination_account"], "") if r.get("destination_account") else ""
        )
        r["fund_name"] = fund_map.get(r["fund"], "") if r.get("fund") else ""
        r["bank_fee_amount"] = float(quantize_money(r.get("bank_fee_amount") or 0))
        r["is_reconciled"] = int(r.get("is_reconciled") or 0)
        r["reconciled_at"] = str(r["reconciled_at"]) if r.get("reconciled_at") else ""
        r["reconciled_by"] = r.get("reconciled_by") or ""
        r["can_cancel"] = bool(
            not r["is_reconciled"] and (r.get("reference_doctype") or "") not in protected_refs
        )
    return {"items": items}


@frappe.whitelist()
def pay_expense(
    expense_name: str,
    treasury_account: str | None = None,
    amount: float | str | None = None,
    movement_date: str | None = None,
    exchange_rate: float | str | None = None,
    reference_number: str | None = None,
    receipt_s3_key: str | None = None,
    notes: str | None = None,
    settle_in_ves_full: int = 0,
) -> dict[str, Any]:
    exp_doc = frappe.get_doc("Condominium Expense", expense_name)
    validated_s3_key = _validate_optional_s3_key(receipt_s3_key)
    tm = exp_doc.register_disbursement(
        treasury_account=resolve_account_id(treasury_account) if treasury_account else None,
        amount=amount,
        movement_date=movement_date,
        exchange_rate=exchange_rate,
        reference_number=reference_number,
        receipt_s3_key=validated_s3_key or None,
        notes=notes,
        settle_in_ves_full=bool(int(settle_in_ves_full or 0)),
    )
    summary = recalculate_expense_payment_state(exp_doc.name)
    return {
        "expense": exp_doc.name,
        "expense_summary": summary,
        "treasury_movement": tm.as_dict(),
    }


@frappe.whitelist()
def list_expense_disbursements(expense_name: str) -> dict[str, Any]:
    """Devuelve el resumen de pago del gasto y todos los abonos/desembolsos vinculados."""
    if not expense_name or not frappe.db.exists("Condominium Expense", expense_name):
        frappe.throw(f"No se encontró el gasto '{expense_name}'.", frappe.DoesNotExistError)

    summary = recalculate_expense_payment_state(expense_name)
    exp = frappe.db.get_value(
        "Condominium Expense",
        expense_name,
        [
            "name",
            "period_key",
            "expense_date",
            "supplier_name",
            "invoice_number",
            "description",
            "original_currency",
            "original_amount",
            "amount_usd",
            "paid_usd",
            "outstanding_usd",
            "payment_status",
        ],
        as_dict=True,
    )
    rows = frappe.get_all(
        "Treasury Movement",
        filters={
            "reference_doctype": "Condominium Expense",
            "reference_name": expense_name,
        },
        fields=[
            "name",
            "movement_date",
            "movement_type",
            "source_account",
            "source_currency",
            "source_amount",
            "exchange_rate",
            "amount_usd",
            "fx_gain_loss_usd",
            "reference_number",
            "receipt_s3_key",
            "notes",
            "docstatus",
        ],
        order_by="movement_date desc, creation desc",
    )
    acc_map = get_account_name_map(r.get("source_account") for r in rows)
    for r in rows:
        r["source_account_name"] = acc_map.get(r["source_account"], "") if r.get("source_account") else ""
        r["amount_usd"] = _movement_usd_value(r)

    return {
        "expense": {**exp, **summary},
        "items": rows,
    }


@frappe.whitelist()
def cancel_treasury_movement(movement_name: str) -> dict[str, Any]:
    """Revierte un movimiento de tesorería sometido (desembolso de gasto o movimiento manual)."""
    if not movement_name or not frappe.db.exists("Treasury Movement", movement_name):
        frappe.throw(f"No se encontró el movimiento '{movement_name}'.", frappe.DoesNotExistError)
    doc = frappe.get_doc("Treasury Movement", movement_name)
    if doc.reference_doctype == "Condominium Payment":
        frappe.throw(
            f"Este movimiento pertenece al pago de cobranza {doc.reference_name}. "
            "Reviértelo desde el módulo de Cobranza para mantener consistentes los avisos."
        )
    if doc.reference_doctype in ("Condominium Payroll Slip", "Condominium Payroll Run", "Statutory Obligation"):
        frappe.throw(
            f"Este movimiento pertenece al pago de nómina/parafiscales ({doc.reference_name or doc.statutory_entity}). "
            "Reviértelo desde el módulo de Nómina para mantener consistentes los recibos y obligaciones laborales."
        )
    if doc.reference_doctype == "Labor Liability Movement":
        frappe.throw(
            f"Este movimiento pertenece al pasivo laboral LOTTT {doc.reference_name}. "
            "Reviértelo desde el módulo de Nómina y Prestaciones."
        )
    if doc.docstatus != 1:
        frappe.throw("Solo se pueden revertir movimientos de tesorería aprobados.")
    doc.cancel()
    expense_summary = (
        recalculate_expense_payment_state(doc.reference_name)
        if doc.reference_doctype == "Condominium Expense" and doc.reference_name
        else None
    )
    return {
        "cancelled": True,
        "treasury_movement": doc.as_dict(),
        "expense_summary": expense_summary,
    }


@frappe.whitelist()
def handover_custody_account(
    source_account_id: str,
    new_custodian_owner: str,
    new_account_name: str | None = None,
    handover_date: str | None = None,
    reference_number: str | None = None,
    notes: str | None = None,
    receipt_s3_key: str | None = None,
) -> dict[str, Any]:
    """Relevo de custodio en 1 paso: crea cuenta para nuevo propietario, transfiere saldo completo y cierra la anterior."""
    resolved_src = resolve_account_id(source_account_id, required=True)
    src_doc = frappe.get_doc("Treasury Account", resolved_src)
    if src_doc.status != "Activa":
        frappe.throw(f"La cuenta '{src_doc.account_name}' ya se encuentra inactiva.")
    if not (src_doc.custodian_owner or "").strip():
        frappe.throw(
            f"La cuenta '{src_doc.account_name}' no tiene un propietario custodio asignado."
        )

    cleaned_new_owner = (new_custodian_owner or "").strip()
    if not cleaned_new_owner or not frappe.db.exists("Condominium Owner", cleaned_new_owner):
        frappe.throw("Selecciona un propietario activo válido como nuevo custodio.")
    if cleaned_new_owner == src_doc.custodian_owner:
        frappe.throw("El nuevo custodio debe ser un propietario distinto al custodio actual.")

    new_owner = frappe.db.get_value(
        "Condominium Owner",
        cleaned_new_owner,
        ["name", "full_name", "cedula", "status"],
        as_dict=True,
    )
    if not new_owner or new_owner.get("status") != "Activo":
        frappe.throw("El nuevo custodio debe ser un propietario en estado Activo.")

    prev_owner_name = (
        frappe.db.get_value("Condominium Owner", src_doc.custodian_owner, "full_name")
        or src_doc.holder_name
        or src_doc.custodian_owner
    )

    candidate_name = (new_account_name or "").strip() or f"{src_doc.account_type} {src_doc.currency} — {new_owner['full_name']}"
    if frappe.db.exists("Treasury Account", {"account_name": candidate_name}):
        candidate_name = f"{candidate_name} ({(handover_date or nowdate())[:7]})"

    validated_receipt = _validate_optional_s3_key(receipt_s3_key)
    hdate = handover_date or nowdate()

    # 1. Crear nueva cuenta en custodia para el propietario entrante
    new_acc = frappe.get_doc(
        {
            "doctype": "Treasury Account",
            "account_name": candidate_name,
            "account_type": src_doc.account_type,
            "custodian_owner": new_owner["name"],
            "currency": src_doc.currency,
            "holder_name": new_owner["full_name"],
            "holder_document": new_owner.get("cedula") or "",
            "accepts_owner_payments": 0,
            "fund": src_doc.fund or None,
            "status": "Activa",
            "notes": f"Relevo de custodia desde {src_doc.account_name} ({prev_owner_name})",
        }
    )
    new_acc.insert()

    # 2. Transferir el saldo íntegro si existe saldo positivo
    transfer_movement: dict[str, Any] | None = None
    bal = quantize_money(to_decimal(src_doc.current_balance or 0))
    if bal < ZERO:
        frappe.throw(
            f"La cuenta saliente tiene saldo negativo ({bal} {src_doc.currency}); regularízalo antes de hacer el relevo."
        )
    if bal > ZERO:
        note_text = (notes or "").strip() or (
            f"Acta de relevo de custodia: entrega de {prev_owner_name} a {new_owner['full_name']}"
        )
        tm = frappe.get_doc(
            {
                "doctype": "Treasury Movement",
                "movement_date": hdate,
                "movement_type": "Transferencia",
                "source_account": src_doc.name,
                "source_amount": float(bal),
                "destination_account": new_acc.name,
                "reference_number": (reference_number or "").strip() or f"RELEVO-{hdate}",
                "receipt_s3_key": validated_receipt,
                "notes": note_text,
            }
        )
        tm.insert()
        tm.submit()
        transfer_movement = tm.as_dict()
        src_doc.reload()
        new_acc.reload()

    # 3. Cerrar/inactivar la cuenta saliente conservando el historial para el custodio saliente
    src_doc.status = "Inactiva"
    src_doc.save()

    return {
        "closed_account": src_doc.as_dict(),
        "new_account": new_acc.as_dict(),
        "transfer_movement": transfer_movement,
        "transferred_amount": float(bal),
        "currency": src_doc.currency,
    }


@frappe.whitelist()
def get_treasury_account_statement(
    account_id: str,
    movement_type: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    reconciled: str | int | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    """Devuelve el extracto detallado de una cuenta de tesorería con saldo corrido y métricas de conciliación."""
    from condominium_management.services.treasury import build_account_statement_ledger

    resolved_id = resolve_account_id(account_id, required=True)
    acc = frappe.db.get_value(
        "Treasury Account",
        resolved_id,
        [
            "name",
            "account_name",
            "account_type",
            "custodian_owner",
            "currency",
            "status",
            "current_balance",
            "fund",
            "bank_name",
            "account_number",
        ],
        as_dict=True,
    )
    if not acc:
        frappe.throw(f"No se encontró la cuenta '{account_id}'.", frappe.DoesNotExistError)

    movements = frappe.get_all(
        "Treasury Movement",
        filters={"docstatus": 1},
        or_filters={"source_account": resolved_id, "destination_account": resolved_id},
        fields=[
            "name",
            "creation",
            "movement_date",
            "movement_type",
            "movement_category",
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
            "is_reconciled",
            "reconciled_at",
            "reconciled_by",
            "notes",
        ],
        order_by="movement_date asc, creation asc",
    )
    acc_map = get_account_name_map(
        [m.get("source_account") for m in movements] + [m.get("destination_account") for m in movements]
    )

    statement = build_account_statement_ledger(
        account_id=resolved_id,
        currency=str(acc.get("currency") or "USD"),
        movements=movements,
        account_name_map=acc_map,
        movement_type_filter=movement_type,
        from_date=from_date,
        to_date=to_date,
        reconciled_filter=str(reconciled) if reconciled is not None else None,
        limit=int(limit or 200),
    )

    fund_name = (
        str(frappe.db.get_value("Condominium Fund", acc["fund"], "fund_name") or "")
        if acc.get("fund")
        else ""
    )
    custodian_name = (
        str(frappe.db.get_value("Condominium Owner", acc["custodian_owner"], "full_name") or "")
        if acc.get("custodian_owner")
        else ""
    )

    return {
        "account": {
            **acc,
            "current_balance": float(quantize_money(acc.get("current_balance") or 0)),
            "fund_name": fund_name,
            "custodian_owner_name": custodian_name,
        },
        **statement,
    }


@frappe.whitelist()
def toggle_treasury_movement_reconciled(
    movement_name: str,
    is_reconciled: int | str | bool = 1,
) -> dict[str, Any]:
    """Marca o desmarca un movimiento de tesorería como conciliado con el banco / arqueo."""
    if not movement_name or not frappe.db.exists("Treasury Movement", movement_name):
        frappe.throw(f"No se encontró el movimiento '{movement_name}'.", frappe.DoesNotExistError)

    doc_row = frappe.db.get_value("Treasury Movement", movement_name, ["docstatus", "movement_date"], as_dict=True)
    if not doc_row or int(doc_row["docstatus"]) != 1:
        frappe.throw("Solo se pueden conciliar movimientos de tesorería aprobados.")

    flag = _to_bool_flag(is_reconciled, default=1)
    user = getattr(frappe.session, "user", "Administrator") or "Administrator"
    now_ts = frappe.utils.now_datetime() if flag else None

    frappe.db.set_value(
        "Treasury Movement",
        movement_name,
        {
            "is_reconciled": flag,
            "reconciled_at": now_ts,
            "reconciled_by": user if flag else "",
        },
        update_modified=False,
    )
    return {
        "name": movement_name,
        "is_reconciled": flag,
        "reconciled_at": str(now_ts) if now_ts else "",
        "reconciled_by": user if flag else "",
    }


@frappe.whitelist()
def reconcile_treasury_account_balance(
    account_id: str,
    statement_date: str,
    actual_balance: float | str,
    create_adjustment: int | str | bool = 0,
    adjustment_category: str | None = None,
    exchange_rate: float | str | None = None,
    reference_number: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Compara el saldo real (banco o arqueo físico) contra el saldo en libros a la fecha y opcionalmente registra el ajuste."""
    resolved_id = resolve_account_id(account_id, required=True)
    acc = frappe.db.get_value(
        "Treasury Account",
        resolved_id,
        ["name", "account_name", "currency", "status", "current_balance"],
        as_dict=True,
    )
    if not acc:
        frappe.throw(f"No se encontró la cuenta '{account_id}'.", frappe.DoesNotExistError)

    sdate = (statement_date or nowdate()).strip()
    actual_dec = quantize_money(to_decimal(actual_balance, "actual_balance"))
    stmt = get_treasury_account_statement(account_id=resolved_id, to_date=sdate, limit=500)
    # Saldo en libros a la fecha de corte (si hay movimientos hasta sdate, usar último saldo corrido; si no, 0)
    entries_up_to = stmt.get("entries") or []
    book_at_date = (
        quantize_money(to_decimal(entries_up_to[0]["running_balance"]))
        if entries_up_to
        else ZERO
    )
    difference = quantize_money(actual_dec - book_at_date)

    adjustment_movement: dict[str, Any] | None = None
    if _to_bool_flag(create_adjustment, default=0) and difference != ZERO:
        if acc["status"] != "Activa":
            frappe.throw("No se puede registrar un ajuste de arqueo sobre una cuenta inactiva.")
        if difference > ZERO:
            cat = (adjustment_category or "").strip() or "Ajuste / Sobrante de Arqueo"
            tm = frappe.get_doc(
                {
                    "doctype": "Treasury Movement",
                    "movement_date": sdate,
                    "movement_type": "Ingreso",
                    "movement_category": cat,
                    "destination_account": resolved_id,
                    "destination_amount": float(difference),
                    "exchange_rate": exchange_rate or 0,
                    "reference_number": (reference_number or "").strip() or f"ARQUEO-{sdate}",
                    "notes": (notes or "").strip()
                    or f"Ajuste por arqueo/conciliación al {sdate} ({acc['account_name']})",
                }
            )
        else:
            cat = (adjustment_category or "").strip() or "Comisión Bancaria / IGTF"
            tm = frappe.get_doc(
                {
                    "doctype": "Treasury Movement",
                    "movement_date": sdate,
                    "movement_type": "Egreso",
                    "movement_category": cat,
                    "source_account": resolved_id,
                    "source_amount": float(abs(difference)),
                    "exchange_rate": exchange_rate or 0,
                    "reference_number": (reference_number or "").strip() or f"ARQUEO-{sdate}",
                    "notes": (notes or "").strip()
                    or f"Ajuste por arqueo/conciliación al {sdate} ({acc['account_name']})",
                }
            )
        tm.insert()
        tm.submit()
        toggle_treasury_movement_reconciled(tm.name, 1)
        tm.reload()
        adjustment_movement = tm.as_dict()
        book_at_date = actual_dec
        difference = ZERO

    return {
        "account_id": resolved_id,
        "account_name": acc["account_name"],
        "currency": acc["currency"],
        "statement_date": sdate,
        "book_balance_at_date": float(book_at_date),
        "actual_balance": float(actual_dec),
        "difference": float(difference),
        "balanced": difference == ZERO,
        "adjustment_movement": adjustment_movement,
    }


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
            "receipt_s3_key",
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


@frappe.whitelist()
def list_owner_payment_reports(
    status: str | None = None,
    unit: str | None = None,
    owner_id: str | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    """Lista los reportes de pago/comprobantes enviados por propietarios para validación de la administradora."""
    from condominium_management.services.owner_payments import (
        parse_approved_payments_json,
        parse_target_units_json,
    )

    filters: dict[str, Any] = {"status": ["!=", "Borrador"]}
    if status and status.strip() and status.strip() != "Todos":
        if status.strip() == "Borrador":
            return {"items": [], "pending_count": int(frappe.db.count("Owner Payment Report", {"status": "Pendiente"}) or 0)}
        filters["status"] = status.strip()
    if owner_id and owner_id.strip():
        filters["condominium_owner"] = owner_id.strip()
    resolved_unit_filter = resolve_unit_id(unit.strip()) if (unit and unit.strip()) else None

    items = frappe.get_all(
        "Owner Payment Report",
        filters=filters,
        fields=[
            "name",
            "status",
            "unit",
            "unit_code_snapshot",
            "target_units_json",
            "condominium_owner",
            "owner_name_snapshot",
            "submitted_by_cedula",
            "submitted_at",
            "payment_type",
            "payment_date",
            "payment_method",
            "treasury_account",
            "currency",
            "amount_original",
            "exchange_rate",
            "amount_usd_estimated",
            "reference_number",
            "target_notice",
            "receipt_s3_key",
            "receipt_sha256",
            "owner_notes",
            "reviewed_by",
            "reviewed_at",
            "review_notes",
            "rejection_reason",
            "reversal_reason",
            "approved_payment",
            "approved_payments_json",
            "ai_match_status",
            "ai_confidence",
            "ai_summary",
            "ai_verification_json",
            "ai_analyzed_at",
        ],
        order_by="creation desc",
        limit=min(max(int(limit or 100), 1), 200),
    )

    if resolved_unit_filter:
        items = [
            r
            for r in items
            if r.get("unit") == resolved_unit_filter
            or any(
                tu["unit_id"] == resolved_unit_filter
                for tu in parse_target_units_json(r.get("target_units_json"))
            )
        ]

    all_unit_ids: set[str] = set()
    notice_ids: set[str] = set()
    for r in items:
        if r.get("unit"):
            all_unit_ids.add(str(r["unit"]))
        for tu in parse_target_units_json(r.get("target_units_json")):
            all_unit_ids.add(tu["unit_id"])
        if r.get("target_notice"):
            notice_ids.add(str(r["target_notice"]))

    unit_map = get_unit_code_map(all_unit_ids)
    acc_map = get_account_name_map(r.get("treasury_account") for r in items)
    notice_period_map: dict[str, str] = {}
    if notice_ids:
        for nr in frappe.get_all(
            "Condominium Notice",
            filters={"name": ["in", list(notice_ids)]},
            fields=["name", "period_key"],
        ):
            notice_period_map[nr["name"]] = str(nr.get("period_key") or "")

    sha_counts: dict[str, int] = {}
    all_shas = sorted({str(r.get("receipt_sha256") or "") for r in items if r.get("receipt_sha256")})
    if all_shas:
        for row in frappe.get_all(
            "Owner Payment Report",
            filters={"receipt_sha256": ["in", all_shas], "status": ["not in", ["Anulado", "Borrador"]]},
            fields=["receipt_sha256"],
        ):
            s = str(row.get("receipt_sha256") or "")
            if s:
                sha_counts[s] = sha_counts.get(s, 0) + 1

    for r in items:
        r["has_duplicate_hash"] = bool(
            r.get("receipt_sha256") and sha_counts.get(str(r["receipt_sha256"]), 0) > 1
        )
        parsed_targets = parse_target_units_json(r.pop("target_units_json", None))
        if not parsed_targets and r.get("unit"):
            parsed_targets = [
                {
                    "unit_id": r["unit"],
                    "unit_code": unit_map.get(r["unit"]) or r.get("unit_code_snapshot") or r["unit"],
                }
            ]
        else:
            for tu in parsed_targets:
                if tu["unit_id"] in unit_map:
                    tu["unit_code"] = unit_map[tu["unit_id"]]
        r["target_units"] = parsed_targets
        r["unit_code"] = ", ".join(tu["unit_code"] for tu in parsed_targets) or (
            unit_map.get(r["unit"]) or r.get("unit_code_snapshot") or r["unit"]
        )
        r["target_notice_period"] = notice_period_map.get(str(r.get("target_notice") or ""), "")
        r["approved_payments"] = parse_approved_payments_json(r.pop("approved_payments_json", None))
        r["is_receipt_only"] = float(r.get("amount_original") or 0) <= 0 and not (
            r.get("payment_method") or ""
        ).strip()
        r["treasury_account_name"] = (
            acc_map.get(r["treasury_account"], "") if r.get("treasury_account") else ""
        )
        r["ai_match_status"] = r.get("ai_match_status") or "Sin analizar"
        raw_ai_json = r.pop("ai_verification_json", None)
        if raw_ai_json:
            try:
                r["ai_verification"] = json.loads(raw_ai_json)
            except Exception:
                r["ai_verification"] = None
        else:
            r["ai_verification"] = None

    pending_count = int(frappe.db.count("Owner Payment Report", {"status": "Pendiente"}) or 0)
    return {"items": items, "pending_count": pending_count}


@frappe.whitelist()
def get_exchange_rate_for_date(target_date: str | None = None) -> dict[str, Any]:
    """Devuelve la tasa USD/VES (BCV) vigente igual o anterior a la fecha solicitada."""
    from condominium_management.condominium_management.doctype.exchange_rate_snapshot.exchange_rate_snapshot import (
        get_latest_exchange_rate,
    )

    resolved_date = (target_date or "").strip() or str(nowdate())
    latest = get_latest_exchange_rate(resolved_date)
    return {
        "target_date": resolved_date,
        "exchange_rate": (
            {
                "rate_date": str(latest["rate_date"]),
                "rate": float(latest["rate"]),
                "source": str(latest["source"]),
            }
            if latest
            else None
        ),
    }


@frappe.whitelist()
def get_owner_report_review_context(report_name: str) -> dict[str, Any]:
    """Devuelve contexto completo para validar un reporte: unidades cubiertas, deudas, avisos abiertos y tasa BCV."""
    from condominium_management.condominium_management.doctype.exchange_rate_snapshot.exchange_rate_snapshot import (
        get_latest_exchange_rate,
    )
    from condominium_management.services.owner_payments import parse_target_units_json

    cleaned_name = (report_name or "").strip()
    if not cleaned_name or not frappe.db.exists("Owner Payment Report", cleaned_name):
        frappe.throw(f"No se encontró el reporte '{cleaned_name}'.", frappe.DoesNotExistError)

    rep = frappe.get_doc("Owner Payment Report", cleaned_name)
    if rep.status == "Borrador":
        frappe.throw(f"No se encontró el reporte '{cleaned_name}'.", frappe.DoesNotExistError)
    targets = parse_target_units_json(rep.target_units_json)
    if not targets and rep.unit:
        targets = [{"unit_id": rep.unit, "unit_code": rep.unit_code_snapshot or rep.unit}]

    # También listar todas las unidades activas del mismo propietario (útil si el manager desea redistribuir)
    owner_active_links = frappe.get_all(
        "Unit Ownership",
        filters={"condominium_owner": rep.condominium_owner, "status": "Activo"},
        pluck="unit",
    )
    all_unit_ids = sorted({tu["unit_id"] for tu in targets} | set(owner_active_links))

    unit_rows = (
        frappe.get_all(
            "Condominium Unit",
            filters={"name": ["in", all_unit_ids]},
            fields=[
                "name",
                "unit_code",
                "tower_block",
                "status",
                "current_balance_usd",
                "current_balance_ves",
                "credit_balance_usd",
            ],
        )
        if all_unit_ids
        else []
    )
    unit_map = {u["name"]: u for u in unit_rows}

    open_notices = (
        frappe.get_all(
            "Condominium Notice",
            filters={
                "unit": ["in", all_unit_ids],
                "docstatus": 1,
                "status": ["in", ["Emitido", "Parcial"]],
                "outstanding_usd": [">", 0],
            },
            fields=["name", "unit", "period_key", "issue_date", "due_date", "total_usd", "outstanding_usd", "status"],
            order_by="due_date asc, period_key asc, name asc",
        )
        if all_unit_ids
        else []
    )
    notices_by_unit: dict[str, list[dict[str, Any]]] = {}
    for n in open_notices:
        notices_by_unit.setdefault(n["unit"], []).append(
            {
                "notice_id": n["name"],
                "period_key": n["period_key"],
                "issue_date": str(n.get("issue_date") or ""),
                "due_date": str(n.get("due_date") or ""),
                "total_usd": float(quantize_money(n.get("total_usd") or 0)),
                "outstanding_usd": float(quantize_money(n.get("outstanding_usd") or 0)),
                "status": n.get("status") or "Emitido",
            }
        )

    target_set = {tu["unit_id"] for tu in targets}
    units_context: list[dict[str, Any]] = []
    for uid in [tu["unit_id"] for tu in targets] + [u for u in all_unit_ids if u not in target_set]:
        u = unit_map.get(uid)
        if not u:
            continue
        units_context.append(
            {
                "unit_id": u["name"],
                "unit_code": u.get("unit_code") or u["name"],
                "tower_block": u.get("tower_block") or "",
                "status": u.get("status") or "Activa",
                "selected_by_owner": uid in target_set,
                "current_balance_usd": float(quantize_money(u.get("current_balance_usd") or 0)),
                "current_balance_ves": float(quantize_money(u.get("current_balance_ves") or 0)),
                "credit_balance_usd": float(quantize_money(u.get("credit_balance_usd") or 0)),
                "open_notices": notices_by_unit.get(uid, []),
            }
        )

    ref_date = str(rep.payment_date or nowdate())
    latest_rate = get_latest_exchange_rate(ref_date)

    target_notice_info = None
    if rep.target_notice:
        tn = frappe.db.get_value(
            "Condominium Notice",
            rep.target_notice,
            ["name", "unit", "period_key", "outstanding_usd", "status"],
            as_dict=True,
        )
        if tn:
            target_notice_info = {
                "notice_id": tn["name"],
                "unit_id": tn["unit"],
                "period_key": tn["period_key"],
                "outstanding_usd": float(quantize_money(tn.get("outstanding_usd") or 0)),
                "status": tn.get("status") or "",
            }

    duplicate_hash_reports: list[dict[str, Any]] = []
    if getattr(rep, "receipt_sha256", None):
        for dup in frappe.get_all(
            "Owner Payment Report",
            filters={
                "receipt_sha256": rep.receipt_sha256,
                "name": ["!=", rep.name],
                "status": ["not in", ["Anulado", "Borrador"]],
            },
            fields=["name", "status", "unit_code_snapshot", "approved_payment", "submitted_at"],
            limit=10,
        ):
            duplicate_hash_reports.append(
                {
                    "report_name": dup["name"],
                    "status": dup["status"],
                    "unit_code": dup.get("unit_code_snapshot") or "",
                    "approved_payment": dup.get("approved_payment") or "",
                    "submitted_at": str(dup.get("submitted_at") or ""),
                }
            )

    return {
        "report_name": rep.name,
        "target_notice": target_notice_info,
        "units": units_context,
        "duplicate_hash_reports": duplicate_hash_reports,
        "latest_exchange_rate": (
            {
                "rate_date": str(latest_rate["rate_date"]),
                "rate": float(latest_rate["rate"]),
                "source": str(latest_rate["source"]),
            }
            if latest_rate
            else None
        ),
    }


@frappe.whitelist()
def approve_owner_payment_report(
    report_name: str,
    treasury_account: str | None = None,
    payment_date: str | None = None,
    payment_method: str | None = None,
    currency: str | None = None,
    amount_original: float | str | None = None,
    reference_number: str | None = None,
    exchange_rate: float | str | None = None,
    allocation_mode: str = "FIFO",
    target_notice: str | None = None,
    manual_allocations: Any = None,
    unit_splits: Any = None,
    review_notes: str = "",
) -> dict[str, Any]:
    """Aprueba un reporte (1 unidad o multipropiedad), contabiliza Condominium Payment(s) en FIFO o Manual."""
    from frappe.utils import now_datetime
    from condominium_management.condominium_management.doctype.exchange_rate_snapshot.exchange_rate_snapshot import (
        get_latest_exchange_rate,
    )
    from condominium_management.services.money import ves_to_usd
    from condominium_management.services.owner_payments import (
        parse_target_units_json,
        validate_approval_payment_date,
        validate_multiproperty_splits,
        validate_owner_payment_report_input,
    )

    report = frappe.get_doc("Owner Payment Report", (report_name or "").strip())
    if report.status != "Pendiente":
        frappe.throw(
            f"El reporte {report.name} ya fue procesado (estado actual: {report.status})."
        )

    resolved_account = (treasury_account or "").strip() or (report.treasury_account or "").strip()
    if not resolved_account:
        frappe.throw("Debe seleccionar la cuenta destino en Tesorería para aprobar el comprobante.")

    acc = frappe.db.get_value(
        "Treasury Account", resolved_account, ["name", "currency", "status"], as_dict=True
    )
    if not acc or acc["status"] != "Activa":
        frappe.throw(f"La cuenta de tesorería '{resolved_account}' no existe o está inactiva.")

    resolved_date = (payment_date or "").strip() or str(report.payment_date or nowdate())
    try:
        validate_approval_payment_date(resolved_date, str(nowdate()))
    except ValueError as exc:
        frappe.throw(str(exc))

    resolved_method = (payment_method or "").strip() or (report.payment_method or "").strip()
    resolved_currency = ((currency or "").strip() or (report.currency or "").strip() or acc["currency"]).upper()
    resolved_amount_raw = (
        amount_original
        if amount_original not in (None, "", 0, "0")
        else report.amount_original
    )
    resolved_ref = (
        reference_number.strip()
        if reference_number is not None
        else (report.reference_number or "").strip()
    )
    resolved_rate = (
        exchange_rate
        if exchange_rate not in (None, "", 0, "0")
        else (report.exchange_rate or None)
    )
    if resolved_currency == "VES" and not resolved_rate:
        latest = get_latest_exchange_rate(resolved_date)
        if latest:
            resolved_rate = latest["rate"]

    try:
        validated = validate_owner_payment_report_input(
            payment_type=(
                report.payment_type
                if report.payment_type in ("Pago Total", "Abono")
                else "Pago Total"
            ),
            payment_date=resolved_date,
            payment_method=resolved_method,
            currency=resolved_currency,
            account_currency=acc["currency"],
            amount_original=resolved_amount_raw,
            exchange_rate=resolved_rate,
            reference_number=resolved_ref,
            receipt_s3_key=report.receipt_s3_key,
        )
    except ValueError as exc:
        frappe.throw(str(exc))

    note_parts = [f"Aprobado desde reporte de propietario {report.name} ({report.submitted_by_cedula})"]
    if report.owner_notes:
        note_parts.append(f"Nota propietario: {report.owner_notes}")
    if review_notes and review_notes.strip():
        note_parts.append(f"Validación: {review_notes.strip()}")
    base_notes = " · ".join(note_parts)

    parsed_splits_raw = _parse_json_arg(unit_splits) if unit_splits not in (None, "") else None
    created_payments: list[dict[str, Any]] = []
    created_payment_docs: list[Any] = []

    if isinstance(parsed_splits_raw, list) and len(parsed_splits_raw) > 0:
        # Validar que cada unidad pertenezca al reporte o a las unidades activas del propietario
        target_unit_ids = {tu["unit_id"] for tu in parse_target_units_json(report.target_units_json)}
        target_unit_ids.add(str(report.unit))
        owner_unit_ids = set(
            frappe.get_all(
                "Unit Ownership",
                filters={"condominium_owner": report.condominium_owner, "status": "Activo"},
                pluck="unit",
            )
        )
        allowed_units = target_unit_ids | owner_unit_ids

        try:
            splits = validate_multiproperty_splits(
                total_amount_original=validated.amount_original,
                splits=parsed_splits_raw,
                allowed_unit_ids=allowed_units,
            )
        except ValueError as exc:
            frappe.throw(str(exc))

        unit_code_map = get_unit_code_map(s.unit_id for s in splits)
        for sp in splits:
            pay_payload: dict[str, Any] = {
                "doctype": "Condominium Payment",
                "unit": sp.unit_id,
                "payment_date": validated.payment_date,
                "payment_method": validated.payment_method,
                "treasury_account": resolved_account,
                "currency": validated.currency,
                "amount_original": float(sp.amount_original),
                "exchange_rate": float(validated.exchange_rate) if validated.exchange_rate else None,
                "allocation_mode": sp.allocation_mode,
                "reference_number": validated.reference_number,
                "receipt_s3_key": report.receipt_s3_key or "",
                "source_payment_report": report.name,
                "notes": (
                    f"{base_notes} · Multipropiedad ({len(splits)} unidades)"
                    if len(splits) > 1
                    else base_notes
                ),
            }
            if sp.allocation_mode == "Manual" and sp.manual_allocations:
                pay_payload["allocations"] = list(sp.manual_allocations)

            pay_doc = frappe.get_doc(pay_payload)
            pay_doc.insert()
            pay_doc.submit()
            created_payment_docs.append(pay_doc)
            created_payments.append(
                {
                    "payment_name": pay_doc.name,
                    "unit_id": sp.unit_id,
                    "unit_code": unit_code_map.get(sp.unit_id, sp.unit_id),
                    "amount_original": float(pay_doc.amount_original),
                    "amount_usd": float(pay_doc.amount_usd),
                }
            )
    else:
        resolved_mode = (allocation_mode or "FIFO").strip()
        resolved_notice = (target_notice or "").strip() or (report.target_notice or "")
        parsed_manual = _parse_json_arg(manual_allocations) if manual_allocations not in (None, "") else None

        payment_payload: dict[str, Any] = {
            "doctype": "Condominium Payment",
            "unit": report.unit,
            "payment_date": validated.payment_date,
            "payment_method": validated.payment_method,
            "treasury_account": resolved_account,
            "currency": validated.currency,
            "amount_original": float(validated.amount_original),
            "exchange_rate": float(validated.exchange_rate) if validated.exchange_rate else None,
            "allocation_mode": resolved_mode,
            "reference_number": validated.reference_number,
            "receipt_s3_key": report.receipt_s3_key or "",
            "source_payment_report": report.name,
            "notes": base_notes,
        }

        if resolved_mode == "Manual":
            if isinstance(parsed_manual, list) and parsed_manual:
                payment_payload["allocations"] = [
                    {
                        "notice": str(m.get("notice") or "").strip(),
                        "allocated_usd": float(quantize_money(to_decimal(m.get("allocated_usd"), "allocated_usd"))),
                    }
                    for m in parsed_manual
                    if m.get("notice") and to_decimal(m.get("allocated_usd") or 0) > Decimal("0")
                ]
            elif resolved_notice:
                notice_out = frappe.db.get_value("Condominium Notice", resolved_notice, "outstanding_usd")
                if notice_out is None:
                    frappe.throw(f"El aviso seleccionado '{resolved_notice}' no existe.")
                payment_usd = validated.amount_usd_estimated
                if validated.currency == "VES" and validated.exchange_rate:
                    payment_usd = ves_to_usd(validated.amount_original, validated.exchange_rate)
                alloc_amt = min(quantize_money(payment_usd), quantize_money(to_decimal(notice_out)))
                if alloc_amt <= 0:
                    frappe.throw("El aviso seleccionado ya no posee saldo pendiente; usa modo FIFO.")
                payment_payload["allocations"] = [{"notice": resolved_notice, "allocated_usd": float(alloc_amt)}]
            else:
                frappe.throw("En modo Manual debes seleccionar al menos un aviso a imputar.")

        payment_doc = frappe.get_doc(payment_payload)
        payment_doc.insert()
        payment_doc.submit()
        created_payment_docs.append(payment_doc)
        unit_code = get_unit_code_map([report.unit]).get(report.unit, report.unit)
        created_payments.append(
            {
                "payment_name": payment_doc.name,
                "unit_id": report.unit,
                "unit_code": unit_code,
                "amount_original": float(payment_doc.amount_original),
                "amount_usd": float(payment_doc.amount_usd),
            }
        )

    first_payment = created_payment_docs[0]
    report.status = "Aprobado"
    report.payment_type = validated.payment_type
    report.payment_method = validated.payment_method
    report.treasury_account = resolved_account
    report.payment_date = validated.payment_date
    report.currency = validated.currency
    report.amount_original = float(validated.amount_original)
    report.exchange_rate = float(validated.exchange_rate) if validated.exchange_rate else 0
    report.amount_usd_estimated = float(validated.amount_usd_estimated)
    report.reference_number = validated.reference_number
    report.reviewed_by = frappe.session.user
    report.reviewed_at = now_datetime()
    report.review_notes = (review_notes or "").strip()
    report.approved_payment = first_payment.name
    report.approved_payments_json = json.dumps(created_payments, ensure_ascii=False)
    report.save(ignore_permissions=True)

    return {
        "report": report.as_dict(),
        "payment": first_payment.as_dict(),
        "payments": [p.as_dict() for p in created_payment_docs],
    }


@frappe.whitelist()
def reject_owner_payment_report(report_name: str, rejection_reason: str) -> dict[str, Any]:
    """Rechaza un reporte de pago de propietario exigiendo motivo, sin afectar saldos ni contabilidad."""
    from frappe.utils import now_datetime

    cleaned_reason = (rejection_reason or "").strip()
    if len(cleaned_reason) < 5:
        frappe.throw("Debes indicar un motivo de rechazo claro (mínimo 5 caracteres).")

    report = frappe.get_doc("Owner Payment Report", (report_name or "").strip())
    if report.status != "Pendiente":
        frappe.throw(
            f"El reporte {report.name} ya fue procesado (estado actual: {report.status})."
        )

    report.status = "Rechazado"
    report.rejection_reason = cleaned_reason
    report.reviewed_by = frappe.session.user
    report.reviewed_at = now_datetime()
    report.save(ignore_permissions=True)
    return report.as_dict()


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
def create_payroll_concept(
    concept_code: str,
    concept_name: str,
    concept_type: str,
    calc_mode: str = "Monto Fijo",
    default_currency: str = "USD",
    default_rate_or_amount: float | str = 0,
    affects_integral_salary: int = 0,
    notes: str | None = None,
) -> dict[str, Any]:
    doc = frappe.get_doc(
        {
            "doctype": "Payroll Concept",
            "concept_code": concept_code.strip().upper(),
            "concept_name": concept_name.strip(),
            "concept_type": concept_type,
            "calc_mode": calc_mode,
            "default_currency": default_currency.strip().upper(),
            "default_rate_or_amount": float(to_decimal(default_rate_or_amount or 0)),
            "affects_integral_salary": int(affects_integral_salary or 0),
            "is_statutory": 0,
            "is_active": 1,
            "notes": (notes or "").strip(),
        }
    )
    doc.insert()
    return doc.as_dict()


@frappe.whitelist()
def toggle_payroll_concept_active(concept_code: str, is_active: int = 1) -> dict[str, Any]:
    code = concept_code.strip().upper()
    if not frappe.db.exists("Payroll Concept", code):
        frappe.throw(f"No se encontró el concepto '{code}'.", frappe.DoesNotExistError)
    if code == "SAL_BASE" and not int(is_active or 0):
        frappe.throw("El concepto base SAL_BASE no puede desactivarse.")
    frappe.db.set_value("Payroll Concept", code, "is_active", 1 if int(is_active or 0) else 0)
    return {"concept_code": code, "is_active": 1 if int(is_active or 0) else 0}


@frappe.whitelist()
def list_workers(status: str | None = "Activo") -> dict[str, Any]:
    filters: dict[str, Any] = {}
    if status and status.strip().lower() not in ("todos", "all", "*"):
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
            "phone",
            "email",
            "bank_account_info",
            "pay_frequency",
            "salary_currency",
            "base_salary_monthly",
            "cestaticket_monthly_usd",
            "profit_sharing_days_override",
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
def get_worker_detail(worker_code: str) -> dict[str, Any]:
    worker = frappe.get_doc("Condominium Worker", resolve_worker_id(worker_code))
    settings = frappe.get_single("Condominium Settings")
    params = get_lottt_params_from_settings(settings)
    latest = get_latest_exchange_rate(nowdate())
    rate = to_decimal(latest["rate"]) if latest else None

    daily_integral_usd = 0.0
    daily_base_usd = 0.0
    completed_years = 0
    try:
        base_usd = worker.get_base_monthly_usd(exchange_rate_usd_ves=rate, as_of_date=nowdate())
        bonuses_usd = get_worker_monthly_integral_bonuses_usd(worker, rate)
        completed_years = compute_completed_service_years(worker.hire_date, nowdate())
        integral = compute_integral_daily_salary(
            base_monthly_usd=base_usd,
            completed_years=completed_years,
            params=params,
            profit_sharing_days_override=int(worker.profit_sharing_days_override or 0),
            monthly_integral_bonuses_usd=bonuses_usd,
        )
        daily_integral_usd = float(integral.daily_integral_usd)
        daily_base_usd = float(integral.daily_base_usd)
    except Exception:
        pass

    history = list_worker_salary_history(worker.name)["items"]
    return {
        "worker": worker.as_dict(),
        "completed_years": completed_years,
        "daily_base_salary_usd": daily_base_usd,
        "daily_integral_salary_usd": daily_integral_usd,
        "salary_history": history,
    }


@frappe.whitelist()
def update_worker(
    worker_code: str,
    full_name: str | None = None,
    cedula: str | None = None,
    position: str | None = None,
    hire_date: str | None = None,
    status: str | None = None,
    pay_frequency: str | None = None,
    cestaticket_monthly_usd: float | str | None = None,
    profit_sharing_days_override: int | None = None,
    phone: str | None = None,
    email: str | None = None,
    bank_account_info: str | None = None,
    notes: str | None = None,
    concepts: Any = None,
) -> dict[str, Any]:
    doc = frappe.get_doc("Condominium Worker", resolve_worker_id(worker_code))
    if doc.status == "Liquidado":
        frappe.throw("No se puede editar la ficha de un trabajador ya liquidado.")
    if full_name is not None:
        doc.full_name = full_name
    if cedula is not None:
        doc.cedula = cedula
    if position is not None:
        doc.position = position
    if hire_date is not None and str(hire_date).strip():
        doc.hire_date = hire_date
    if status is not None and status in ("Activo", "Inactivo"):
        doc.status = status
    if pay_frequency is not None and pay_frequency in ("Quincenal", "Mensual"):
        doc.pay_frequency = pay_frequency
    if cestaticket_monthly_usd is not None and str(cestaticket_monthly_usd) != "":
        doc.cestaticket_monthly_usd = float(to_decimal(cestaticket_monthly_usd))
    if profit_sharing_days_override is not None and str(profit_sharing_days_override) != "":
        doc.profit_sharing_days_override = int(profit_sharing_days_override)
    if phone is not None:
        doc.phone = phone
    if email is not None:
        doc.email = email
    if bank_account_info is not None:
        doc.bank_account_info = bank_account_info
    if notes is not None:
        doc.notes = notes
    if concepts is not None and concepts != "":
        parsed = _parse_json_arg(concepts)
        if not isinstance(parsed, list):
            frappe.throw("El parámetro 'concepts' debe ser una lista.")
        doc.set("concepts", [])
        for row in parsed:
            if not row.get("concept"):
                continue
            doc.append(
                "concepts",
                {
                    "concept": row["concept"],
                    "currency": row.get("currency") or "USD",
                    "rate_or_amount": float(to_decimal(row.get("rate_or_amount") or 0)),
                    "prorate_by_frequency": int(row.get("prorate_by_frequency", 1)),
                    "is_active": int(row.get("is_active", 1)),
                },
            )
    doc.save()
    return doc.as_dict()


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
    adjustments: Any = None,
) -> dict[str, Any]:
    parsed_workers = _parse_json_arg(worker_codes) if isinstance(worker_codes, str) and worker_codes.strip().startswith("[") else worker_codes
    parsed_adj = _parse_json_arg(adjustments) if isinstance(adjustments, str) and adjustments.strip() else adjustments
    result, meta = compute_payroll_run_preview_for_site(
        period_key=period_key,
        pay_frequency=pay_frequency,
        as_of_date=as_of_date,
        exchange_rate_usd_ves=exchange_rate_usd_ves,
        worker_codes=parsed_workers,
        include_employer_contributions_in_expense=bool(int(include_employer_contributions_in_expense)),
        include_provisions_in_expense=bool(int(include_provisions_in_expense)),
        adjustments=parsed_adj,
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
    adjustments: Any = None,
    submit: int = 0,
) -> dict[str, Any]:
    parsed_workers = _parse_json_arg(worker_codes) if isinstance(worker_codes, str) and worker_codes.strip().startswith("[") else worker_codes
    parsed_adj = _parse_json_arg(adjustments) if isinstance(adjustments, str) and adjustments.strip() else adjustments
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
        "adjustments_json": json.dumps(parsed_adj, ensure_ascii=False) if parsed_adj else "",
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
def get_payroll_run_detail(payroll_run_name: str) -> dict[str, Any]:
    """Devuelve la corrida de nómina, sus recibos individuales (Slips) con ítems y los desembolsos vinculados."""
    if not payroll_run_name or not frappe.db.exists("Condominium Payroll Run", payroll_run_name):
        frappe.throw(f"No se encontró la corrida de nómina '{payroll_run_name}'.", frappe.DoesNotExistError)
    run = frappe.get_doc("Condominium Payroll Run", payroll_run_name)

    slip_names = frappe.get_all(
        "Condominium Payroll Slip",
        filters={"payroll_run": run.name},
        pluck="name",
        order_by="worker_name asc",
    )
    w_map = get_worker_code_map(r.worker for r in (run.lines or []))
    slips: list[dict[str, Any]] = []
    for s_name in slip_names:
        sdoc = frappe.get_doc("Condominium Payroll Slip", s_name)
        s_dict = sdoc.as_dict()
        info = w_map.get(sdoc.worker, {})
        s_dict["worker_code"] = info.get("worker_code", sdoc.worker)
        slips.append(s_dict)

    disbursements = frappe.get_all(
        "Treasury Movement",
        filters={
            "reference_doctype": "Condominium Payroll Run",
            "reference_name": run.name,
        },
        fields=[
            "name",
            "movement_date",
            "source_account",
            "source_currency",
            "source_amount",
            "exchange_rate",
            "amount_usd",
            "payroll_slip",
            "statutory_entity",
            "reference_number",
            "notes",
            "docstatus",
        ],
        order_by="movement_date desc, creation desc",
    )
    acc_map = get_account_name_map(d.get("source_account") for d in disbursements)
    for d in disbursements:
        d["source_account_name"] = acc_map.get(d["source_account"], "") if d.get("source_account") else ""

    return {
        "payroll_run": run.as_dict(),
        "slips": slips,
        "disbursements": disbursements,
    }


@frappe.whitelist()
def cancel_payroll_disbursement(movement_name: str) -> dict[str, Any]:
    """Revierte un desembolso de nómina o pago parafiscal y resincroniza saldos de corrida, recibos y gasto."""
    if not movement_name or not frappe.db.exists("Treasury Movement", movement_name):
        frappe.throw(f"No se encontró el desembolso '{movement_name}'.", frappe.DoesNotExistError)
    tm = frappe.get_doc("Treasury Movement", movement_name)
    if tm.reference_doctype not in ("Condominium Payroll Run", "Statutory Obligation"):
        frappe.throw("Este movimiento no corresponde a un desembolso de nómina ni a un pago parafiscal.")
    if tm.docstatus != 1:
        frappe.throw("Solo se pueden revertir desembolsos aprobados.")
    tm.cancel()
    return {"cancelled": True, "name": tm.name}


@frappe.whitelist()
def download_payroll_slip_pdf(slip_name: str) -> None:
    """Descarga el Recibo de Pago de Nómina en PDF (Art. 106 LOTTT)."""
    filename, pdf_bytes = generate_payroll_slip_pdf_bytes(slip_name)
    frappe.local.response.filename = filename
    frappe.local.response.filecontent = pdf_bytes
    frappe.local.response.type = "download"
    return None


@frappe.whitelist()
def get_statutory_obligations_summary(period_key: str | None = None) -> dict[str, Any]:
    """Calcula retenciones y aportes patronales devengados vs. pagados por ente (IVSS, RPE, FAOV)."""
    slip_filters: dict[str, Any] = {"docstatus": 1}
    if period_key:
        slip_filters["period_key"] = period_key.strip()
    slip_names = frappe.get_all("Condominium Payroll Slip", filters=slip_filters, pluck="name")

    buckets: dict[str, dict[str, Any]] = {
        "IVSS": {"entity": "IVSS", "label": "Seguro Social Obligatorio (IVSS)", "employee_usd": ZERO, "employer_usd": ZERO, "accrued_usd": ZERO, "paid_usd": ZERO},
        "RPE": {"entity": "RPE", "label": "Régimen Prestacional de Empleo (RPE)", "employee_usd": ZERO, "employer_usd": ZERO, "accrued_usd": ZERO, "paid_usd": ZERO},
        "FAOV": {"entity": "FAOV", "label": "Fondo Ahorro Vivienda (FAOV / BANAVIH)", "employee_usd": ZERO, "employer_usd": ZERO, "accrued_usd": ZERO, "paid_usd": ZERO},
    }
    if slip_names:
        items = frappe.get_all(
            "Condominium Payroll Slip Item",
            filters={"parent": ["in", slip_names], "concept": ["in", ["IVSS_EMP", "IVSS_PAT", "RPE_EMP", "RPE_PAT", "FAOV_EMP", "FAOV_PAT"]]},
            fields=["concept", "amount_usd"],
        )
        for row in items:
            code = str(row.get("concept") or "").upper()
            amt = quantize_money(to_decimal(row.get("amount_usd") or 0))
            if code.startswith("IVSS_"):
                b = buckets["IVSS"]
            elif code.startswith("RPE_"):
                b = buckets["RPE"]
            elif code.startswith("FAOV_"):
                b = buckets["FAOV"]
            else:
                continue
            if code.endswith("_EMP"):
                b["employee_usd"] = quantize_money(b["employee_usd"] + amt)
            else:
                b["employer_usd"] = quantize_money(b["employer_usd"] + amt)
            b["accrued_usd"] = quantize_money(b["accrued_usd"] + amt)

    tm_filters: dict[str, Any] = {"docstatus": 1, "statutory_entity": ["in", ["IVSS", "RPE", "FAOV", "Parafiscales"]]}
    if period_key:
        run_names = frappe.get_all("Condominium Payroll Run", filters={"period_key": period_key.strip(), "docstatus": 1}, pluck="name")
        if run_names:
            tm_filters["reference_name"] = ["in", run_names]
        else:
            tm_filters["name"] = ["in", ["__none__"]]

    payments = frappe.get_all(
        "Treasury Movement",
        filters=tm_filters,
        fields=[
            "name",
            "movement_date",
            "statutory_entity",
            "source_account",
            "source_currency",
            "source_amount",
            "exchange_rate",
            "amount_usd",
            "reference_doctype",
            "reference_name",
            "reference_number",
            "notes",
        ],
        order_by="movement_date desc, creation desc",
    )
    acc_map = get_account_name_map(p.get("source_account") for p in payments)
    unallocated_paid = ZERO
    for p in payments:
        p["source_account_name"] = acc_map.get(p["source_account"], "") if p.get("source_account") else ""
        paid_u = quantize_money(to_decimal(_movement_usd_value(p)))
        p["amount_usd"] = float(paid_u)
        ent = str(p.get("statutory_entity") or "")
        if ent in buckets:
            buckets[ent]["paid_usd"] = quantize_money(buckets[ent]["paid_usd"] + paid_u)
        else:
            unallocated_paid = quantize_money(unallocated_paid + paid_u)

    entities_out = []
    tot_accrued = ZERO
    tot_paid = ZERO
    for key in ("IVSS", "RPE", "FAOV"):
        b = buckets[key]
        pending = quantize_money(max(ZERO, b["accrued_usd"] - b["paid_usd"]))
        tot_accrued = quantize_money(tot_accrued + b["accrued_usd"])
        tot_paid = quantize_money(tot_paid + b["paid_usd"])
        entities_out.append(
            {
                "entity": b["entity"],
                "label": b["label"],
                "employee_usd": float(b["employee_usd"]),
                "employer_usd": float(b["employer_usd"]),
                "accrued_usd": float(b["accrued_usd"]),
                "paid_usd": float(b["paid_usd"]),
                "pending_usd": float(pending),
            }
        )

    tot_paid = quantize_money(tot_paid + unallocated_paid)
    tot_pending = quantize_money(max(ZERO, tot_accrued - tot_paid))
    return {
        "period_key": period_key,
        "entities": entities_out,
        "totals": {
            "accrued_usd": float(tot_accrued),
            "paid_usd": float(tot_paid),
            "pending_usd": float(tot_pending),
        },
        "payments": payments,
    }


@frappe.whitelist()
def pay_statutory_obligation(
    entity: str,
    treasury_account: str,
    amount_original: float | str,
    payroll_run_name: str | None = None,
    movement_date: str | None = None,
    exchange_rate: float | str | None = None,
    reference_number: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Registra el pago a un ente parafiscal (IVSS / RPE / FAOV) cerrando 2.1.03 contra Banco USD/VES."""
    ent = (entity or "").strip().upper()
    if ent == "PARAFISCALES":
        ent = "Parafiscales"
    if ent not in ("IVSS", "RPE", "FAOV", "Parafiscales"):
        frappe.throw("Ente parafiscal inválido. Usa IVSS, RPE, FAOV o Parafiscales.")

    acc_id = resolve_account_id(treasury_account, required=True)
    acc = frappe.db.get_value("Treasury Account", acc_id, ["currency", "status"], as_dict=True)
    if not acc or acc["status"] != "Activa":
        frappe.throw(f"La cuenta '{treasury_account}' no existe o está inactiva.")

    amt_orig = quantize_money(to_decimal(amount_original, "amount_original"))
    if amt_orig <= ZERO:
        frappe.throw("El monto a desembolsar debe ser mayor a cero.")

    resolved_date = movement_date or nowdate()
    rate_dec = to_decimal(exchange_rate or 0)
    if acc["currency"] == "VES":
        if rate_dec <= ZERO:
            latest = get_latest_exchange_rate(resolved_date)
            if latest:
                rate_dec = to_decimal(latest["rate"])
        if rate_dec <= ZERO:
            frappe.throw("Se requiere tasa USD/VES para desembolsar parafiscales en VES.")
        amt_usd = ves_to_usd(amt_orig, rate_dec)
    else:
        amt_usd = amt_orig

    ref_dt = "Statutory Obligation"
    ref_name = ent
    if payroll_run_name and payroll_run_name.strip():
        if not frappe.db.exists("Condominium Payroll Run", payroll_run_name.strip()):
            frappe.throw(f"No se encontró la corrida de nómina '{payroll_run_name}'.")
        ref_dt = "Condominium Payroll Run"
        ref_name = payroll_run_name.strip()

    tm = frappe.get_doc(
        {
            "doctype": "Treasury Movement",
            "movement_date": resolved_date,
            "movement_type": "Egreso",
            "source_account": acc_id,
            "source_amount": float(amt_orig),
            "exchange_rate": float(quantize_rate(rate_dec)) if rate_dec > ZERO else 0,
            "amount_usd": float(amt_usd),
            "statutory_entity": ent,
            "reference_doctype": ref_dt,
            "reference_name": ref_name,
            "reference_number": (reference_number or "").strip(),
            "notes": (notes or "").strip() or f"Pago aporte/retención parafiscal {ent}",
        }
    )
    tm.insert()
    tm.submit()
    return {"treasury_movement": tm.as_dict()}


@frappe.whitelist()
def preview_worker_settlement(
    worker_code: str,
    termination_date: str | None = None,
    exchange_rate_usd_ves: float | str | None = None,
    fund: str | None = None,
    termination_reason: str = "Renuncia",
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
    monthly_bonuses_usd = get_worker_monthly_integral_bonuses_usd(worker, rate)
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
        monthly_integral_bonuses_usd=monthly_bonuses_usd,
        profit_sharing_days_override=int(worker.profit_sharing_days_override or 0),
        available_fund_cash_usd=fund_cash,
        params=params,
        termination_reason=termination_reason or "Renuncia",
    )
    return {
        "worker_code": worker.worker_code,
        "full_name": worker.full_name,
        "termination_date": resolved_date,
        "termination_reason": res.termination_reason,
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
        "indemnification_usd": str(res.indemnification_usd),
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
    termination_reason: str = "Renuncia",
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
        termination_reason=termination_reason or "Renuncia",
        notes=notes or f"Liquidación final LOTTT ({termination_reason or 'Renuncia'})",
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
    reference_period: str | None = None,
    termination_reason: str | None = None,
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
            "reference_period": (reference_period or "").strip().upper(),
            "termination_reason": (termination_reason or "Renuncia").strip() or "Renuncia",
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
def cancel_labor_liability_movement(movement_name: str) -> dict[str, Any]:
    """Revierte un movimiento de pasivo laboral LOTTT (cancelando primero su desembolso si existe)."""
    if not movement_name or not frappe.db.exists("Labor Liability Movement", movement_name):
        frappe.throw(f"No se encontró el movimiento laboral '{movement_name}'.", frappe.DoesNotExistError)
    doc = frappe.get_doc("Labor Liability Movement", movement_name)
    if doc.docstatus != 1:
        frappe.throw("Solo se pueden revertir movimientos laborales aprobados.")
    if doc.treasury_movement:
        tm_status = frappe.db.get_value("Treasury Movement", doc.treasury_movement, "docstatus")
        if tm_status == 1:
            tm_doc = frappe.get_doc("Treasury Movement", doc.treasury_movement)
            tm_doc.flags.ignore_links = True
            tm_doc.cancel()
    doc.reload()
    doc.cancel()
    return {"cancelled": True, "name": doc.name}


@frappe.whitelist()
def download_labor_settlement_pdf(movement_name: str) -> None:
    """Descarga la Planilla / Finiquito de Liquidación Final LOTTT en PDF."""
    filename, pdf_bytes = generate_labor_settlement_pdf_bytes(movement_name)
    frappe.local.response.filename = filename
    frappe.local.response.filecontent = pdf_bytes
    frappe.local.response.type = "download"
    return None


def _compute_batch_labor_provision_rows(
    movement_type: str,
    movement_date: str,
    reference_period: str | None = None,
    annual_interest_rate: float | str | None = None,
    days_applied: int = 0,
) -> dict[str, Any]:
    if movement_type not in ("Provisión Trimestral", "Intereses Prestaciones", "Días Adicionales"):
        frappe.throw("La generación en lote solo aplica a Provisión Trimestral, Intereses Prestaciones o Días Adicionales.")

    resolved_date = movement_date or nowdate()
    settings = frappe.get_single("Condominium Settings")
    params = get_lottt_params_from_settings(settings)
    latest = get_latest_exchange_rate(resolved_date)
    rate = to_decimal(latest["rate"]) if latest else None
    ann_rate = to_decimal(annual_interest_rate or settings.get("lottt_annual_interest_rate") or 0)

    worker_names = frappe.get_all(
        "Condominium Worker",
        filters={"status": "Activo"},
        pluck="name",
        order_by="worker_code asc",
    )
    items: list[dict[str, Any]] = []
    total_usd = ZERO
    eligible_count = 0

    for w_name in worker_names:
        w = frappe.get_doc("Condominium Worker", w_name)
        if str(w.hire_date) > str(resolved_date):
            continue
        completed_years = compute_completed_service_years(w.hire_date, resolved_date)
        ref_p = (reference_period or "").strip().upper() or derive_default_reference_period(
            movement_type, resolved_date, completed_years
        )
        existing = frappe.db.get_value(
            "Labor Liability Movement",
            {"worker": w.name, "movement_type": movement_type, "reference_period": ref_p, "docstatus": 1},
            "name",
        )
        base_usd = w.get_base_monthly_usd(exchange_rate_usd_ves=rate, as_of_date=resolved_date)
        bonuses_usd = get_worker_monthly_integral_bonuses_usd(w, rate)
        integral = compute_integral_daily_salary(
            base_monthly_usd=base_usd,
            completed_years=completed_years,
            params=params,
            profit_sharing_days_override=int(w.profit_sharing_days_override or 0),
            monthly_integral_bonuses_usd=bonuses_usd,
        )

        amount_usd = ZERO
        eff_days = int(days_applied or 0)
        skip_reason = f"Ya registrado en {ref_p} ({existing})" if existing else ""

        if not skip_reason:
            if movement_type == "Provisión Trimestral":
                eff_days = eff_days or params.guarantee_days_per_quarter
                amount_usd = calculate_quarterly_guarantee(integral.daily_integral_usd, eff_days)
            elif movement_type == "Días Adicionales":
                calc_days, calc_amt = calculate_additional_seniority_amount(
                    integral.daily_integral_usd,
                    completed_years,
                    days_per_year=params.additional_days_per_year,
                    max_days=params.max_additional_days,
                )
                eff_days = eff_days or calc_days
                if eff_days <= 0:
                    skip_reason = f"Aún no acumula días adicionales ({completed_years} año(s))"
                else:
                    amount_usd = quantize_money(integral.daily_integral_usd * to_decimal(eff_days))
            elif movement_type == "Intereses Prestaciones":
                eff_days = eff_days or 30
                net_guar = quantize_money(
                    max(ZERO, to_decimal(w.accumulated_guarantee_usd) - to_decimal(w.accumulated_advances_usd))
                )
                amount_usd = calculate_prestaciones_interest(net_guar, ann_rate, eff_days)
                if amount_usd <= ZERO:
                    skip_reason = "Garantía neta o tasa de interés BCV en cero"

        eligible = not skip_reason and amount_usd > ZERO
        if eligible:
            eligible_count += 1
            total_usd = quantize_money(total_usd + amount_usd)

        items.append(
            {
                "worker": w.name,
                "worker_code": w.worker_code,
                "full_name": w.full_name,
                "completed_years": completed_years,
                "reference_period": ref_p,
                "daily_integral_usd": float(integral.daily_integral_usd),
                "days_applied": eff_days,
                "amount_usd": float(amount_usd),
                "eligible": eligible,
                "skip_reason": skip_reason,
            }
        )

    return {
        "movement_type": movement_type,
        "movement_date": resolved_date,
        "annual_interest_rate": float(ann_rate),
        "eligible_count": eligible_count,
        "total_usd": float(total_usd),
        "items": items,
    }


@frappe.whitelist()
def preview_batch_labor_provision(
    movement_type: str,
    movement_date: str | None = None,
    reference_period: str | None = None,
    annual_interest_rate: float | str | None = None,
    days_applied: int = 0,
) -> dict[str, Any]:
    return _compute_batch_labor_provision_rows(
        movement_type=movement_type,
        movement_date=movement_date or nowdate(),
        reference_period=reference_period,
        annual_interest_rate=annual_interest_rate,
        days_applied=int(days_applied or 0),
    )


@frappe.whitelist()
def run_batch_labor_provision(
    movement_type: str,
    movement_date: str | None = None,
    reference_period: str | None = None,
    annual_interest_rate: float | str | None = None,
    days_applied: int = 0,
    notes: str | None = None,
) -> dict[str, Any]:
    preview = _compute_batch_labor_provision_rows(
        movement_type=movement_type,
        movement_date=movement_date or nowdate(),
        reference_period=reference_period,
        annual_interest_rate=annual_interest_rate,
        days_applied=int(days_applied or 0),
    )
    created: list[str] = []
    for row in preview["items"]:
        if not row["eligible"]:
            continue
        res = create_labor_liability_movement(
            worker_code=row["worker"],
            movement_type=movement_type,
            movement_date=preview["movement_date"],
            amount_usd=row["amount_usd"],
            days_applied=row["days_applied"],
            annual_interest_rate=preview["annual_interest_rate"],
            reference_period=row["reference_period"],
            notes=notes or f"Generación en lote ({movement_type} · {row['reference_period']})",
            submit=1,
        )
        created.append(res["name"])
    return {
        **preview,
        "created_count": len(created),
        "created_movements": created,
    }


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
            "reference_period",
            "termination_reason",
            "days_applied",
            "daily_integral_salary_usd",
            "amount_usd",
            "indemnification_usd",
            "selected_regime",
            "funding_shortfall_usd",
            "treasury_account",
            "treasury_movement",
            "docstatus",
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


# ---------------------------------------------------------------------------
# Contabilidad General ERPNext (Libro Mayor USD + Multi-Moneda VES)
# ---------------------------------------------------------------------------


@frappe.whitelist()
def get_accounting_status() -> dict[str, Any]:
    """Inicializa (si hace falta) y devuelve el estado de la contabilidad ERPNext del condominio."""
    company = ensure_erpnext_accounting_ready()
    return {
        "company": company,
        "default_currency": frappe.db.get_value("Company", company, "default_currency") or "USD",
        "accounting_locked_until": get_accounting_lock_date(),
        "accounts_count": frappe.db.count("Account", {"company": company}),
        "journal_entries_count": frappe.db.count("Journal Entry", {"company": company, "docstatus": 1}),
        "gl_entries_count": frappe.db.count("GL Entry", {"company": company, "is_cancelled": 0}),
    }


@frappe.whitelist()
def set_accounting_lock_date(lock_date: str | None = None) -> dict[str, Any]:
    """Fija o libera la fecha de bloqueo de período contable (`accounting_locked_until`)."""
    cleaned = (lock_date or "").strip()
    warnings: list[str] = []
    if cleaned:
        from frappe.utils import getdate

        cleaned = str(getdate(cleaned))
        try:
            reval = _preview_ves_revaluation(as_of_date=cleaned)
            if reval.get("has_adjustments"):
                warnings.append(
                    f"Existen cuentas VES con diferencial cambiario sin revaluar al {cleaned} "
                    f"(ajuste neto estimado: US$ {float(reval.get('net_diff_usd') or 0):.2f}). "
                    "Si deseas revaluar esa fecha, libera el bloqueo temporalmente y ejecuta 'Revaluar VES'."
                )
        except Exception:
            pass
    frappe.db.set_single_value("Condominium Settings", "accounting_locked_until", cleaned or None)
    return {
        "accounting_locked_until": cleaned or None,
        "warnings": warnings,
        "message": (
            f"Período contable bloqueado hasta {cleaned}."
            if cleaned
            else "Bloqueo de período contable liberado."
        ),
    }


@frappe.whitelist()
def list_chart_of_accounts(as_of_date: str | None = None) -> dict[str, Any]:
    return list_chart_of_accounts_with_balances(as_of_date=as_of_date)


@frappe.whitelist()
def create_accounting_account(
    parent_account: str,
    account_name: str,
    account_currency: str = "USD",
    account_number: str | None = None,
) -> dict[str, Any]:
    return _create_custom_accounting_account(
        parent_account=parent_account,
        account_name=account_name,
        account_currency=account_currency,
        account_number=account_number,
    )


@frappe.whitelist()
def toggle_accounting_account_disabled(account_name: str, disabled: int = 1) -> dict[str, Any]:
    return _toggle_accounting_account_disabled(
        account_name=account_name,
        disabled=bool(int(disabled or 0)),
    )


@frappe.whitelist()
def get_account_ledger(
    account: str,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict[str, Any]:
    return _get_account_ledger(account=account, from_date=from_date, to_date=to_date)


@frappe.whitelist()
def get_accounting_reconciliation_health(as_of_date: str | None = None) -> dict[str, Any]:
    return _get_accounting_reconciliation_health(as_of_date=as_of_date)


@frappe.whitelist()
def preview_fiscal_year_close(fiscal_year: int) -> dict[str, Any]:
    return _preview_fiscal_year_close(fiscal_year=int(fiscal_year))


@frappe.whitelist()
def post_fiscal_year_close(fiscal_year: int, lock_period: int = 1) -> dict[str, Any]:
    return _post_fiscal_year_close(
        fiscal_year=int(fiscal_year),
        lock_period=bool(int(lock_period or 0)),
    )


@frappe.whitelist()
def get_trial_balance(from_date: str | None = None, to_date: str | None = None) -> dict[str, Any]:
    stmts = get_financial_statements(from_date=from_date, to_date=to_date)
    return {
        "company": stmts["company"],
        "currency": stmts["currency"],
        **stmts["trial_balance"],
    }


@frappe.whitelist()
def get_balance_sheet(as_of_date: str | None = None) -> dict[str, Any]:
    stmts = get_financial_statements(from_date=None, to_date=as_of_date)
    return {
        "company": stmts["company"],
        "currency": stmts["currency"],
        **stmts["balance_sheet"],
    }


@frappe.whitelist()
def get_income_statement(from_date: str | None = None, to_date: str | None = None) -> dict[str, Any]:
    stmts = get_financial_statements(from_date=from_date, to_date=to_date)
    return {
        "company": stmts["company"],
        "currency": stmts["currency"],
        **stmts["income_statement"],
    }


@frappe.whitelist()
def list_journal_entries(
    from_date: str | None = None,
    to_date: str | None = None,
    voucher_type: str | None = None,
    search: str | None = None,
    source_module: str | None = None,
    include_cancelled: int = 1,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    return list_journal_entries_for_company(
        from_date=from_date,
        to_date=to_date,
        voucher_type=voucher_type,
        search=search,
        source_module=source_module,
        include_cancelled=bool(int(include_cancelled if include_cancelled is not None else 1)),
        limit=int(limit or 100),
        offset=int(offset or 0),
    )


@frappe.whitelist()
def get_journal_entry(entry_name: str) -> dict[str, Any]:
    if not entry_name or not frappe.db.exists("Journal Entry", entry_name):
        frappe.throw(f"No se encontró el asiento contable '{entry_name}'.", frappe.DoesNotExistError)
    je = frappe.get_doc("Journal Entry", entry_name)
    return {
        "name": je.name,
        "company": je.company,
        "posting_date": str(je.posting_date),
        "voucher_type": je.voucher_type,
        "multi_currency": int(je.multi_currency or 0),
        "total_debit": float(je.total_debit or 0),
        "total_credit": float(je.total_credit or 0),
        "cheque_no": je.cheque_no or "",
        "user_remark": je.user_remark or "",
        "docstatus": int(je.docstatus),
        "accounts": [
            {
                "account": row.account,
                "account_currency": row.account_currency or "USD",
                "exchange_rate": float(row.exchange_rate or 1),
                "debit_in_account_currency": float(row.debit_in_account_currency or 0),
                "credit_in_account_currency": float(row.credit_in_account_currency or 0),
                "debit": float(row.debit or 0),
                "credit": float(row.credit or 0),
                "user_remark": row.user_remark or "",
            }
            for row in je.accounts
        ],
    }


@frappe.whitelist()
def create_manual_journal_entry(
    posting_date: str,
    user_remark: str,
    lines: Any,
    exchange_rate_ves_per_usd: float | str | None = None,
    allow_controlled_accounts: int = 0,
) -> dict[str, Any]:
    parsed_lines = _parse_json_arg(lines)
    if not isinstance(parsed_lines, list):
        frappe.throw("El parámetro 'lines' debe ser una lista de líneas contables.")
    return _create_manual_je(
        posting_date=posting_date,
        user_remark=user_remark,
        lines=parsed_lines,
        exchange_rate_ves_per_usd=exchange_rate_ves_per_usd,
        allow_controlled_accounts=bool(int(allow_controlled_accounts or 0)),
    )


@frappe.whitelist()
def cancel_journal_entry(entry_name: str) -> dict[str, Any]:
    if not entry_name or not frappe.db.exists("Journal Entry", entry_name):
        frappe.throw(f"No se encontró el asiento contable '{entry_name}'.", frappe.DoesNotExistError)
    for dt, fieldname in LINKED_JE_DOCTYPES:
        linked = frappe.db.get_value(dt, {fieldname: entry_name}, "name")
        if linked:
            frappe.throw(
                f"Este asiento pertenece al documento {dt} ({linked}). "
                "Reviértelo desde su módulo origen para mantener la integridad operativa y contable."
            )
    je = frappe.get_doc("Journal Entry", entry_name)
    if je.docstatus != 1:
        frappe.throw("Solo se pueden revertir asientos contables aprobados.")
    je.cancel()
    return {"cancelled": True, "name": je.name}


@frappe.whitelist()
def export_accounting_report(
    report_type: str,
    file_format: str = "xlsx",
    from_date: str | None = None,
    to_date: str | None = None,
    account: str | None = None,
    search: str | None = None,
    source_module: str | None = None,
    include_cancelled: int = 1,
) -> None:
    """Exporta Estados Financieros, Libro Diario o Mayor Analítico en CSV o XLSX."""
    rtype = (report_type or "").strip().lower()
    fmt = (file_format or "xlsx").strip().lower()
    if fmt not in ("csv", "xlsx"):
        frappe.throw("Formato de exportación inválido. Usa 'csv' o 'xlsx'.")

    if rtype in ("financial_statements", "trial_balance", "balance_sheet", "income_statement"):
        data = get_financial_statements(from_date=from_date, to_date=to_date)
    elif rtype == "journal_entries":
        data = list_journal_entries_for_company(
            from_date=from_date,
            to_date=to_date,
            search=search,
            source_module=source_module,
            include_cancelled=bool(int(include_cancelled if include_cancelled is not None else 1)),
            limit=500,
            offset=0,
        )
    elif rtype == "account_ledger":
        if not account:
            frappe.throw("El parámetro 'account' es obligatorio para exportar el Mayor Analítico.")
        data = _get_account_ledger(account=account, from_date=from_date, to_date=to_date)
    else:
        frappe.throw(
            "report_type inválido. Usa: financial_statements, trial_balance, balance_sheet, "
            "income_statement, journal_entries o account_ledger."
        )

    sheets = accounting_report_to_workbook_sheets(rtype, data)
    suffix = to_date or nowdate()
    if fmt == "csv":
        content = export_rows_to_csv(sheets[0].columns, sheets[0].rows, include_bom=True)
        filename = f"contabilidad_{rtype}_{suffix}.csv"
    else:
        content = export_sheets_to_xlsx(sheets)
        filename = f"contabilidad_{rtype}_{suffix}.xlsx"

    frappe.local.response.filename = filename
    frappe.local.response.filecontent = content
    frappe.local.response.type = "download"
    return None


@frappe.whitelist()
def preview_ves_revaluation(
    as_of_date: str | None = None,
    exchange_rate_ves_per_usd: float | str | None = None,
) -> dict[str, Any]:
    return _preview_ves_revaluation(
        as_of_date=as_of_date,
        exchange_rate_ves_per_usd=exchange_rate_ves_per_usd,
    )


@frappe.whitelist()
def post_ves_revaluation(
    as_of_date: str | None = None,
    exchange_rate_ves_per_usd: float | str | None = None,
) -> dict[str, Any]:
    return _post_ves_revaluation(
        as_of_date=as_of_date,
        exchange_rate_ves_per_usd=exchange_rate_ves_per_usd,
    )


# ---------------------------------------------------------------------------
# Asistente de Inteligencia Artificial y Copiloto Lateral (solo condo-panel)
# ---------------------------------------------------------------------------


def _safe_get_site_ai_status() -> dict[str, Any]:
    from condominium_management.services.ai_billing import (
        DEFAULT_BASE_MONTHLY_TOKENS,
        current_vet_period_key,
    )
    from condominium_management.services.ai_provider import get_site_ai_status

    try:
        return get_site_ai_status()
    except Exception:
        return {
            "configured": False,
            "enabled": False,
            "available": False,
            "daily_limit": 500,
            "used_today": 0,
            "remaining_today": 0,
            "period_key": current_vet_period_key(),
            "base_tokens_limit": DEFAULT_BASE_MONTHLY_TOKENS,
            "base_tokens_used": 0,
            "base_tokens_remaining": DEFAULT_BASE_MONTHLY_TOKENS,
            "base_usage_percent": 0.0,
            "base_alert_level": "none",
            "extra_budget_cap_usd": 0.0,
            "extra_spend_usd": 0.0,
            "extra_spend_exact_usd": 0.0,
            "extra_remaining_usd": 0.0,
            "extra_usage_percent": 0.0,
            "extra_alert_level": "disabled",
            "can_use_extra_budget": False,
            "iva_rate": 0.16,
            "estimated_extra_iva_usd": 0.0,
            "estimated_extra_total_usd": 0.0,
            "requests_count": 0,
        }


def _read_optional_uploaded_file() -> tuple[bytes | None, str]:
    req = getattr(frappe.local, "request", None)
    uploaded = req.files.get("file") if (req and getattr(req, "files", None)) else None
    if uploaded is None:
        return None, ""
    return uploaded.read(), (getattr(uploaded, "filename", "") or "adjunto")


@frappe.whitelist()
def get_ai_status() -> dict[str, Any]:
    """Devuelve estado del servicio de IA y consumo mensual disponible (sin secretos ni modelos)."""
    return _safe_get_site_ai_status()


@frappe.whitelist()
def get_ai_billing_summary(period_key: str | None = None, limit: int = 30) -> dict[str, Any]:
    """Devuelve estado de cuenta mensual IA del condominio e historial reciente (opaco en modelos)."""
    from condominium_management.services.ai_billing import get_site_billing_summary_with_activity

    return get_site_billing_summary_with_activity(period_key=period_key, limit=int(limit or 30))


@frappe.whitelist()
def list_ai_billing_periods() -> dict[str, Any]:
    """Lista los últimos 12 períodos mensuales de consumo IA del condominio."""
    from condominium_management.services.ai_billing import get_site_billing_summary_with_activity

    summary = get_site_billing_summary_with_activity(limit=1)
    return {"items": summary["periods"]}


@frappe.whitelist()
def ai_extract_expense_invoice() -> dict[str, Any]:
    """Extrae datos de una factura de gasto (imagen/PDF) para pre-llenar el formulario."""
    from condominium_management.services.ai_provider import AiServiceError
    from condominium_management.services.ai_workflows import extract_expense_invoice_for_site

    raw_bytes, filename = _read_optional_uploaded_file()
    if not raw_bytes:
        frappe.throw("Debe adjuntar una factura (PDF, JPG, PNG o WEBP) en el campo 'file'.")
    try:
        return extract_expense_invoice_for_site(raw_bytes, filename=filename)
    except (AiServiceError, ValueError) as exc:
        frappe.throw(str(exc))


@frappe.whitelist()
def ai_extract_payment_receipt() -> dict[str, Any]:
    """Extrae datos de un comprobante de pago (imagen/PDF) para pre-llenar el registro del manager."""
    from condominium_management.services.ai_provider import AiServiceError
    from condominium_management.services.ai_workflows import extract_payment_receipt_for_site

    raw_bytes, filename = _read_optional_uploaded_file()
    if not raw_bytes:
        frappe.throw("Debe adjuntar un comprobante (PDF, JPG, PNG o WEBP) en el campo 'file'.")
    try:
        return extract_payment_receipt_for_site(raw_bytes, filename=filename)
    except (AiServiceError, ValueError) as exc:
        frappe.throw(str(exc))


@frappe.whitelist()
def ai_verify_payment_report(report_name: str, force: int = 0) -> dict[str, Any]:
    """Verifica el comprobante de un Owner Payment Report contra lo declarado y detecta duplicados."""
    from condominium_management.services.ai_provider import AiServiceError
    from condominium_management.services.ai_workflows import verify_payment_report_for_site

    try:
        return verify_payment_report_for_site(report_name=report_name, force=bool(int(force or 0)))
    except (AiServiceError, ValueError, FileNotFoundError) as exc:
        frappe.throw(str(exc))


@frappe.whitelist()
def ai_suggest_manual_journal_entry(
    instruction: str = "",
    posting_date: str | None = None,
) -> dict[str, Any]:
    """Propone un asiento contable manual balanceado (Debe == Haber) con cuentas hoja reales."""
    from condominium_management.services.ai_provider import AiServiceError
    from condominium_management.services.ai_workflows import suggest_manual_journal_entry_for_site

    raw_bytes, filename = _read_optional_uploaded_file()
    try:
        return suggest_manual_journal_entry_for_site(
            instruction=instruction,
            posting_date=posting_date,
            file_bytes=raw_bytes,
            filename=filename or "soporte",
        )
    except (AiServiceError, ValueError) as exc:
        frappe.throw(str(exc))


@frappe.whitelist()
def ai_analyze_settlement(
    period_key: str,
    exchange_rate_usd_ves: float | str | None = None,
    reserve_fund_percent: float | str | None = None,
) -> dict[str, Any]:
    """Analiza anomalías, variaciones y redacta resumen ejecutivo del cierre mensual."""
    from condominium_management.services.ai_provider import AiServiceError
    from condominium_management.services.ai_workflows import analyze_settlement_for_site

    try:
        return analyze_settlement_for_site(
            period_key=period_key,
            exchange_rate_usd_ves=exchange_rate_usd_ves,
            reserve_fund_percent=reserve_fund_percent,
        )
    except (AiServiceError, ValueError) as exc:
        frappe.throw(str(exc))


@frappe.whitelist()
def ai_summarize_assembly_report(
    period_key: str | None = None,
    as_of_date: str | None = None,
    hide_individual_salaries: int = 1,
) -> dict[str, Any]:
    """Genera un resumen ejecutivo en lenguaje claro a partir del paquete financiero de asamblea."""
    from condominium_management.services.ai_provider import AiServiceError
    from condominium_management.services.ai_workflows import summarize_assembly_report_for_site

    report_data = get_assembly_financial_report(
        period_key=period_key,
        as_of_date=as_of_date,
        hide_individual_salaries=int(hide_individual_salaries),
    )
    try:
        return summarize_assembly_report_for_site(report_data)
    except (AiServiceError, ValueError) as exc:
        frappe.throw(str(exc))


@frappe.whitelist()
def ai_draft_delinquency_message(
    unit_code: str,
    channel: str = "whatsapp",
    tone: str = "cordial",
    custom_notes: str = "",
) -> dict[str, Any]:
    """Redacta un recordatorio de cobranza personalizado (WhatsApp o Correo) con cifras reales."""
    from condominium_management.services.ai_provider import AiServiceError
    from condominium_management.services.ai_workflows import draft_delinquency_message_for_site

    try:
        return draft_delinquency_message_for_site(
            unit_code=unit_code,
            channel=channel,
            tone=tone,
            custom_notes=custom_notes,
        )
    except (AiServiceError, ValueError) as exc:
        frappe.throw(str(exc))


@frappe.whitelist()
def ai_draft_announcement(
    topic: str,
    details: str = "",
    channel: str = "whatsapp",
    tone: str = "informativo",
    event_date: str | None = None,
) -> dict[str, Any]:
    """Redacta un comunicado general del condominio (WhatsApp o Correo)."""
    from condominium_management.services.ai_provider import AiServiceError
    from condominium_management.services.ai_workflows import draft_announcement_for_site

    try:
        return draft_announcement_for_site(
            topic=topic,
            details=details,
            channel=channel,
            tone=tone,
            event_date=event_date,
        )
    except (AiServiceError, ValueError) as exc:
        frappe.throw(str(exc))


@frappe.whitelist()
def ai_copilot_chat(
    messages: Any = None,
    current_route: str = "/dashboard",
    period_key: str | None = None,
) -> dict[str, Any]:
    """Endpoint conversacional del Copiloto Lateral con Read Tools y Tarjetas de Acción Confirmables."""
    from condominium_management.services.ai_copilot import run_copilot_chat_for_site
    from condominium_management.services.ai_provider import AiServiceError

    parsed_messages = _parse_json_arg(messages) if messages not in (None, "") else []
    if not isinstance(parsed_messages, list):
        frappe.throw("El parámetro 'messages' debe ser una lista JSON de mensajes.")
    raw_bytes, filename = _read_optional_uploaded_file()
    try:
        return run_copilot_chat_for_site(
            messages=parsed_messages,
            current_route=current_route or "/dashboard",
            period_key=period_key,
            file_bytes=raw_bytes,
            filename=filename or "adjunto",
        )
    except (AiServiceError, ValueError) as exc:
        frappe.throw(str(exc))
