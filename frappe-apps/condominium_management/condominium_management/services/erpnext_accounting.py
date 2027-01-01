"""Integración contable real con el Libro Mayor (General Ledger) de ERPNext v16.

Características:
- Moneda funcional de la Company: USD (`Venezuela, Bolivarian Republic of`).
- Plan de Cuentas venezolano para condominios (LPH / VEN-NIF) con subcuentas
  automáticas en USD y VES (`multi_currency`) para cada Treasury Account y Fund.
- Posteo automático e idempotente de `Journal Entry` (`Debe == Haber`) en:
  Condominium Expense, Monthly Settlement, Condominium Payment, Treasury Movement
  (desembolsos, saldos iniciales, transferencias, conversiones con diferencial cambiario)
  y Labor Liability Movement.
- Revaluación cambiaria NIC 21 de cuentas en VES al cierre de mes (`Exchange Gain Or Loss`).
- Bloqueo de período contable (`Condominium Settings.accounting_locked_until`).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import re
from typing import Any

import frappe
from frappe.utils import getdate, nowdate

from condominium_management.condominium_management.doctype.exchange_rate_snapshot.exchange_rate_snapshot import (
    get_latest_exchange_rate,
)
from condominium_management.services.accounting_math import (
    build_account_ledger_rows,
    build_financial_statements_from_gl,
    compute_conversion_fx_diff,
    compute_fiscal_year_closing_lines,
    compute_ves_revaluation_delta,
    map_expense_category_to_account_code,
    validate_balanced_journal_lines,
    ves_to_erpnext_exchange_rate,
)
from condominium_management.services.money import (
    ZERO,
    quantize_money,
    to_decimal,
    ves_to_usd,
)

# Plan de Cuentas Venezolano para Condominios (código, nombre, parent_code, root_type, is_group, currency, account_type)
VE_CONDO_COA: list[tuple[str, str, str | None, str, int, str, str]] = [
    ("1", "Activo", None, "Asset", 1, "USD", ""),
    ("1.1", "Activo Corriente", "1", "Asset", 1, "USD", ""),
    ("1.1.01", "Bancos y Cajas USD", "1.1", "Asset", 1, "USD", "Bank"),
    ("1.1.02", "Bancos y Cajas VES", "1.1", "Asset", 1, "VES", "Bank"),
    ("1.1.03", "Cuentas por Cobrar Propietarios", "1.1", "Asset", 0, "USD", ""),
    ("1.1.04", "Anticipos a Trabajadores LOTTT", "1.1", "Asset", 0, "USD", ""),
    ("1.1.05", "Gastos Diferidos por Amortizar", "1.1", "Asset", 0, "USD", ""),
    ("2", "Pasivo", None, "Liability", 1, "USD", ""),
    ("2.1", "Pasivo Corriente", "2", "Liability", 1, "USD", ""),
    ("2.1.01", "Cuentas por Pagar Proveedores", "2.1", "Liability", 0, "USD", ""),
    ("2.1.02", "Anticipos y Saldos a Favor Propietarios", "2.1", "Liability", 0, "USD", ""),
    ("2.1.03", "Nómina y Retenciones por Pagar", "2.1", "Liability", 0, "USD", ""),
    ("2.2", "Pasivo Laboral LOTTT", "2", "Liability", 1, "USD", ""),
    ("2.2.01", "Provisión Prestaciones Sociales LOTTT", "2.2", "Liability", 0, "USD", ""),
    ("2.2.02", "Provisión Vacaciones y Utilidades LOTTT", "2.2", "Liability", 0, "USD", ""),
    ("3", "Patrimonio y Fondos del Condominio", None, "Equity", 1, "USD", ""),
    ("3.1", "Fondos Patrimoniales LPH", "3", "Equity", 1, "USD", ""),
    ("3.1.01", "Fondo de Reserva LPH", "3.1", "Equity", 0, "USD", ""),
    ("3.1.02", "Resultados de Apertura y Saldos Iniciales", "3.1", "Equity", 0, "USD", ""),
    ("3.2", "Resultados Acumulados", "3", "Equity", 1, "USD", ""),
    ("3.2.01", "Excedente / Déficit de Ejercicios Anteriores", "3.2", "Equity", 0, "USD", ""),
    ("4", "Ingresos", None, "Income", 1, "USD", ""),
    ("4.1", "Ingresos Operativos del Condominio", "4", "Income", 1, "USD", ""),
    ("4.1.01", "Cuotas de Condominio (Gastos Comunes)", "4.1", "Income", 0, "USD", ""),
    ("4.1.02", "Cuotas Exclusivas por Recuperación", "4.1", "Income", 0, "USD", ""),
    ("4.1.03", "Otros Ingresos del Condominio", "4.1", "Income", 0, "USD", ""),
    ("4.2", "Otros Ingresos Financieros", "4", "Income", 1, "USD", ""),
    ("4.2.01", "Ganancia por Diferencial Cambiario", "4.2", "Income", 0, "USD", ""),
    ("4.2.02", "Intereses y Rendimientos Bancarios", "4.2", "Income", 0, "USD", ""),
    ("5", "Gastos", None, "Expense", 1, "USD", ""),
    ("5.1", "Gastos Operativos del Condominio", "5", "Expense", 1, "USD", ""),
    ("5.1.01", "Mantenimiento y Reparaciones", "5.1", "Expense", 0, "USD", ""),
    ("5.1.02", "Servicios Públicos y Básicos", "5.1", "Expense", 0, "USD", ""),
    ("5.1.03", "Nómina y Cargas Sociales LOTTT", "5.1", "Expense", 0, "USD", ""),
    ("5.1.04", "Prestaciones e Intereses LOTTT", "5.1", "Expense", 0, "USD", ""),
    ("5.1.05", "Honorarios, Administración y Seguros", "5.1", "Expense", 0, "USD", ""),
    ("5.1.06", "Otros Gastos Operativos", "5.1", "Expense", 0, "USD", ""),
    ("5.1.07", "Comisiones Bancarias e IGTF", "5.1", "Expense", 0, "USD", ""),
    ("5.2", "Otros Gastos Financieros", "5", "Expense", 1, "USD", ""),
    ("5.2.01", "Pérdida por Diferencial Cambiario", "5.2", "Expense", 0, "USD", ""),
]


# ---------------------------------------------------------------------------
# Bloqueo de Período Contable
# ---------------------------------------------------------------------------


def get_accounting_lock_date() -> str | None:
    val = frappe.db.get_single_value("Condominium Settings", "accounting_locked_until")
    if not val or str(val).strip() in ("", "None", "0001-01-01"):
        return None
    parsed = getdate(val)
    if not parsed or parsed.year <= 1:
        return None
    return str(parsed)


def assert_accounting_period_open(posting_date: Any, label: str = "documento") -> None:
    """Impide crear, aprobar o cancelar documentos con fecha <= accounting_locked_until."""
    lock_date = get_accounting_lock_date()
    if not lock_date or not posting_date:
        return
    lock_dt = getdate(lock_date)
    post_dt = getdate(posting_date)
    if not lock_dt or not post_dt:
        return
    if post_dt <= lock_dt:
        frappe.throw(
            f"Período contable bloqueado hasta {lock_date}. "
            f"No se puede registrar, modificar ni revertir {label} con fecha {post_dt}."
        )


def validate_journal_entry_period_lock(doc: Any, method: str | None = None) -> None:
    """Hook doc_events en Journal Entry (validate / before_cancel)."""
    if getattr(frappe.flags, "in_migrate", False) or getattr(frappe.flags, "in_install", False):
        return
    assert_accounting_period_open(getattr(doc, "posting_date", None), f"el asiento {doc.name or 'contable'}")


# ---------------------------------------------------------------------------
# Bootstrap Automático de Company, Fiscal Year y Plan de Cuentas VE
# ---------------------------------------------------------------------------


def _make_abbr(company_name: str) -> str:
    tokens = re.findall(r"[A-Za-z0-9]+", company_name.upper())
    if len(tokens) >= 2:
        candidate = "".join(t[0] for t in tokens[:4])
    elif tokens:
        candidate = tokens[0][:4]
    else:
        candidate = "COND"
    candidate = candidate[:5] or "COND"
    if not frappe.db.exists("Company", {"abbr": candidate}):
        return candidate
    for idx in range(1, 99):
        alt = f"{candidate[:3]}{idx}"
        if not frappe.db.exists("Company", {"abbr": alt}):
            return alt
    return "CND99"


def _resolve_venezuela_country() -> str:
    for candidate in ("Venezuela, Bolivarian Republic of", "Venezuela"):
        if frappe.db.exists("Country", candidate):
            return candidate
    first = frappe.get_all("Country", pluck="name", limit=1)
    return first[0] if first else "Venezuela"


def ensure_fiscal_year(posting_date: Any = None, company: str | None = None) -> str:
    """Garantiza que exista un Fiscal Year activo en ERPNext que cubra posting_date."""
    dt = getdate(posting_date or nowdate())
    year_str = str(dt.year)
    existing = frappe.db.get_value(
        "Fiscal Year",
        {"year_start_date": ["<=", dt], "year_end_date": [">=", dt], "disabled": 0},
        "name",
    )
    if existing:
        if company and not frappe.db.exists("Fiscal Year Company", {"parent": existing, "company": company}):
            fy_doc = frappe.get_doc("Fiscal Year", existing)
            if fy_doc.companies:
                fy_doc.append("companies", {"company": company})
                fy_doc.save(ignore_permissions=True)
        return str(existing)

    fy = frappe.get_doc(
        {
            "doctype": "Fiscal Year",
            "year": year_str,
            "year_start_date": date(dt.year, 1, 1),
            "year_end_date": date(dt.year, 12, 31),
        }
    )
    if company:
        fy.append("companies", {"company": company})
    fy.insert(ignore_permissions=True)
    return fy.name


def get_account_by_number(company: str, account_number: str) -> str | None:
    return frappe.db.get_value(
        "Account",
        {"company": company, "account_number": account_number},
        "name",
    )


def _ensure_ve_coa(company: str) -> dict[str, str]:
    """Crea de forma idempotente el Plan de Cuentas Venezolano en USD/VES para `company`."""
    code_to_name: dict[str, str] = {}
    prev_ignore_root = getattr(frappe.local.flags, "ignore_root_company_validation", False)
    frappe.local.flags.ignore_root_company_validation = True
    try:
        for code, acc_name, parent_code, root_type, is_group, currency, acc_type in VE_CONDO_COA:
            existing = get_account_by_number(company, code)
            if existing:
                code_to_name[code] = str(existing)
                continue

            parent_account = code_to_name.get(parent_code) if parent_code else None
            if parent_code and not parent_account:
                parent_account = get_account_by_number(company, parent_code)

            payload: dict[str, Any] = {
                "doctype": "Account",
                "company": company,
                "account_number": code,
                "account_name": acc_name,
                "parent_account": parent_account,
                "root_type": root_type,
                "is_group": is_group,
                "account_currency": currency,
            }
            if acc_type:
                payload["account_type"] = acc_type

            doc = frappe.get_doc(payload)
            doc.flags.ignore_mandatory = True
            doc.insert(ignore_permissions=True)
            code_to_name[code] = doc.name
    finally:
        frappe.local.flags.ignore_root_company_validation = prev_ignore_root

    return code_to_name


def _is_erpnext_accounting_ready() -> str | None:
    """Fast-path de solo lectura: devuelve `company` si Company + Fiscal Year + COA VE ya existen."""
    company = (frappe.db.get_single_value("Condominium Settings", "company") or "").strip()
    if not company or not frappe.db.exists("Company", company):
        return None

    dt = getdate(nowdate())
    has_fy = frappe.db.get_value(
        "Fiscal Year",
        {"year_start_date": ["<=", dt], "year_end_date": [">=", dt], "disabled": 0},
        "name",
    )
    if not has_fy:
        return None

    expected_codes = [row[0] for row in VE_CONDO_COA]
    existing_count = frappe.db.count(
        "Account",
        {"company": company, "account_number": ["in", expected_codes]},
    )
    if existing_count < len(expected_codes):
        return None

    return company


def _is_http_get_request() -> bool:
    req = getattr(frappe.local, "request", None)
    return bool(req and str(getattr(req, "method", "")).upper() == "GET")


def _bootstrap_erpnext_accounting() -> str:
    """Ejecuta el bootstrap idempotente de Company USD + Fiscal Year + Plan de Cuentas VE."""
    settings = frappe.get_single("Condominium Settings")
    company = (settings.company or "").strip()

    if not company or not frappe.db.exists("Company", company):
        # Si ya existe alguna Company en el sitio, reutilizarla; si no, crearla limpia en USD
        existing_companies = frappe.get_all("Company", pluck="name", limit=1)
        if existing_companies:
            company = existing_companies[0]
        else:
            raw_name = (settings.condominium_name or "").strip() or frappe.local.site
            abbr = _make_abbr(raw_name)
            prev_flag = getattr(frappe.local.flags, "ignore_chart_of_accounts", False)
            frappe.local.flags.ignore_chart_of_accounts = True
            try:
                comp_doc = frappe.get_doc(
                    {
                        "doctype": "Company",
                        "company_name": raw_name,
                        "abbr": abbr,
                        "default_currency": "USD",
                        "country": _resolve_venezuela_country(),
                        "valuation_method": "FIFO",
                    }
                )
                comp_doc.insert(ignore_permissions=True)
                company = comp_doc.name
            finally:
                frappe.local.flags.ignore_chart_of_accounts = prev_flag

    ensure_fiscal_year(nowdate(), company=company)
    coa = _ensure_ve_coa(company)

    # Guardar referencias por defecto en Company y Condominium Settings
    frappe.db.set_value(
        "Company",
        company,
        {
            "exchange_gain_loss_account": coa.get("5.2.01"),
            "unrealized_exchange_gain_loss_account": coa.get("5.2.01"),
            "round_off_account": coa.get("5.1.06"),
        },
        update_modified=False,
    )
    frappe.db.set_single_value(
        "Condominium Settings",
        {
            "company": company,
            "default_receivable_account": coa.get("1.1.03"),
            "default_income_account": coa.get("4.1.01"),
            "default_reserve_account": coa.get("3.1.01"),
        },
        update_modified=False,
    )
    return company


def ensure_erpnext_accounting_ready() -> str:
    """Inicializa automáticamente Company USD + Fiscal Year + Plan de Cuentas VE de forma segura ante concurrencia."""
    ready_company = _is_erpnext_accounting_ready()
    if ready_company:
        return ready_company

    site_name = getattr(frappe.local, "site", "default")
    is_get = _is_http_get_request()
    with frappe.cache.lock(f"avila:erpnext_accounting_bootstrap:{site_name}", timeout=60):
        # En peticiones GET refrescamos el snapshot InnoDB para ver el commit de otro worker
        if is_get:
            frappe.db.rollback()
        ready_company = _is_erpnext_accounting_ready()
        if ready_company:
            return ready_company

        company = _bootstrap_erpnext_accounting()
        # Frappe no hace commit automático al finalizar HTTP GET: persistimos el bootstrap aquí
        if is_get:
            frappe.db.commit()
        return company


def _next_child_account_number(company: str, parent_code: str, parent_account: str) -> str:
    """Genera el siguiente código contable correlativo bajo parent_code (ej. 1.1.01.01, 1.1.01.02)."""
    siblings = frappe.get_all(
        "Account",
        filters={"company": company, "parent_account": parent_account},
        pluck="account_number",
    )
    prefix = f"{parent_code}."
    max_seq = 0
    for code in siblings:
        if not code:
            continue
        code_str = str(code).strip()
        if code_str.startswith(prefix):
            tail = code_str[len(prefix) :]
            if tail.isdigit():
                max_seq = max(max_seq, int(tail))
    return f"{prefix}{max_seq + 1:02d}"


def ensure_treasury_account_gl(treasury_account_id: str) -> str:
    """Asegura y devuelve la subcuenta ERPNext (`USD` o `VES`) para una Treasury Account."""
    company = ensure_erpnext_accounting_ready()
    ta = frappe.db.get_value(
        "Treasury Account",
        treasury_account_id,
        ["name", "account_name", "account_type", "currency", "erpnext_account"],
        as_dict=True,
    )
    if not ta:
        frappe.throw(f"No se encontró la cuenta de tesorería '{treasury_account_id}'.")

    if ta.get("erpnext_account") and frappe.db.exists("Account", ta["erpnext_account"]):
        return str(ta["erpnext_account"])

    currency = (ta.get("currency") or "USD").upper()
    parent_code = "1.1.01" if currency == "USD" else "1.1.02"
    parent_account = str(get_account_by_number(company, parent_code))
    acc_type = "Cash" if ta.get("account_type") == "Caja" else "Bank"

    existing_by_name = frappe.db.get_value(
        "Account",
        {"company": company, "account_name": ta["account_name"], "parent_account": parent_account},
        "name",
    )
    if existing_by_name:
        acc_name = str(existing_by_name)
    else:
        next_code = _next_child_account_number(company, parent_code, parent_account)
        acc_doc = frappe.get_doc(
            {
                "doctype": "Account",
                "company": company,
                "account_number": next_code,
                "account_name": ta["account_name"],
                "parent_account": parent_account,
                "root_type": "Asset",
                "is_group": 0,
                "account_currency": currency,
                "account_type": acc_type,
            }
        )
        acc_doc.insert(ignore_permissions=True)
        acc_name = acc_doc.name

    frappe.db.set_value("Treasury Account", ta["name"], "erpnext_account", acc_name, update_modified=False)
    return acc_name


def ensure_fund_gl_account(fund_id: str) -> str:
    """Asegura y devuelve la subcuenta ERPNext para un Condominium Fund."""
    company = ensure_erpnext_accounting_ready()
    fund = frappe.db.get_value(
        "Condominium Fund",
        fund_id,
        ["name", "fund_name", "fund_type", "is_default_reserve", "erpnext_account"],
        as_dict=True,
    )
    if not fund:
        frappe.throw(f"No se encontró el fondo '{fund_id}'.")

    if fund.get("erpnext_account") and frappe.db.exists("Account", fund["erpnext_account"]):
        return str(fund["erpnext_account"])

    if int(fund.get("is_default_reserve") or 0):
        acc_name = str(get_account_by_number(company, "3.1.01"))
    elif fund.get("fund_type") == "Prestaciones":
        acc_name = str(get_account_by_number(company, "2.2.01"))
    else:
        parent_account = str(get_account_by_number(company, "3.1"))
        existing = frappe.db.get_value(
            "Account",
            {"company": company, "account_name": fund["fund_name"], "parent_account": parent_account},
            "name",
        )
        if existing:
            acc_name = str(existing)
        else:
            next_code = _next_child_account_number(company, "3.1", parent_account)
            acc_doc = frappe.get_doc(
                {
                    "doctype": "Account",
                    "company": company,
                    "account_number": next_code,
                    "account_name": fund["fund_name"],
                    "parent_account": parent_account,
                    "root_type": "Equity",
                    "is_group": 0,
                    "account_currency": "USD",
                }
            )
            acc_doc.insert(ignore_permissions=True)
            acc_name = acc_doc.name

    frappe.db.set_value("Condominium Fund", fund["name"], "erpnext_account", acc_name, update_modified=False)
    return acc_name


def sync_currency_exchange_to_erpnext(rate_date: Any, rate_ves_per_usd: Decimal | float | str) -> None:
    """Sincroniza Exchange Rate Snapshot hacia Currency Exchange de ERPNext (VES->USD y USD->VES)."""
    try:
        rate_dec = to_decimal(rate_ves_per_usd, "rate")
        if rate_dec <= ZERO:
            return
        dt = getdate(rate_date or nowdate())
        inv_rate = ves_to_erpnext_exchange_rate(rate_dec)

        for from_cur, to_cur, val in (
            ("VES", "USD", float(inv_rate)),
            ("USD", "VES", float(rate_dec)),
        ):
            existing = frappe.db.get_value(
                "Currency Exchange",
                {"date": dt, "from_currency": from_cur, "to_currency": to_cur},
                "name",
            )
            if existing:
                frappe.db.set_value("Currency Exchange", existing, "exchange_rate", val, update_modified=False)
            else:
                ce = frappe.get_doc(
                    {
                        "doctype": "Currency Exchange",
                        "date": dt,
                        "from_currency": from_cur,
                        "to_currency": to_cur,
                        "exchange_rate": val,
                        "for_buying": 1,
                        "for_selling": 1,
                    }
                )
                ce.insert(ignore_permissions=True)
    except Exception:
        frappe.log_error(title="Sync Currency Exchange ERPNext", message=frappe.get_traceback())


# ---------------------------------------------------------------------------
# Helpers internos de creación y cancelación de Journal Entry
# ---------------------------------------------------------------------------


def _resolve_bcv_rate(as_of_date: Any, override: Any = None) -> Decimal:
    if override is not None and override != "" and to_decimal(override) > ZERO:
        return to_decimal(override)
    latest = get_latest_exchange_rate(str(getdate(as_of_date or nowdate())))
    if latest and to_decimal(latest["rate"]) > ZERO:
        return to_decimal(latest["rate"])
    frappe.throw(
        f"No se encontró una tasa USD/VES vigente al {getdate(as_of_date or nowdate())} para contabilizar en ERPNext."
    )


def _je_line_usd(account: str, *, debit: Decimal = ZERO, credit: Decimal = ZERO, remark: str = "") -> dict[str, Any]:
    return {
        "account": account,
        "account_currency": "USD",
        "exchange_rate": 1.0,
        "debit_in_account_currency": float(quantize_money(debit)),
        "credit_in_account_currency": float(quantize_money(credit)),
        "debit": float(quantize_money(debit)),
        "credit": float(quantize_money(credit)),
        "user_remark": remark[:140],
    }


def _je_line_ves(
    account: str,
    *,
    debit_ves: Decimal = ZERO,
    credit_ves: Decimal = ZERO,
    debit_usd: Decimal = ZERO,
    credit_usd: Decimal = ZERO,
    rate_ves_per_usd: Decimal,
    remark: str = "",
) -> dict[str, Any]:
    """Construye línea multi-moneda VES usando factor exacto USD/VES para que ERPNext calcule el USD exacto."""
    # Si conocemos el monto exacto USD y VES, derivamos el factor exacto (usd / ves) para evitar diferencias de 0.01
    if debit_ves > ZERO and debit_usd > ZERO:
        exact_rate = (quantize_money(debit_usd) / quantize_money(debit_ves)).quantize(Decimal("0.000000001"))
    elif credit_ves > ZERO and credit_usd > ZERO:
        exact_rate = (quantize_money(credit_usd) / quantize_money(credit_ves)).quantize(Decimal("0.000000001"))
    else:
        exact_rate = ves_to_erpnext_exchange_rate(rate_ves_per_usd)

    return {
        "account": account,
        "account_currency": "VES",
        "exchange_rate": float(exact_rate),
        "debit_in_account_currency": float(quantize_money(debit_ves)),
        "credit_in_account_currency": float(quantize_money(credit_ves)),
        "debit": float(quantize_money(debit_usd)),
        "credit": float(quantize_money(credit_usd)),
        "user_remark": remark[:140],
    }


def _insert_and_submit_je(
    *,
    company: str,
    posting_date: Any,
    user_remark: str,
    accounts: list[dict[str, Any]],
    voucher_type: str = "Journal Entry",
    multi_currency: bool = False,
    cheque_no: str = "",
    cheque_date: Any = None,
) -> str:
    pdate = getdate(posting_date or nowdate())
    assert_accounting_period_open(pdate, "el asiento contable")
    ensure_fiscal_year(pdate, company=company)

    # Filtrar líneas en cero (salvo Exchange Gain Or Loss donde account_currency=0 pero debit/credit!=0)
    cleaned_accounts = [
        row
        for row in accounts
        if (
            to_decimal(row.get("debit") or 0) > ZERO
            or to_decimal(row.get("credit") or 0) > ZERO
            or to_decimal(row.get("debit_in_account_currency") or 0) > ZERO
            or to_decimal(row.get("credit_in_account_currency") or 0) > ZERO
        )
    ]
    if len(cleaned_accounts) < 2:
        return ""

    # Ajuste defensivo de redondeo de 0.01 USD por aritmética float interna de ERPNext multi-moneda
    sum_dr = sum((quantize_money(r.get("debit") or 0) for r in cleaned_accounts), ZERO)
    sum_cr = sum((quantize_money(r.get("credit") or 0) for r in cleaned_accounts), ZERO)
    if sum_dr != sum_cr and abs(sum_dr - sum_cr) <= Decimal("0.02"):
        diff = quantize_money(sum_dr - sum_cr)
        round_acc = get_account_by_number(company, "5.1.06")
        if round_acc:
            if diff > ZERO:
                cleaned_accounts.append(_je_line_usd(round_acc, credit=diff, remark="Ajuste redondeo"))
            else:
                cleaned_accounts.append(_je_line_usd(round_acc, debit=abs(diff), remark="Ajuste redondeo"))

    je = frappe.get_doc(
        {
            "doctype": "Journal Entry",
            "voucher_type": voucher_type,
            "company": company,
            "posting_date": pdate,
            "multi_currency": 1 if multi_currency else 0,
            "user_remark": user_remark[:500],
            "cheque_no": (cheque_no or "")[:140],
            "cheque_date": getdate(cheque_date) if cheque_date else (pdate if cheque_no else None),
            "accounts": cleaned_accounts,
        }
    )
    je.insert(ignore_permissions=True)
    je.submit()
    return je.name


def cancel_linked_journal_entry(doctype: str, docname: str, je_name: str | None = None) -> None:
    """Cancela el Journal Entry vinculado cuando se cancela el documento operativo origen."""
    resolved_je = je_name or frappe.db.get_value(doctype, docname, "erpnext_journal_entry")
    if not resolved_je or not frappe.db.exists("Journal Entry", resolved_je):
        return
    je = frappe.get_doc("Journal Entry", resolved_je)
    if je.docstatus == 1:
        je.cancel()


# ---------------------------------------------------------------------------
# Posteo automático de documentos de Condominium Management
# ---------------------------------------------------------------------------


def post_expense_journal_entry(expense_doc: Any) -> str:
    """Gasto aprobado: Debe Gasto 5.1.xx (o Fondo 3.1.xx si cargo a fondo excluido) / Haber CxP o Saldo a Favor 2.1.02."""
    if getattr(expense_doc, "erpnext_journal_entry", None):
        return str(expense_doc.erpnext_journal_entry)
    amount_usd = quantize_money(to_decimal(expense_doc.amount_usd or 0))
    if amount_usd <= ZERO:
        return ""

    company = ensure_erpnext_accounting_ready()
    exp_code = map_expense_category_to_account_code(expense_doc.category)

    is_fund_execution = bool(
        int(getattr(expense_doc, "charge_to_fund", 0) or 0)
        and int(getattr(expense_doc, "exclude_from_settlement", 0) or 0)
        and getattr(expense_doc, "fund", None)
    )
    is_deferred_expense = bool(int(getattr(expense_doc, "is_deferred", 0) or 0)) and not is_fund_execution
    if is_fund_execution:
        debit_account = ensure_fund_gl_account(str(expense_doc.fund))
    elif is_deferred_expense:
        debit_account = str(get_account_by_number(company, "1.1.05"))
    else:
        debit_account = str(
            get_account_by_number(company, exp_code) or get_account_by_number(company, "5.1.06")
        )

    is_credit_reimbursement = bool(
        int(getattr(expense_doc, "is_reimbursement", 0) or 0)
        and getattr(expense_doc, "reimbursement_mode", "") == "Saldo a Favor"
    )
    if is_credit_reimbursement:
        credit_account = str(get_account_by_number(company, "2.1.02"))
    else:
        payable_code = "2.1.03" if exp_code == "5.1.03" else "2.1.01"
        credit_account = str(get_account_by_number(company, payable_code))

    remark_parts = [f"Gasto {expense_doc.name} ({expense_doc.category}) · {expense_doc.supplier_name}"]
    if is_fund_execution:
        remark_parts.append("Cargo a Fondo")
    if is_deferred_expense:
        remark_parts.append("Gasto Diferido (1.1.05)")
    if is_credit_reimbursement:
        person = getattr(expense_doc, "reimbursement_person_name", "") or getattr(expense_doc, "reimbursement_unit", "")
        remark_parts.append(f"Reembolso Saldo a Favor ({person})")
    remark = " · ".join(remark_parts)

    je_name = _insert_and_submit_je(
        company=company,
        posting_date=expense_doc.expense_date,
        user_remark=remark,
        cheque_no=expense_doc.invoice_number or expense_doc.name,
        accounts=[
            _je_line_usd(debit_account, debit=amount_usd, remark=expense_doc.description or remark),
            _je_line_usd(credit_account, credit=amount_usd, remark=remark),
        ],
    )
    if je_name:
        frappe.db.set_value("Condominium Expense", expense_doc.name, "erpnext_journal_entry", je_name, update_modified=False)
        expense_doc.erpnext_journal_entry = je_name
    return je_name


def post_settlement_journal_entry(settlement_doc: Any) -> str:
    """Cierre Mensual: Debe CxC Propietarios / Haber Cuotas Comunes + Exclusivas + Fondo Reserva."""
    if getattr(settlement_doc, "erpnext_journal_entry", None):
        return str(settlement_doc.erpnext_journal_entry)
    grand_total = quantize_money(to_decimal(settlement_doc.grand_total_usd or 0))
    if grand_total <= ZERO:
        return ""

    company = ensure_erpnext_accounting_ready()
    cxc_acc = str(get_account_by_number(company, "1.1.03"))
    common_acc = str(get_account_by_number(company, "4.1.01"))
    excl_acc = str(get_account_by_number(company, "4.1.02"))

    default_reserve_id = frappe.db.get_value("Condominium Fund", {"is_default_reserve": 1, "status": "Activo"}, "name")
    reserve_acc = (
        ensure_fund_gl_account(str(default_reserve_id))
        if default_reserve_id
        else str(get_account_by_number(company, "3.1.01"))
    )

    common_usd = quantize_money(to_decimal(settlement_doc.common_expenses_usd or 0))
    excl_usd = quantize_money(to_decimal(settlement_doc.exclusive_expenses_usd or 0))
    reserve_usd = quantize_money(to_decimal(settlement_doc.reserve_contribution_usd or 0))

    lines = [_je_line_usd(cxc_acc, debit=grand_total, remark=f"Emisión cuotas cierre {settlement_doc.period_key}")]
    if common_usd > ZERO:
        lines.append(_je_line_usd(common_acc, credit=common_usd, remark="Cuotas gastos comunes"))
    if excl_usd > ZERO:
        lines.append(_je_line_usd(excl_acc, credit=excl_usd, remark="Cuotas gastos exclusivos"))
    if reserve_usd > ZERO:
        lines.append(_je_line_usd(reserve_acc, credit=reserve_usd, remark="Aporte Fondo de Reserva LPH"))

    # Amortizar cuotas de gastos diferidos (1.1.05 -> 5.1.xx) incluidas en este cierre mensual
    deferred_asset_acc = str(get_account_by_number(company, "1.1.05"))
    for exp_row in getattr(settlement_doc, "expenses", None) or []:
        if not (getattr(exp_row, "expense_installment", None) or "").strip():
            continue
        inst_amt = quantize_money(to_decimal(getattr(exp_row, "amount_usd", 0) or 0))
        if inst_amt <= ZERO:
            continue
        exp_code = map_expense_category_to_account_code(getattr(exp_row, "category", None))
        exp_acc = str(get_account_by_number(company, exp_code) or get_account_by_number(company, "5.1.06"))
        label = getattr(exp_row, "installment_label", "") or "Cuota diferida"
        exp_ref = getattr(exp_row, "expense", "") or ""
        amort_remark = f"Amortización gasto diferido {exp_ref} ({label})"
        lines.append(_je_line_usd(exp_acc, debit=inst_amt, remark=amort_remark))
        lines.append(_je_line_usd(deferred_asset_acc, credit=inst_amt, remark=amort_remark))

    je_name = _insert_and_submit_je(
        company=company,
        posting_date=settlement_doc.closing_date,
        user_remark=f"Cierre Mensual {settlement_doc.period_key} ({settlement_doc.name})",
        cheque_no=settlement_doc.name,
        accounts=lines,
    )
    if je_name:
        frappe.db.set_value("Monthly Settlement", settlement_doc.name, "erpnext_journal_entry", je_name, update_modified=False)
        settlement_doc.erpnext_journal_entry = je_name
    return je_name


def post_payment_journal_entry(payment_doc: Any) -> str:
    """Cobranza de propietario: Debe Banco (USD/VES) o Saldo a Favor / Haber CxC + Excedente Saldo a Favor."""
    if getattr(payment_doc, "erpnext_journal_entry", None):
        return str(payment_doc.erpnext_journal_entry)
    amount_usd = quantize_money(to_decimal(payment_doc.amount_usd or 0))
    if amount_usd <= ZERO:
        return ""

    company = ensure_erpnext_accounting_ready()
    cxc_acc = str(get_account_by_number(company, "1.1.03"))
    credit_bal_acc = str(get_account_by_number(company, "2.1.02"))
    allocated_usd = quantize_money(to_decimal(payment_doc.allocated_total_usd or 0))
    excess_usd = quantize_money(to_decimal(payment_doc.excess_credit_usd or 0))
    unit_code = frappe.db.get_value("Condominium Unit", payment_doc.unit, "unit_code") or payment_doc.unit
    remark = f"Cobranza {payment_doc.name} · Unidad {unit_code} ({payment_doc.payment_method})"

    multi_currency = False
    lines: list[dict[str, Any]] = []
    if payment_doc.payment_method == "Saldo a Favor":
        lines.append(_je_line_usd(credit_bal_acc, debit=amount_usd, remark=remark))
    else:
        bank_acc = ensure_treasury_account_gl(payment_doc.treasury_account)
        if (payment_doc.currency or "USD").upper() == "VES":
            multi_currency = True
            rate = _resolve_bcv_rate(payment_doc.payment_date, payment_doc.exchange_rate)
            lines.append(
                _je_line_ves(
                    bank_acc,
                    debit_ves=quantize_money(to_decimal(payment_doc.amount_original)),
                    debit_usd=amount_usd,
                    rate_ves_per_usd=rate,
                    remark=remark,
                )
            )
        else:
            lines.append(_je_line_usd(bank_acc, debit=amount_usd, remark=remark))

    if allocated_usd > ZERO:
        lines.append(_je_line_usd(cxc_acc, credit=allocated_usd, remark=f"Imputación avisos {unit_code}"))
    if excess_usd > ZERO:
        lines.append(_je_line_usd(credit_bal_acc, credit=excess_usd, remark=f"Saldo a favor {unit_code}"))

    je_name = _insert_and_submit_je(
        company=company,
        posting_date=payment_doc.payment_date,
        user_remark=remark,
        multi_currency=multi_currency,
        cheque_no=payment_doc.reference_number or payment_doc.name,
        accounts=lines,
    )
    if je_name:
        frappe.db.set_value("Condominium Payment", payment_doc.name, "erpnext_journal_entry", je_name, update_modified=False)
        payment_doc.erpnext_journal_entry = je_name
    return je_name


def post_treasury_movement_journal_entry(tm_doc: Any) -> str:
    """Contabiliza Treasury Movement (omitiendo los contabilizados directamente por Condominium Payment o Labor Liability inline)."""
    if getattr(tm_doc, "erpnext_journal_entry", None):
        return str(tm_doc.erpnext_journal_entry)
    if tm_doc.reference_doctype == "Condominium Payment":
        return ""

    # Para Labor Liability Movement:
    # - Si se desembolsa inline dentro de on_submit, el LLM aún no tiene erpnext_journal_entry y lo contabiliza directo vs Banco.
    # - Si se desembolsa DESPUÉS (register_disbursement posterior), el LLM ya acreditó 2.1.03 y este TM debe cancelar 2.1.03 vs Banco.
    is_deferred_labor_disbursement = False
    if tm_doc.reference_doctype == "Labor Liability Movement":
        llm_je = (
            frappe.db.get_value("Labor Liability Movement", tm_doc.reference_name, "erpnext_journal_entry")
            if tm_doc.reference_name
            else None
        )
        if not llm_je:
            return ""
        is_deferred_labor_disbursement = True

    company = ensure_erpnext_accounting_ready()
    mtype = tm_doc.movement_type
    pdate = tm_doc.movement_date
    remark = tm_doc.notes or f"Movimiento {tm_doc.name} ({mtype})"
    multi_currency = False
    lines: list[dict[str, Any]] = []

    if tm_doc.reference_doctype == "Condominium Expense":
        # Abono / Pago a proveedor (USD o VES, con soporte de diferencial cambiario en CxP VES)
        src_acc = ensure_treasury_account_gl(tm_doc.source_account)
        exp_cat = frappe.db.get_value("Condominium Expense", tm_doc.reference_name, "category")
        exp_code = map_expense_category_to_account_code(exp_cat)
        payable_acc = str(get_account_by_number(company, "2.1.03" if exp_code == "5.1.03" else "2.1.01"))
        applied_usd = quantize_money(to_decimal(tm_doc.amount_usd or 0))
        fx_diff_usd = quantize_money(to_decimal(getattr(tm_doc, "fx_gain_loss_usd", 0) or 0))
        if applied_usd <= ZERO:
            if tm_doc.source_currency == "USD":
                applied_usd = quantize_money(to_decimal(tm_doc.source_amount))
            else:
                rate = _resolve_bcv_rate(pdate, tm_doc.exchange_rate)
                applied_usd = ves_to_usd(tm_doc.source_amount, rate)

        bank_usd = quantize_money(applied_usd - fx_diff_usd) if fx_diff_usd != ZERO else applied_usd
        lines.append(_je_line_usd(payable_acc, debit=applied_usd, remark=remark))
        if tm_doc.source_currency == "VES":
            multi_currency = True
            rate = _resolve_bcv_rate(pdate, tm_doc.exchange_rate)
            lines.append(
                _je_line_ves(
                    src_acc,
                    credit_ves=quantize_money(to_decimal(tm_doc.source_amount)),
                    credit_usd=bank_usd,
                    rate_ves_per_usd=rate,
                    remark=remark,
                )
            )
            if fx_diff_usd > ZERO:
                gain_acc = str(get_account_by_number(company, "4.2.01"))
                lines.append(_je_line_usd(gain_acc, credit=fx_diff_usd, remark="Ganancia cambiaria en pago CxP VES"))
            elif fx_diff_usd < ZERO:
                loss_acc = str(get_account_by_number(company, "5.2.01"))
                lines.append(_je_line_usd(loss_acc, debit=abs(fx_diff_usd), remark="Pérdida cambiaria en pago CxP VES"))
        else:
            lines.append(_je_line_usd(src_acc, credit=applied_usd, remark=remark))

    elif tm_doc.reference_doctype in ("Condominium Payroll Run", "Statutory Obligation") or is_deferred_labor_disbursement:
        # Desembolso de Nómina, Parafiscales (IVSS/RPE/FAOV) o Pasivo Laboral previamente provisionado contra 2.1.03
        src_acc = ensure_treasury_account_gl(tm_doc.source_account)
        payable_acc = str(get_account_by_number(company, "2.1.03"))
        src_amt = quantize_money(to_decimal(tm_doc.source_amount))
        if tm_doc.source_currency == "VES":
            multi_currency = True
            rate = _resolve_bcv_rate(pdate, tm_doc.exchange_rate)
            amt_usd = quantize_money(to_decimal(tm_doc.amount_usd or 0))
            if amt_usd <= ZERO:
                amt_usd = ves_to_usd(src_amt, rate)
            lines.append(_je_line_usd(payable_acc, debit=amt_usd, remark=remark))
            lines.append(
                _je_line_ves(
                    src_acc,
                    credit_ves=src_amt,
                    credit_usd=amt_usd,
                    rate_ves_per_usd=rate,
                    remark=remark,
                )
            )
        else:
            amt_usd = src_amt
            lines.append(_je_line_usd(payable_acc, debit=amt_usd, remark=remark))
            lines.append(_je_line_usd(src_acc, credit=amt_usd, remark=remark))

    elif mtype in ("Saldo Inicial", "Ingreso"):
        dst_acc = ensure_treasury_account_gl(tm_doc.destination_account)
        mov_cat = str(getattr(tm_doc, "movement_category", "") or "").strip()
        if mtype == "Saldo Inicial":
            contra_acc = str(get_account_by_number(company, "3.1.02"))
        elif mov_cat == "Intereses Bancarios":
            contra_acc = str(get_account_by_number(company, "4.2.02") or get_account_by_number(company, "4.2.01"))
        elif mov_cat == "Aporte Directo a Fondo":
            resolved_fund = getattr(tm_doc, "fund", None) or frappe.db.get_value(
                "Treasury Account", tm_doc.destination_account, "fund"
            )
            contra_acc = (
                ensure_fund_gl_account(str(resolved_fund))
                if resolved_fund
                else str(get_account_by_number(company, "3.1.01"))
            )
        else:
            contra_acc = str(get_account_by_number(company, "4.1.03"))

        dst_amt = quantize_money(to_decimal(tm_doc.destination_amount))
        if tm_doc.destination_currency == "VES":
            multi_currency = True
            rate = _resolve_bcv_rate(pdate, tm_doc.exchange_rate)
            amt_usd = ves_to_usd(dst_amt, rate)
            lines.append(
                _je_line_ves(
                    dst_acc,
                    debit_ves=dst_amt,
                    debit_usd=amt_usd,
                    rate_ves_per_usd=rate,
                    remark=remark,
                )
            )
        else:
            amt_usd = dst_amt
            lines.append(_je_line_usd(dst_acc, debit=amt_usd, remark=remark))
        lines.append(_je_line_usd(contra_acc, credit=amt_usd, remark=remark))

    elif mtype == "Egreso":
        src_acc = ensure_treasury_account_gl(tm_doc.source_account)
        mov_cat = str(getattr(tm_doc, "movement_category", "") or "").strip()
        exp_code = "5.1.07" if mov_cat == "Comisión Bancaria / IGTF" else "5.1.06"
        exp_acc = str(get_account_by_number(company, exp_code) or get_account_by_number(company, "5.1.06"))
        src_amt = quantize_money(to_decimal(tm_doc.source_amount))
        if tm_doc.source_currency == "VES":
            multi_currency = True
            rate = _resolve_bcv_rate(pdate, tm_doc.exchange_rate)
            amt_usd = ves_to_usd(src_amt, rate)
            lines.append(_je_line_usd(exp_acc, debit=amt_usd, remark=remark))
            lines.append(
                _je_line_ves(
                    src_acc,
                    credit_ves=src_amt,
                    credit_usd=amt_usd,
                    rate_ves_per_usd=rate,
                    remark=remark,
                )
            )
        else:
            amt_usd = src_amt
            lines.append(_je_line_usd(exp_acc, debit=amt_usd, remark=remark))
            lines.append(_je_line_usd(src_acc, credit=amt_usd, remark=remark))

    elif mtype == "Transferencia":
        src_acc = ensure_treasury_account_gl(tm_doc.source_account)
        dst_acc = ensure_treasury_account_gl(tm_doc.destination_account)
        amt = quantize_money(to_decimal(tm_doc.source_amount))
        fee = quantize_money(to_decimal(getattr(tm_doc, "bank_fee_amount", 0) or 0))
        total_src = quantize_money(amt + fee)
        fee_acc = str(get_account_by_number(company, "5.1.07") or get_account_by_number(company, "5.1.06"))

        if tm_doc.source_currency == "VES":
            multi_currency = True
            rate = _resolve_bcv_rate(pdate, tm_doc.exchange_rate)
            amt_usd = ves_to_usd(amt, rate)
            fee_usd = ves_to_usd(fee, rate) if fee > ZERO else ZERO
            total_src_usd = quantize_money(amt_usd + fee_usd)
            lines.append(_je_line_ves(dst_acc, debit_ves=amt, debit_usd=amt_usd, rate_ves_per_usd=rate, remark=remark))
            if fee_usd > ZERO:
                lines.append(_je_line_usd(fee_acc, debit=fee_usd, remark="Comisión bancaria / IGTF"))
            lines.append(
                _je_line_ves(
                    src_acc,
                    credit_ves=total_src,
                    credit_usd=total_src_usd,
                    rate_ves_per_usd=rate,
                    remark=remark,
                )
            )
        else:
            lines.append(_je_line_usd(dst_acc, debit=amt, remark=remark))
            if fee > ZERO:
                lines.append(_je_line_usd(fee_acc, debit=fee, remark="Comisión bancaria / IGTF"))
            lines.append(_je_line_usd(src_acc, credit=total_src, remark=remark))

    elif mtype == "Conversión":
        multi_currency = True
        src_acc = ensure_treasury_account_gl(tm_doc.source_account)
        dst_acc = ensure_treasury_account_gl(tm_doc.destination_account)
        bcv_rate = _resolve_bcv_rate(pdate, None)
        fx = compute_conversion_fx_diff(
            source_currency=tm_doc.source_currency,
            source_amount=tm_doc.source_amount,
            dest_currency=tm_doc.destination_currency,
            dest_amount=tm_doc.destination_amount,
            bcv_rate_ves_per_usd=bcv_rate,
        )
        src_amt = quantize_money(to_decimal(tm_doc.source_amount))
        dst_amt = quantize_money(to_decimal(tm_doc.destination_amount))
        fee = quantize_money(to_decimal(getattr(tm_doc, "bank_fee_amount", 0) or 0))
        total_src = quantize_money(src_amt + fee)
        fee_acc = str(get_account_by_number(company, "5.1.07") or get_account_by_number(company, "5.1.06"))

        if tm_doc.destination_currency == "VES":
            fee_usd = fee
            lines.append(
                _je_line_ves(
                    dst_acc,
                    debit_ves=dst_amt,
                    debit_usd=fx.destination_usd,
                    rate_ves_per_usd=bcv_rate,
                    remark=remark,
                )
            )
            if fee_usd > ZERO:
                lines.append(_je_line_usd(fee_acc, debit=fee_usd, remark="Comisión bancaria / IGTF en conversión"))
            lines.append(_je_line_usd(src_acc, credit=quantize_money(fx.source_usd + fee_usd), remark=remark))
        else:
            fee_usd = ves_to_usd(fee, bcv_rate) if fee > ZERO else ZERO
            lines.append(_je_line_usd(dst_acc, debit=fx.destination_usd, remark=remark))
            if fee_usd > ZERO:
                lines.append(_je_line_usd(fee_acc, debit=fee_usd, remark="Comisión bancaria / IGTF en conversión"))
            lines.append(
                _je_line_ves(
                    src_acc,
                    credit_ves=total_src,
                    credit_usd=quantize_money(fx.source_usd + fee_usd),
                    rate_ves_per_usd=bcv_rate,
                    remark=remark,
                )
            )

        if fx.gain_usd > ZERO:
            gain_acc = str(get_account_by_number(company, "4.2.01"))
            lines.append(_je_line_usd(gain_acc, credit=fx.gain_usd, remark="Ganancia cambiaria en conversión"))
        elif fx.loss_usd > ZERO:
            loss_acc = str(get_account_by_number(company, "5.2.01"))
            lines.append(_je_line_usd(loss_acc, debit=fx.loss_usd, remark="Pérdida cambiaria en conversión"))

    if not lines:
        return ""

    je_name = _insert_and_submit_je(
        company=company,
        posting_date=pdate,
        user_remark=remark,
        multi_currency=multi_currency,
        cheque_no=tm_doc.reference_number or tm_doc.name,
        accounts=lines,
    )
    if je_name:
        frappe.db.set_value("Treasury Movement", tm_doc.name, "erpnext_journal_entry", je_name, update_modified=False)
        tm_doc.erpnext_journal_entry = je_name
    return je_name


def post_payroll_provisions_journal_entry(payroll_run_doc: Any) -> str:
    """Contabiliza provisiones de vacaciones y utilidades de la corrida de nómina hacia 2.2.02."""
    if getattr(payroll_run_doc, "erpnext_provisions_je", None):
        return str(payroll_run_doc.erpnext_provisions_je)
    prov_usd = quantize_money(to_decimal(getattr(payroll_run_doc, "total_provisions_usd", 0) or 0))
    if prov_usd <= ZERO:
        return ""

    company = ensure_erpnext_accounting_ready()
    prov_vac_acc = str(get_account_by_number(company, "2.2.02"))
    included_in_expense = bool(int(getattr(payroll_run_doc, "include_provisions_in_expense", 0) or 0))
    if included_in_expense:
        # Ya fue cargado a 5.1.03 / 2.1.03 en el Condominium Expense; reclasificamos de 2.1.03 a 2.2.02
        debit_acc = str(get_account_by_number(company, "2.1.03"))
        remark = f"Reclasificación provisión vacaciones/utilidades nómina {payroll_run_doc.name} ({payroll_run_doc.period_key})"
    else:
        debit_acc = str(get_account_by_number(company, "5.1.04"))
        remark = f"Provisión vacaciones/utilidades LOTTT nómina {payroll_run_doc.name} ({payroll_run_doc.period_key})"

    je_name = _insert_and_submit_je(
        company=company,
        posting_date=payroll_run_doc.payment_date or payroll_run_doc.end_date,
        user_remark=remark,
        cheque_no=payroll_run_doc.name,
        accounts=[
            _je_line_usd(debit_acc, debit=prov_usd, remark=remark),
            _je_line_usd(prov_vac_acc, credit=prov_usd, remark=remark),
        ],
    )
    if je_name:
        frappe.db.set_value(
            "Condominium Payroll Run",
            payroll_run_doc.name,
            "erpnext_provisions_je",
            je_name,
            update_modified=False,
        )
        payroll_run_doc.erpnext_provisions_je = je_name
    return je_name


def post_opening_balance_batch_journal_entry(batch_doc: Any, fund_name_to_id: dict[str, str] | None = None) -> str:
    """Contabiliza CxC iniciales (1.1.03), Saldos a Favor (2.1.02) y Fondos iniciales (3.1.xx) contra 3.1.02."""
    import json

    if getattr(batch_doc, "erpnext_journal_entry", None):
        return str(batch_doc.erpnext_journal_entry)

    company = ensure_erpnext_accounting_ready()
    opening_eq_acc = str(get_account_by_number(company, "3.1.02"))
    cxc_acc = str(get_account_by_number(company, "1.1.03"))
    credit_bal_acc = str(get_account_by_number(company, "2.1.02"))

    recv_usd = quantize_money(to_decimal(getattr(batch_doc, "total_units_receivable_usd", 0) or 0))
    cred_usd = quantize_money(to_decimal(getattr(batch_doc, "total_units_credit_usd", 0) or 0))
    payload = json.loads(batch_doc.payload_json or "{}")

    lines: list[dict[str, Any]] = []
    net_debit = ZERO
    net_credit = ZERO

    if recv_usd > ZERO:
        lines.append(_je_line_usd(cxc_acc, debit=recv_usd, remark=f"Cartera inicial por cobrar · Lote {batch_doc.name}"))
        net_debit = quantize_money(net_debit + recv_usd)

    if cred_usd > ZERO:
        lines.append(_je_line_usd(credit_bal_acc, credit=cred_usd, remark=f"Saldos a favor iniciales · Lote {batch_doc.name}"))
        net_credit = quantize_money(net_credit + cred_usd)

    fmap = fund_name_to_id or {}
    for f in payload.get("funds", []):
        acc_bal = quantize_money(to_decimal(f.get("accounting_balance_usd") or 0))
        if acc_bal <= ZERO:
            continue
        fund_id = fmap.get(f["fund_name"]) or frappe.db.get_value(
            "Condominium Fund", {"fund_name": f["fund_name"]}, "name"
        )
        if not fund_id:
            continue
        fund_gl = ensure_fund_gl_account(str(fund_id))
        lines.append(_je_line_usd(fund_gl, credit=acc_bal, remark=f"Saldo inicial fondo {f['fund_name']}"))
        net_credit = quantize_money(net_credit + acc_bal)

    if not lines:
        return ""

    diff = quantize_money(net_debit - net_credit)
    if diff > ZERO:
        lines.append(_je_line_usd(opening_eq_acc, credit=diff, remark=f"Contrapartida saldos iniciales {batch_doc.name}"))
    elif diff < ZERO:
        lines.append(_je_line_usd(opening_eq_acc, debit=abs(diff), remark=f"Contrapartida saldos iniciales {batch_doc.name}"))

    je_name = _insert_and_submit_je(
        company=company,
        posting_date=batch_doc.cutoff_date,
        user_remark=f"Saldos Iniciales de Apertura · Lote {batch_doc.name}",
        cheque_no=batch_doc.name,
        accounts=lines,
    )
    if je_name:
        frappe.db.set_value("Opening Balance Batch", batch_doc.name, "erpnext_journal_entry", je_name, update_modified=False)
        batch_doc.erpnext_journal_entry = je_name
    return je_name


def post_labor_liability_journal_entry(llm_doc: Any) -> str:
    """Contabiliza provisiones, saldos iniciales, anticipos, pagos y liquidaciones finales LOTTT."""
    import json

    if getattr(llm_doc, "erpnext_journal_entry", None):
        return str(llm_doc.erpnext_journal_entry)

    company = ensure_erpnext_accounting_ready()
    mtype = llm_doc.movement_type
    exp_lottt_acc = str(get_account_by_number(company, "5.1.04"))
    prov_prest_acc = str(get_account_by_number(company, "2.2.01"))
    prov_vac_acc = str(get_account_by_number(company, "2.2.02"))
    adv_acc = str(get_account_by_number(company, "1.1.04"))
    opening_eq_acc = str(get_account_by_number(company, "3.1.02"))
    payable_payroll_acc = str(get_account_by_number(company, "2.1.03"))
    worker_label = (
        getattr(llm_doc, "worker_name", None)
        or (frappe.db.get_value("Condominium Worker", llm_doc.worker, "full_name") if getattr(llm_doc, "worker", None) else None)
        or llm_doc.worker
    )
    remark = f"Pasivo Laboral {llm_doc.name} ({mtype}) · {worker_label}"

    multi_currency = False
    lines: list[dict[str, Any]] = []

    if mtype == "Ajuste Saldo Inicial":
        g = quantize_money(to_decimal(getattr(llm_doc, "guarantee_delta_usd", 0) or 0))
        i = quantize_money(to_decimal(getattr(llm_doc, "interest_delta_usd", 0) or 0))
        a = quantize_money(to_decimal(getattr(llm_doc, "advances_delta_usd", 0) or 0))
        v = quantize_money(to_decimal(getattr(llm_doc, "vacation_delta_usd", 0) or 0))
        p = quantize_money(to_decimal(getattr(llm_doc, "profit_sharing_delta_usd", 0) or 0))
        prest_init = quantize_money(g + i)
        vac_init = quantize_money(v + p)
        if prest_init == ZERO and vac_init == ZERO and a == ZERO:
            return ""
        if a > ZERO:
            lines.append(_je_line_usd(adv_acc, debit=a, remark=f"Anticipos iniciales LOTTT · {llm_doc.worker}"))
        if prest_init > ZERO:
            lines.append(_je_line_usd(prov_prest_acc, credit=prest_init, remark=f"Garantía e intereses iniciales · {llm_doc.worker}"))
        if vac_init > ZERO:
            lines.append(_je_line_usd(prov_vac_acc, credit=vac_init, remark=f"Vacaciones y utilidades iniciales · {llm_doc.worker}"))
        net_credit = quantize_money(prest_init + vac_init - a)
        if net_credit > ZERO:
            lines.append(_je_line_usd(opening_eq_acc, debit=net_credit, remark=remark))
        elif net_credit < ZERO:
            lines.append(_je_line_usd(opening_eq_acc, credit=abs(net_credit), remark=remark))

    elif mtype in ("Provisión Trimestral", "Días Adicionales", "Intereses Prestaciones"):
        amount_usd = quantize_money(to_decimal(llm_doc.amount_usd or 0))
        if amount_usd <= ZERO:
            return ""
        lines = [
            _je_line_usd(exp_lottt_acc, debit=amount_usd, remark=remark),
            _je_line_usd(prov_prest_acc, credit=amount_usd, remark=remark),
        ]

    elif mtype == "Liquidación Final":
        amount_usd = quantize_money(to_decimal(llm_doc.amount_usd or 0))
        snap = json.loads(getattr(llm_doc, "snapshot_json", "") or "{}")
        prev_g = quantize_money(to_decimal(snap.get("accumulated_guarantee_usd") or 0))
        prev_i = quantize_money(to_decimal(snap.get("accumulated_interest_usd") or 0))
        prev_a = quantize_money(to_decimal(snap.get("accumulated_advances_usd") or 0))
        prev_v = quantize_money(to_decimal(snap.get("accumulated_vacation_provision_usd") or 0))
        prev_p = quantize_money(to_decimal(snap.get("accumulated_profit_sharing_provision_usd") or 0))

        close_prest = quantize_money(prev_g + prev_i)
        close_vac = quantize_money(prev_v + prev_p)
        prev_net_provisioned = quantize_money(close_prest + close_vac - prev_a)
        extra_expense_usd = quantize_money(amount_usd - prev_net_provisioned)

        if amount_usd == ZERO and close_prest == ZERO and close_vac == ZERO and prev_a == ZERO:
            return ""

        if close_prest > ZERO:
            lines.append(_je_line_usd(prov_prest_acc, debit=close_prest, remark="Cierre provisión prestaciones e intereses"))
        if close_vac > ZERO:
            lines.append(_je_line_usd(prov_vac_acc, debit=close_vac, remark="Cierre provisión vacaciones y utilidades"))
        if extra_expense_usd > ZERO:
            lines.append(_je_line_usd(exp_lottt_acc, debit=extra_expense_usd, remark="Ajuste / diferencial retroactividad LOTTT"))
        elif extra_expense_usd < ZERO:
            lines.append(_je_line_usd(exp_lottt_acc, credit=abs(extra_expense_usd), remark="Reversión exceso de provisión LOTTT"))
        if prev_a > ZERO:
            lines.append(_je_line_usd(adv_acc, credit=prev_a, remark="Compensación anticipos otorgados"))

        if amount_usd > ZERO:
            if llm_doc.treasury_account:
                bank_acc = ensure_treasury_account_gl(llm_doc.treasury_account)
                acc_cur = frappe.db.get_value("Treasury Account", llm_doc.treasury_account, "currency") or "USD"
                if acc_cur == "VES":
                    multi_currency = True
                    rate = _resolve_bcv_rate(llm_doc.movement_date, llm_doc.exchange_rate_usd_ves)
                    amt_ves = quantize_money(amount_usd * rate)
                    lines.append(
                        _je_line_ves(
                            bank_acc,
                            credit_ves=amt_ves,
                            credit_usd=amount_usd,
                            rate_ves_per_usd=rate,
                            remark=remark,
                        )
                    )
                else:
                    lines.append(_je_line_usd(bank_acc, credit=amount_usd, remark=remark))
            else:
                lines.append(_je_line_usd(payable_payroll_acc, credit=amount_usd, remark=remark))

    elif mtype in ("Anticipo", "Pago Intereses", "Pago Vacaciones", "Pago Utilidades"):
        amount_usd = quantize_money(to_decimal(llm_doc.amount_usd or 0))
        if amount_usd <= ZERO:
            return ""
        debit_acc = (
            adv_acc
            if mtype == "Anticipo"
            else (prov_vac_acc if mtype in ("Pago Vacaciones", "Pago Utilidades") else prov_prest_acc)
        )
        lines.append(_je_line_usd(debit_acc, debit=amount_usd, remark=remark))
        if llm_doc.treasury_account:
            bank_acc = ensure_treasury_account_gl(llm_doc.treasury_account)
            acc_cur = frappe.db.get_value("Treasury Account", llm_doc.treasury_account, "currency") or "USD"
            if acc_cur == "VES":
                multi_currency = True
                rate = _resolve_bcv_rate(llm_doc.movement_date, llm_doc.exchange_rate_usd_ves)
                amt_ves = quantize_money(amount_usd * rate)
                lines.append(
                    _je_line_ves(
                        bank_acc,
                        credit_ves=amt_ves,
                        credit_usd=amount_usd,
                        rate_ves_per_usd=rate,
                        remark=remark,
                    )
                )
            else:
                lines.append(_je_line_usd(bank_acc, credit=amount_usd, remark=remark))
        else:
            lines.append(_je_line_usd(payable_payroll_acc, credit=amount_usd, remark=remark))
    else:
        return ""

    if not lines:
        return ""

    je_name = _insert_and_submit_je(
        company=company,
        posting_date=llm_doc.movement_date,
        user_remark=remark,
        multi_currency=multi_currency,
        cheque_no=llm_doc.reference_number or llm_doc.name,
        accounts=lines,
    )
    if je_name:
        frappe.db.set_value("Labor Liability Movement", llm_doc.name, "erpnext_journal_entry", je_name, update_modified=False)
        llm_doc.erpnext_journal_entry = je_name
    return je_name


# ---------------------------------------------------------------------------
# Asiento Manual y Revaluación Cambiaria Mensual de Cuentas VES (NIC 21)
# ---------------------------------------------------------------------------


BASE_COA_NUMBERS: frozenset[str] = frozenset(row[0] for row in VE_CONDO_COA)

CONTROLLED_COA_LABELS: dict[str, str] = {
    "1.1.03": "Cobranzas / Cierres Mensuales (CxC Propietarios)",
    "1.1.04": "Nómina / Pasivo Laboral LOTTT (Anticipos)",
    "1.1.05": "Gastos Diferidos / Cierres Mensuales",
    "2.1.01": "Gastos y Proveedores (CxP)",
    "2.1.02": "Cobranzas y Reembolsos (Saldos a Favor)",
    "2.1.03": "Nómina y Pasivo Laboral",
    "2.2.01": "Pasivo Laboral LOTTT (Prestaciones)",
    "2.2.02": "Nómina y Pasivo Laboral LOTTT (Vacaciones/Utilidades)",
    "3.1.01": "Cierres Mensuales / Fondos LPH",
}


def get_controlled_accounts_map(company: str) -> dict[str, str]:
    """Devuelve {account_name: modulo_controlador} para cuentas sincronizadas por módulos operativos."""
    controlled: dict[str, str] = {}
    base_accs = frappe.get_all(
        "Account",
        filters={"company": company, "account_number": ["in", list(CONTROLLED_COA_LABELS.keys())]},
        fields=["name", "account_number"],
    )
    for row in base_accs:
        controlled[row["name"]] = CONTROLLED_COA_LABELS[row["account_number"]]

    for ta in frappe.get_all(
        "Treasury Account",
        filters={"erpnext_account": ["is", "set"]},
        fields=["account_name", "erpnext_account"],
    ):
        if ta.get("erpnext_account"):
            controlled[str(ta["erpnext_account"])] = f"Tesorería ({ta['account_name']})"

    for fund in frappe.get_all(
        "Condominium Fund",
        filters={"erpnext_account": ["is", "set"]},
        fields=["fund_name", "erpnext_account"],
    ):
        if fund.get("erpnext_account") and str(fund["erpnext_account"]) not in controlled:
            controlled[str(fund["erpnext_account"])] = f"Fondo LPH ({fund['fund_name']})"

    return controlled


def create_manual_journal_entry(
    *,
    posting_date: str,
    user_remark: str,
    lines: list[dict[str, Any]],
    exchange_rate_ves_per_usd: float | str | None = None,
    allow_controlled_accounts: bool = False,
) -> dict[str, Any]:
    """Crea y somete un asiento manual balanceado (USD o VES multi-moneda con entrada nativa VES)."""
    company = ensure_erpnext_accounting_ready()
    pdate = getdate(posting_date or nowdate())
    assert_accounting_period_open(pdate, "un asiento manual")

    cleaned_remark = (user_remark or "").strip()
    if len(cleaned_remark) < 3:
        frappe.throw("Ingresa un concepto o descripción para el asiento manual (mínimo 3 caracteres).")

    controlled_map = get_controlled_accounts_map(company)
    touched_controlled: list[str] = []

    normalized_for_validation: list[dict[str, Any]] = []
    je_accounts: list[dict[str, Any]] = []
    multi_currency = False

    for idx, raw in enumerate(lines, start=1):
        acc_name = str(raw.get("account") or "").strip()
        acc_info = frappe.db.get_value(
            "Account",
            {"name": acc_name, "company": company, "is_group": 0},
            ["name", "account_currency", "disabled"],
            as_dict=True,
        )
        if not acc_info:
            frappe.throw(f"Línea #{idx}: la cuenta contable '{acc_name}' no existe o es una cuenta grupo.")
        if int(acc_info.get("disabled") or 0):
            frappe.throw(f"Línea #{idx}: la cuenta contable '{acc_name}' está desactivada.")

        if acc_name in controlled_map:
            touched_controlled.append(f"{acc_name} ({controlled_map[acc_name]})")

        acc_cur = (acc_info.get("account_currency") or "USD").upper()
        dr_usd = quantize_money(to_decimal(raw.get("debit") or 0))
        cr_usd = quantize_money(to_decimal(raw.get("credit") or 0))
        dr_native = quantize_money(to_decimal(raw.get("debit_in_account_currency") or 0))
        cr_native = quantize_money(to_decimal(raw.get("credit_in_account_currency") or 0))
        line_remark = str(raw.get("user_remark") or cleaned_remark).strip()

        if acc_cur == "VES":
            multi_currency = True
            rate = _resolve_bcv_rate(pdate, exchange_rate_ves_per_usd)
            if dr_native > ZERO and cr_native > ZERO:
                frappe.throw(f"Línea #{idx}: no puedes indicar Debe y Haber en VES simultáneamente.")
            if dr_native > ZERO:
                dr_ves = dr_native
                cr_ves = ZERO
                if dr_usd <= ZERO:
                    dr_usd = ves_to_usd(dr_ves, rate)
            elif cr_native > ZERO:
                cr_ves = cr_native
                dr_ves = ZERO
                if cr_usd <= ZERO:
                    cr_usd = ves_to_usd(cr_ves, rate)
            else:
                dr_ves = quantize_money(dr_usd * rate) if dr_usd > ZERO else ZERO
                cr_ves = quantize_money(cr_usd * rate) if cr_usd > ZERO else ZERO

            normalized_for_validation.append({"account": acc_name, "debit": dr_usd, "credit": cr_usd})
            je_accounts.append(
                _je_line_ves(
                    acc_name,
                    debit_ves=dr_ves,
                    credit_ves=cr_ves,
                    debit_usd=dr_usd,
                    credit_usd=cr_usd,
                    rate_ves_per_usd=rate,
                    remark=line_remark,
                )
            )
        else:
            normalized_for_validation.append({"account": acc_name, "debit": dr_usd, "credit": cr_usd})
            je_accounts.append(_je_line_usd(acc_name, debit=dr_usd, credit=cr_usd, remark=line_remark))

    if touched_controlled and not allow_controlled_accounts:
        unique_touched = list(dict.fromkeys(touched_controlled))
        frappe.throw(
            "Este asiento manual afecta cuenta(s) controlada(s) por módulos operativos: "
            + "; ".join(unique_touched)
            + ". Registra la operación en su módulo origen para mantener conciliados los submayores, "
            + "o confirma explícitamente el ajuste manual (`allow_controlled_accounts=1`)."
        )

    try:
        total_dr, total_cr = validate_balanced_journal_lines(normalized_for_validation)
    except ValueError as exc:
        frappe.throw(str(exc))

    je_name = _insert_and_submit_je(
        company=company,
        posting_date=pdate,
        user_remark=f"[Manual] {cleaned_remark}",
        multi_currency=multi_currency,
        accounts=je_accounts,
    )
    return {
        "name": je_name,
        "posting_date": str(pdate),
        "total_debit_usd": float(total_dr),
        "total_credit_usd": float(total_cr),
        "multi_currency": multi_currency,
        "touched_controlled_accounts": list(dict.fromkeys(touched_controlled)),
    }


def preview_ves_revaluation(
    as_of_date: str | None = None,
    exchange_rate_ves_per_usd: float | str | None = None,
) -> dict[str, Any]:
    """Calcula la vista previa de revaluación NIC 21 para todas las cuentas VES hasta as_of_date."""
    company = ensure_erpnext_accounting_ready()
    resolved_date = str(getdate(as_of_date or nowdate()))
    rate = _resolve_bcv_rate(resolved_date, exchange_rate_ves_per_usd)

    ves_accounts = frappe.get_all(
        "Account",
        filters={"company": company, "account_currency": "VES", "is_group": 0},
        fields=["name", "account_number", "account_name"],
        order_by="account_name asc",
    )

    items: list[dict[str, Any]] = []
    total_gain = ZERO
    total_loss = ZERO

    for acc in ves_accounts:
        gl_sum = frappe.db.sql(
            """
            SELECT
                COALESCE(SUM(debit_in_account_currency - credit_in_account_currency), 0) AS bal_ves,
                COALESCE(SUM(debit - credit), 0) AS bal_usd
            FROM `tabGL Entry`
            WHERE company = %s AND account = %s AND is_cancelled = 0 AND posting_date <= %s
            """,
            (company, acc["name"], resolved_date),
            as_dict=True,
        )[0]
        rev = compute_ves_revaluation_delta(
            account=acc["name"],
            account_name=acc["account_name"],
            balance_ves=gl_sum["bal_ves"],
            book_balance_usd=gl_sum["bal_usd"],
            closing_rate_ves_per_usd=rate,
        )
        if rev.balance_ves == ZERO and rev.book_balance_usd == ZERO:
            continue
        if rev.diff_usd > ZERO:
            total_gain = quantize_money(total_gain + rev.diff_usd)
        elif rev.diff_usd < ZERO:
            total_loss = quantize_money(total_loss + abs(rev.diff_usd))

        items.append(
            {
                "account": rev.account,
                "account_name": rev.account_name,
                "balance_ves": float(rev.balance_ves),
                "book_balance_usd": float(rev.book_balance_usd),
                "fair_balance_usd": float(rev.fair_balance_usd),
                "diff_usd": float(rev.diff_usd),
            }
        )

    net_diff = quantize_money(total_gain - total_loss)
    return {
        "company": company,
        "as_of_date": resolved_date,
        "closing_rate_ves_per_usd": float(rate),
        "items": items,
        "total_gain_usd": float(total_gain),
        "total_loss_usd": float(total_loss),
        "net_diff_usd": float(net_diff),
        "has_adjustments": any(abs(to_decimal(i["diff_usd"])) >= Decimal("0.01") for i in items),
    }


def post_ves_revaluation(
    as_of_date: str | None = None,
    exchange_rate_ves_per_usd: float | str | None = None,
) -> dict[str, Any]:
    """Postea el Journal Entry `Exchange Gain Or Loss` ajustando los saldos USD de las cuentas VES."""
    preview = preview_ves_revaluation(as_of_date=as_of_date, exchange_rate_ves_per_usd=exchange_rate_ves_per_usd)
    company = preview["company"]
    pdate = getdate(preview["as_of_date"])
    assert_accounting_period_open(pdate, "la revaluación cambiaria VES")

    if not preview["has_adjustments"]:
        return {**preview, "journal_entry": None, "message": "Sin diferencias cambiarias por ajustar."}

    gain_acc = str(get_account_by_number(company, "4.2.01"))
    loss_acc = str(get_account_by_number(company, "5.2.01"))

    je_lines: list[dict[str, Any]] = []
    for item in preview["items"]:
        diff = quantize_money(to_decimal(item["diff_usd"]))
        if abs(diff) < Decimal("0.01"):
            continue
        if diff > ZERO:
            # Sube el valor en USD de la cuenta VES (account_currency_amount = 0, solo ajusta USD!)
            je_lines.append(
                {
                    "account": item["account"],
                    "account_currency": "VES",
                    "exchange_rate": 0.0,
                    "debit_in_account_currency": 0.0,
                    "credit_in_account_currency": 0.0,
                    "debit": float(diff),
                    "credit": 0.0,
                    "user_remark": f"Revaluación VES al {preview['as_of_date']} @ {preview['closing_rate_ves_per_usd']}",
                }
            )
            je_lines.append(_je_line_usd(gain_acc, credit=diff, remark=f"Ganancia cambiaria {item['account_name']}"))
        else:
            loss_amt = abs(diff)
            je_lines.append(_je_line_usd(loss_acc, debit=loss_amt, remark=f"Pérdida cambiaria {item['account_name']}"))
            je_lines.append(
                {
                    "account": item["account"],
                    "account_currency": "VES",
                    "exchange_rate": 0.0,
                    "debit_in_account_currency": 0.0,
                    "credit_in_account_currency": 0.0,
                    "debit": 0.0,
                    "credit": float(loss_amt),
                    "user_remark": f"Revaluación VES al {preview['as_of_date']} @ {preview['closing_rate_ves_per_usd']}",
                }
            )

    je_name = _insert_and_submit_je(
        company=company,
        posting_date=pdate,
        voucher_type="Exchange Gain Or Loss",
        multi_currency=True,
        user_remark=(
            f"[Revaluación NIC 21] Cuentas VES al {preview['as_of_date']} "
            f"(Tasa cierre BCV: {preview['closing_rate_ves_per_usd']} VES/USD)"
        ),
        accounts=je_lines,
    )
    return {
        **preview,
        "journal_entry": je_name,
        "message": f"Asiento de revaluación cambiaria {je_name} registrado correctamente.",
    }


# ---------------------------------------------------------------------------
# Cierre de Ejercicio Fiscal, Mayor Analítico, Conciliación y Gestión de COA
# ---------------------------------------------------------------------------


def preview_fiscal_year_close(fiscal_year: int) -> dict[str, Any]:
    """Calcula la vista previa del cierre anual de cuentas nominales (4.x y 5.x -> 3.2.01)."""
    company = ensure_erpnext_accounting_ready()
    year_int = int(fiscal_year)
    closing_date = f"{year_int:04d}-12-31"

    existing_closing = frappe.db.get_value(
        "Journal Entry",
        {
            "company": company,
            "docstatus": 1,
            "cheque_no": f"CIERRE-FISCAL-{year_int}",
        },
        "name",
    )

    accounts, gl_rows = _fetch_accounts_and_gl(company, to_date=closing_date)
    calc = compute_fiscal_year_closing_lines(accounts, gl_rows, year_int)
    retained_acc = str(get_account_by_number(company, "3.2.01") or "")
    return {
        "company": company,
        "retained_earnings_account": retained_acc,
        "existing_closing_entry": existing_closing or None,
        **calc,
    }


def post_fiscal_year_close(fiscal_year: int, lock_period: bool = True) -> dict[str, Any]:
    """Postea el asiento `Closing Entry` al YYYY-12-31 cerrando cuentas 4.x/5.x contra 3.2.01."""
    preview = preview_fiscal_year_close(fiscal_year)
    company = preview["company"]
    closing_date = preview["closing_date"]
    assert_accounting_period_open(closing_date, f"el cierre fiscal {fiscal_year}")

    if preview["existing_closing_entry"]:
        frappe.throw(
            f"El ejercicio fiscal {fiscal_year} ya posee un asiento de cierre activo ({preview['existing_closing_entry']})."
        )
    if not preview["has_entries"]:
        return {
            **preview,
            "journal_entry": None,
            "locked_until": get_accounting_lock_date(),
            "message": f"No existen saldos abiertos en cuentas de Ingresos o Gastos al {closing_date}.",
        }

    retained_acc = str(get_account_by_number(company, "3.2.01"))
    je_lines: list[dict[str, Any]] = []
    for row in preview["lines"]:
        je_lines.append(
            _je_line_usd(
                row["account"],
                debit=to_decimal(row["debit_usd"]),
                credit=to_decimal(row["credit_usd"]),
                remark=f"Cierre fiscal {fiscal_year}",
            )
        )

    net_result = quantize_money(to_decimal(preview["net_result_usd"]))
    if net_result > ZERO:
        je_lines.append(
            _je_line_usd(
                retained_acc,
                credit=net_result,
                remark=f"Excedente del ejercicio {fiscal_year}",
            )
        )
    elif net_result < ZERO:
        je_lines.append(
            _je_line_usd(
                retained_acc,
                debit=abs(net_result),
                remark=f"Déficit del ejercicio {fiscal_year}",
            )
        )

    je_name = _insert_and_submit_je(
        company=company,
        posting_date=closing_date,
        voucher_type="Journal Entry",
        cheque_no=f"CIERRE-FISCAL-{fiscal_year}",
        user_remark=f"[Cierre Fiscal {fiscal_year}] Cierre de cuentas de ingresos y gastos al {closing_date}",
        accounts=je_lines,
    )

    locked_until = get_accounting_lock_date()
    if lock_period:
        if not locked_until or str(getdate(closing_date)) > str(getdate(locked_until)):
            frappe.db.set_single_value("Condominium Settings", "accounting_locked_until", closing_date)
            locked_until = closing_date

    return {
        **preview,
        "journal_entry": je_name,
        "locked_until": locked_until,
        "message": f"Cierre fiscal {fiscal_year} contabilizado ({je_name}).",
    }


def _fetch_accounts_and_gl(company: str, to_date: str | None = None) -> tuple[list[dict], list[dict]]:
    accounts = frappe.get_all(
        "Account",
        filters={"company": company},
        fields=[
            "name",
            "account_number",
            "account_name",
            "parent_account",
            "root_type",
            "account_currency",
            "is_group",
            "disabled",
            "lft",
            "rgt",
        ],
        order_by="lft asc",
    )
    params: list[Any] = [company]
    date_clause = ""
    if to_date:
        date_clause = " AND gle.posting_date <= %s"
        params.append(to_date)

    gl_rows = frappe.db.sql(
        f"""
        SELECT
            gle.account,
            gle.posting_date,
            gle.debit,
            gle.credit,
            gle.debit_in_account_currency,
            gle.credit_in_account_currency,
            CASE
                WHEN je.cheque_no LIKE 'CIERRE-FISCAL-%%' THEN 'Closing Entry'
                ELSE COALESCE(je.voucher_type, gle.voucher_type)
            END AS voucher_type
        FROM `tabGL Entry` gle
        LEFT JOIN `tabJournal Entry` je
            ON gle.voucher_type = 'Journal Entry' AND je.name = gle.voucher_no
        WHERE gle.company = %s AND gle.is_cancelled = 0 {date_clause}
        ORDER BY gle.posting_date ASC, gle.creation ASC
        """,
        tuple(params),
        as_dict=True,
    )
    return accounts, gl_rows


def get_account_ledger(
    account: str,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict[str, Any]:
    """Devuelve el Mayor Analítico de una cuenta hoja con saldo inicial y saldo corrido USD/VES."""
    company = ensure_erpnext_accounting_ready()
    acc = frappe.db.get_value(
        "Account",
        {"name": account, "company": company},
        ["name", "account_number", "account_name", "root_type", "account_currency", "is_group"],
        as_dict=True,
    )
    if not acc:
        frappe.throw(f"No se encontró la cuenta contable '{account}'.", frappe.DoesNotExistError)

    resolved_to = str(getdate(to_date or nowdate()))
    resolved_from = str(getdate(from_date)) if from_date else f"{resolved_to[:4]}-01-01"

    opening = frappe.db.sql(
        """
        SELECT
            COALESCE(SUM(debit - credit), 0) AS raw_usd,
            COALESCE(SUM(debit_in_account_currency - credit_in_account_currency), 0) AS raw_cur
        FROM `tabGL Entry`
        WHERE company = %s AND account = %s AND is_cancelled = 0 AND posting_date < %s
        """,
        (company, acc["name"], resolved_from),
        as_dict=True,
    )[0]

    entries = frappe.db.sql(
        """
        SELECT
            gle.name,
            gle.posting_date,
            CASE
                WHEN je.cheque_no LIKE 'CIERRE-FISCAL-%%' THEN 'Closing Entry'
                ELSE COALESCE(je.voucher_type, gle.voucher_type)
            END AS voucher_type,
            gle.voucher_no,
            gle.against,
            COALESCE(NULLIF(gle.remarks, ''), je.user_remark, '') AS remarks,
            gle.debit,
            gle.credit,
            gle.debit_in_account_currency,
            gle.credit_in_account_currency
        FROM `tabGL Entry` gle
        LEFT JOIN `tabJournal Entry` je
            ON gle.voucher_type = 'Journal Entry' AND je.name = gle.voucher_no
        WHERE gle.company = %s
          AND gle.account = %s
          AND gle.is_cancelled = 0
          AND gle.posting_date >= %s
          AND gle.posting_date <= %s
        ORDER BY gle.posting_date ASC, gle.creation ASC
        """,
        (company, acc["name"], resolved_from, resolved_to),
        as_dict=True,
    )

    ledger = build_account_ledger_rows(
        opening_raw_usd=opening["raw_usd"],
        opening_raw_cur=opening["raw_cur"],
        entries=entries,
        root_type=acc["root_type"] or "Asset",
    )
    return {
        "company": company,
        "account": acc["name"],
        "account_number": acc.get("account_number") or "",
        "account_name": acc.get("account_name") or acc["name"],
        "root_type": acc.get("root_type") or "",
        "account_currency": acc.get("account_currency") or "USD",
        "from_date": resolved_from,
        "to_date": resolved_to,
        **ledger,
    }


def get_accounting_reconciliation_health(as_of_date: str | None = None) -> dict[str, Any]:
    """Compara los saldos operativos actuales contra los saldos acumulados del Libro Mayor (ERPNext GL)."""
    company = ensure_erpnext_accounting_ready()
    resolved_date = str(getdate(as_of_date or nowdate()))
    coa = list_chart_of_accounts_with_balances(as_of_date=resolved_date)
    by_code = {str(a["account_number"]): a for a in coa["items"] if a.get("account_number")}

    def _gl_usd(code: str) -> Decimal:
        row = by_code.get(code)
        return quantize_money(to_decimal((row or {}).get("balance_usd") or 0))

    def _gl_cur(code: str) -> Decimal:
        row = by_code.get(code)
        return quantize_money(to_decimal((row or {}).get("balance_account_currency") or 0))

    # 1. Tesorería USD (cuentas activas e inactivas con saldo)
    op_treasury_usd = quantize_money(
        to_decimal(
            frappe.db.sql(
                "SELECT COALESCE(SUM(current_balance), 0) FROM `tabTreasury Account` WHERE currency = 'USD'"
            )[0][0]
        )
    )
    gl_treasury_usd = _gl_usd("1.1.01")

    # 2. Tesorería VES (saldo nativo en bolívares)
    op_treasury_ves = quantize_money(
        to_decimal(
            frappe.db.sql(
                "SELECT COALESCE(SUM(current_balance), 0) FROM `tabTreasury Account` WHERE currency = 'VES'"
            )[0][0]
        )
    )
    gl_treasury_ves = _gl_cur("1.1.02")

    # 3. CxC Propietarios (unidades)
    op_cxc_usd = quantize_money(
        to_decimal(
            frappe.db.sql(
                "SELECT COALESCE(SUM(current_balance_usd), 0) FROM `tabCondominium Unit`"
            )[0][0]
        )
    )
    gl_cxc_usd = _gl_usd("1.1.03")

    # 4. Saldos a Favor Propietarios
    op_credit_usd = quantize_money(
        to_decimal(
            frappe.db.sql(
                "SELECT COALESCE(SUM(credit_balance_usd), 0) FROM `tabCondominium Unit`"
            )[0][0]
        )
    )
    gl_credit_usd = _gl_usd("2.1.02")

    # 5. CxP Proveedores (gastos sometidos pendientes que no sean nómina 5.1.03)
    pending_expenses = frappe.get_all(
        "Condominium Expense",
        filters={"docstatus": 1, "outstanding_usd": [">", 0]},
        fields=["category", "outstanding_usd"],
    )
    op_cxp_suppliers = ZERO
    for e in pending_expenses:
        if map_expense_category_to_account_code(e.get("category")) != "5.1.03":
            op_cxp_suppliers = quantize_money(op_cxp_suppliers + to_decimal(e.get("outstanding_usd") or 0))
    gl_cxp_suppliers = _gl_usd("2.1.01")

    # 6. Fondos Patrimoniales LPH (excluyendo Prestaciones que van a 2.2.01 y 3.1.02 Apertura)
    op_funds_usd = quantize_money(
        to_decimal(
            frappe.db.sql(
                """
                SELECT COALESCE(SUM(accounting_balance_usd), 0)
                FROM `tabCondominium Fund`
                WHERE fund_type != 'Prestaciones' AND status = 'Activo'
                """
            )[0][0]
        )
    )
    gl_funds_group = _gl_usd("3.1")
    gl_opening_eq = _gl_usd("3.1.02")
    gl_funds_usd = quantize_money(gl_funds_group - gl_opening_eq)

    checks_raw = [
        ("treasury_usd", "Tesorería USD (1.1.01)", "USD", op_treasury_usd, gl_treasury_usd),
        ("treasury_ves", "Tesorería VES Nativo (1.1.02)", "VES", op_treasury_ves, gl_treasury_ves),
        ("cxc_owners", "CxC Propietarios (1.1.03)", "USD", op_cxc_usd, gl_cxc_usd),
        ("owner_credits", "Saldos a Favor Propietarios (2.1.02)", "USD", op_credit_usd, gl_credit_usd),
        ("cxp_suppliers", "CxP Proveedores (2.1.01)", "USD", op_cxp_suppliers, gl_cxp_suppliers),
        ("lph_funds", "Fondos Patrimoniales LPH (3.1.xx)", "USD", op_funds_usd, gl_funds_usd),
    ]

    checks: list[dict[str, Any]] = []
    discrepancy_count = 0
    for key, label, currency, op_val, gl_val in checks_raw:
        diff = quantize_money(op_val - gl_val)
        is_ok = abs(diff) <= Decimal("0.01")
        if not is_ok:
            discrepancy_count += 1
        checks.append(
            {
                "key": key,
                "label": label,
                "currency": currency,
                "operational_balance": float(op_val),
                "gl_balance": float(gl_val),
                "difference": float(diff),
                "is_reconciled": is_ok,
            }
        )

    # Revisar si hay diferencial cambiario VES sin revaluar a la fecha de corte
    reval_pending_usd = 0.0
    try:
        reval = preview_ves_revaluation(as_of_date=resolved_date)
        if reval.get("has_adjustments"):
            reval_pending_usd = float(reval.get("net_diff_usd") or 0.0)
    except Exception:
        reval_pending_usd = 0.0

    return {
        "company": company,
        "as_of_date": resolved_date,
        "all_reconciled": discrepancy_count == 0,
        "discrepancy_count": discrepancy_count,
        "ves_revaluation_pending_usd": reval_pending_usd,
        "checks": checks,
    }


def create_custom_accounting_account(
    *,
    parent_account: str,
    account_name: str,
    account_currency: str = "USD",
    account_number: str | None = None,
) -> dict[str, Any]:
    """Crea una subcuenta hoja personalizada bajo cualquier cuenta grupo del Plan de Cuentas VE."""
    company = ensure_erpnext_accounting_ready()
    cleaned_name = (account_name or "").strip()
    if len(cleaned_name) < 2:
        frappe.throw("El nombre de la cuenta contable debe tener al menos 2 caracteres.")

    parent = frappe.db.get_value(
        "Account",
        {"name": parent_account, "company": company},
        ["name", "account_number", "root_type", "is_group", "account_currency", "account_type"],
        as_dict=True,
    )
    if not parent:
        frappe.throw(f"No se encontró la cuenta padre '{parent_account}'.")
    if not int(parent.get("is_group") or 0):
        frappe.throw("Solo puedes crear subcuentas debajo de una cuenta grupo.")

    cur = (account_currency or parent.get("account_currency") or "USD").strip().upper()
    if cur not in ("USD", "VES"):
        frappe.throw("La moneda de la cuenta debe ser USD o VES.")

    parent_code = str(parent.get("account_number") or "").strip()
    resolved_code = (account_number or "").strip()
    if not resolved_code:
        resolved_code = _next_child_account_number(company, parent_code or "9", parent["name"])
    elif frappe.db.exists("Account", {"company": company, "account_number": resolved_code}):
        frappe.throw(f"Ya existe una cuenta con el código '{resolved_code}'.")

    if frappe.db.exists("Account", {"company": company, "account_name": cleaned_name, "parent_account": parent["name"]}):
        frappe.throw(f"Ya existe una cuenta llamada '{cleaned_name}' bajo '{parent['name']}'.")

    payload: dict[str, Any] = {
        "doctype": "Account",
        "company": company,
        "account_number": resolved_code,
        "account_name": cleaned_name,
        "parent_account": parent["name"],
        "root_type": parent["root_type"],
        "is_group": 0,
        "account_currency": cur,
    }
    if parent.get("account_type"):
        payload["account_type"] = parent["account_type"]

    doc = frappe.get_doc(payload)
    doc.insert(ignore_permissions=True)
    return {
        "name": doc.name,
        "account_number": doc.account_number,
        "account_name": doc.account_name,
        "parent_account": doc.parent_account,
        "root_type": doc.root_type,
        "account_currency": doc.account_currency,
    }


def toggle_accounting_account_disabled(account_name: str, disabled: bool) -> dict[str, Any]:
    """Desactiva o reactiva una cuenta personalizada (prohibido sobre cuentas base, grupos, controladas o con saldo)."""
    company = ensure_erpnext_accounting_ready()
    acc = frappe.db.get_value(
        "Account",
        {"name": account_name, "company": company},
        ["name", "account_number", "account_name", "is_group", "disabled"],
        as_dict=True,
    )
    if not acc:
        frappe.throw(f"No se encontró la cuenta '{account_name}'.")
    if int(acc.get("is_group") or 0):
        frappe.throw("No se puede desactivar una cuenta grupo.")
    if str(acc.get("account_number") or "") in BASE_COA_NUMBERS:
        frappe.throw("No se puede desactivar una cuenta del Plan de Cuentas base del condominio.")

    controlled = get_controlled_accounts_map(company)
    if acc["name"] in controlled:
        frappe.throw(f"No se puede desactivar esta cuenta porque está vinculada a {controlled[acc['name']]}.")

    if disabled:
        bal = frappe.db.sql(
            """
            SELECT COALESCE(SUM(debit - credit), 0)
            FROM `tabGL Entry`
            WHERE company = %s AND account = %s AND is_cancelled = 0
            """,
            (company, acc["name"]),
        )[0][0]
        if quantize_money(to_decimal(bal)) != ZERO:
            frappe.throw(
                f"No se puede desactivar '{acc['account_name']}' porque mantiene un saldo contable distinto de cero ({quantize_money(bal)} USD)."
            )

    frappe.db.set_value("Account", acc["name"], "disabled", 1 if disabled else 0)
    return {
        "name": acc["name"],
        "disabled": 1 if disabled else 0,
        "message": (
            f"Cuenta '{acc['account_name']}' desactivada."
            if disabled
            else f"Cuenta '{acc['account_name']}' reactivada."
        ),
    }


def get_financial_statements(
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict[str, Any]:
    company = ensure_erpnext_accounting_ready()
    resolved_to = str(getdate(to_date or nowdate()))
    resolved_from = str(getdate(from_date)) if from_date else f"{resolved_to[:4]}-01-01"
    accounts, gl_rows = _fetch_accounts_and_gl(company, to_date=resolved_to)
    stmts = build_financial_statements_from_gl(accounts, gl_rows, from_date=resolved_from, to_date=resolved_to)
    stmts["company"] = company
    stmts["currency"] = "USD"
    return stmts


def list_chart_of_accounts_with_balances(as_of_date: str | None = None) -> dict[str, Any]:
    company = ensure_erpnext_accounting_ready()
    resolved_date = str(getdate(as_of_date or nowdate()))
    accounts, gl_rows = _fetch_accounts_and_gl(company, to_date=resolved_date)

    leaf_usd: dict[str, Decimal] = {}
    leaf_cur: dict[str, Decimal] = {}
    for row in gl_rows:
        acc = row["account"]
        leaf_usd[acc] = quantize_money(leaf_usd.get(acc, ZERO) + to_decimal(row["debit"]) - to_decimal(row["credit"]))
        leaf_cur[acc] = quantize_money(
            leaf_cur.get(acc, ZERO)
            + to_decimal(row["debit_in_account_currency"])
            - to_decimal(row["credit_in_account_currency"])
        )

    parent_map = {a["name"]: a.get("parent_account") for a in accounts}
    acc_by_name = {a["name"]: a for a in accounts}

    def compute_depth(acc_name: str) -> int:
        d = 0
        cur = parent_map.get(acc_name)
        while cur and cur in parent_map and d < 10:
            d += 1
            cur = parent_map.get(cur)
        return d

    # Acumular saldos de hojas hacia sus grupos padres (NestedSet roll-up)
    rolled_usd: dict[str, Decimal] = dict(leaf_usd)
    rolled_cur: dict[str, Decimal] = dict(leaf_cur)
    for acc_name, amt_usd in leaf_usd.items():
        amt_cur = leaf_cur.get(acc_name, ZERO)
        leaf_currency = (acc_by_name.get(acc_name, {}).get("account_currency") or "USD").upper()
        parent = parent_map.get(acc_name)
        guard = 0
        while parent and parent in acc_by_name and guard < 10:
            rolled_usd[parent] = quantize_money(rolled_usd.get(parent, ZERO) + amt_usd)
            parent_currency = (acc_by_name[parent].get("account_currency") or "USD").upper()
            if parent_currency == leaf_currency:
                rolled_cur[parent] = quantize_money(rolled_cur.get(parent, ZERO) + amt_cur)
            parent = parent_map.get(parent)
            guard += 1

    controlled_map = get_controlled_accounts_map(company)
    items = []
    for a in accounts:
        rt = a.get("root_type")
        raw_usd = rolled_usd.get(a["name"], ZERO)
        raw_cur = rolled_cur.get(a["name"], ZERO)
        display_usd = quantize_money(-raw_usd) if rt in ("Liability", "Equity", "Income") else raw_usd
        display_cur = quantize_money(-raw_cur) if rt in ("Liability", "Equity", "Income") else raw_cur
        acc_num = a.get("account_number") or ""
        ctrl = controlled_map.get(a["name"])
        items.append(
            {
                "name": a["name"],
                "account_number": acc_num,
                "account_name": a.get("account_name") or a["name"],
                "parent_account": a.get("parent_account") or "",
                "root_type": rt or "",
                "account_currency": a.get("account_currency") or "USD",
                "is_group": int(a.get("is_group") or 0),
                "disabled": int(a.get("disabled") or 0),
                "is_base_account": acc_num in BASE_COA_NUMBERS,
                "is_controlled": bool(ctrl),
                "controlled_by": ctrl,
                "depth": compute_depth(a["name"]),
                "balance_usd": float(display_usd),
                "balance_account_currency": float(display_cur),
            }
        )
    return {"company": company, "as_of_date": resolved_date, "items": items}


LINKED_JE_DOCTYPES: tuple[tuple[str, str], ...] = (
    ("Condominium Expense", "erpnext_journal_entry"),
    ("Monthly Settlement", "erpnext_journal_entry"),
    ("Condominium Payment", "erpnext_journal_entry"),
    ("Treasury Movement", "erpnext_journal_entry"),
    ("Labor Liability Movement", "erpnext_journal_entry"),
    ("Opening Balance Batch", "erpnext_journal_entry"),
    ("Condominium Payroll Run", "erpnext_provisions_je"),
)


def list_journal_entries_for_company(
    from_date: str | None = None,
    to_date: str | None = None,
    voucher_type: str | None = None,
    search: str | None = None,
    source_module: str | None = None,
    include_cancelled: bool = True,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    company = ensure_erpnext_accounting_ready()
    filters: dict[str, Any] = {"company": company}
    if from_date and to_date:
        filters["posting_date"] = ["between", [str(getdate(from_date)), str(getdate(to_date))]]
    elif from_date:
        filters["posting_date"] = [">=", str(getdate(from_date))]
    elif to_date:
        filters["posting_date"] = ["<=", str(getdate(to_date))]
    if voucher_type:
        filters["voucher_type"] = voucher_type
    if not include_cancelled:
        filters["docstatus"] = 1

    all_items = frappe.get_all(
        "Journal Entry",
        filters=filters,
        fields=[
            "name",
            "posting_date",
            "voucher_type",
            "total_debit",
            "total_credit",
            "multi_currency",
            "cheque_no",
            "user_remark",
            "docstatus",
        ],
        order_by="posting_date desc, creation desc",
        limit=2000,
    )

    je_names = [i["name"] for i in all_items]
    linked_source_map: dict[str, tuple[str, str]] = {}
    if je_names:
        for dt, fieldname in LINKED_JE_DOCTYPES:
            for row in frappe.get_all(
                dt,
                filters={fieldname: ["in", je_names]},
                fields=["name", fieldname],
            ):
                je_id = row.get(fieldname)
                if je_id:
                    linked_source_map[str(je_id)] = (dt, row["name"])

    q = (search or "").strip().lower()
    src_filter = (source_module or "").strip()

    filtered: list[dict[str, Any]] = []
    for item in all_items:
        src = linked_source_map.get(item["name"])
        item["source_doctype"] = src[0] if src else None
        item["source_name"] = src[1] if src else None
        item["can_cancel_directly"] = bool(item["docstatus"] == 1 and src is None)

        if src_filter:
            is_fiscal_close = str(item.get("cheque_no") or "").startswith("CIERRE-FISCAL-") or item.get("voucher_type") == "Closing Entry"
            if src_filter == "Manual":
                if src is not None or is_fiscal_close or item.get("voucher_type") == "Exchange Gain Or Loss":
                    continue
            elif src_filter == "Exchange Gain Or Loss":
                if item.get("voucher_type") != "Exchange Gain Or Loss":
                    continue
            elif src_filter == "Closing Entry":
                if not is_fiscal_close:
                    continue
            elif item["source_doctype"] != src_filter:
                continue

        if q:
            haystack = " ".join(
                [
                    str(item.get("name") or ""),
                    str(item.get("user_remark") or ""),
                    str(item.get("cheque_no") or ""),
                    str(item.get("source_doctype") or ""),
                    str(item.get("source_name") or ""),
                    str(item.get("voucher_type") or ""),
                ]
            ).lower()
            if q not in haystack:
                continue

        filtered.append(item)

    total_count = len(filtered)
    start = max(0, int(offset or 0))
    lim = max(1, min(500, int(limit or 100)))
    page_items = filtered[start : start + lim]

    return {
        "company": company,
        "total_count": total_count,
        "limit": lim,
        "offset": start,
        "items": page_items,
    }
