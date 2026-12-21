"""Servicios puros de Reportes Financieros y Pasivo Laboral (RF-11 / A14).

Todos los cálculos emplean aritmética Decimal (ROUND_HALF_UP) y producen estructuras
JSON listas tanto para el panel web como para exportación CSV/XLSX.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Sequence

from condominium_management.services.labor_liability import calculate_final_settlement
from condominium_management.services.money import (
    ZERO,
    quantize_money,
    to_decimal,
    usd_to_ves,
    ves_to_usd,
)
from condominium_management.services.payroll import LotttParams


def _rate_or_none(rate: Decimal | str | float | None) -> Decimal | None:
    if rate is None or rate == "":
        return None
    dec = to_decimal(rate, "exchange_rate_usd_ves")
    if dec <= ZERO:
        raise ValueError("La tasa de cambio USD/VES debe ser mayor a cero.")
    return dec


def _to_usd(amount: Decimal, currency: str, rate: Decimal | None) -> Decimal:
    amt = quantize_money(amount)
    if currency == "USD":
        return amt
    if currency == "VES":
        if rate is None:
            return ZERO
        return ves_to_usd(amt, rate)
    raise ValueError(f"Moneda no soportada: {currency}")


@dataclass(frozen=True)
class ReportTreasuryMovementInput:
    movement_id: str
    movement_date: str
    movement_type: str  # Ingreso | Egreso | Transferencia | Conversión | Saldo Inicial
    source_currency: str
    source_amount: Decimal
    destination_currency: str
    destination_amount: Decimal
    exchange_rate: Decimal | None = None


@dataclass(frozen=True)
class ReportExpenseInput:
    expense_id: str
    period_key: str
    expense_date: str
    expense_type: str  # Común | Exclusivo
    category: str
    supplier_name: str
    original_currency: str
    original_amount: Decimal
    amount_usd: Decimal
    is_paid: bool = False


@dataclass(frozen=True)
class ReportNoticeSummaryInput:
    notice_id: str
    period_key: str
    total_usd: Decimal
    outstanding_usd: Decimal
    is_opening_balance: bool = False


def build_income_vs_expense_report(
    movements: Sequence[ReportTreasuryMovementInput],
    expenses: Sequence[ReportExpenseInput],
    notices: Sequence[ReportNoticeSummaryInput],
    from_date: str | None = None,
    to_date: str | None = None,
    period_key: str | None = None,
    exchange_rate_usd_ves: Decimal | str | float | None = None,
) -> dict[str, Any]:
    """Genera relación Ingresos vs. Egresos (Base Caja real + Base Devengada)."""
    default_rate = _rate_or_none(exchange_rate_usd_ves)

    cash_income_usd = ZERO
    cash_income_ves = ZERO
    cash_income_equiv_usd = ZERO

    cash_expense_usd = ZERO
    cash_expense_ves = ZERO
    cash_expense_equiv_usd = ZERO

    income_count = 0
    expense_movement_count = 0

    for m in movements:
        rate = m.exchange_rate if (m.exchange_rate and m.exchange_rate > ZERO) else default_rate
        if m.movement_type == "Ingreso":
            income_count += 1
            amt = quantize_money(m.destination_amount)
            if m.destination_currency == "USD":
                cash_income_usd = quantize_money(cash_income_usd + amt)
            elif m.destination_currency == "VES":
                cash_income_ves = quantize_money(cash_income_ves + amt)
            cash_income_equiv_usd = quantize_money(
                cash_income_equiv_usd + _to_usd(amt, m.destination_currency, rate)
            )
        elif m.movement_type == "Egreso":
            expense_movement_count += 1
            amt = quantize_money(m.source_amount)
            if m.source_currency == "USD":
                cash_expense_usd = quantize_money(cash_expense_usd + amt)
            elif m.source_currency == "VES":
                cash_expense_ves = quantize_money(cash_expense_ves + amt)
            cash_expense_equiv_usd = quantize_money(
                cash_expense_equiv_usd + _to_usd(amt, m.source_currency, rate)
            )

    net_cash_usd = quantize_money(cash_income_usd - cash_expense_usd)
    net_cash_ves = quantize_money(cash_income_ves - cash_expense_ves)
    net_cash_equiv_usd = quantize_money(cash_income_equiv_usd - cash_expense_equiv_usd)

    # Base devengada (facturado en avisos ordinarios vs gastos sometidos)
    billed_usd = quantize_money(
        sum((n.total_usd for n in notices if not n.is_opening_balance), ZERO)
    )
    billed_outstanding_usd = quantize_money(
        sum((n.outstanding_usd for n in notices if not n.is_opening_balance), ZERO)
    )
    billed_collected_usd = quantize_money(max(ZERO, billed_usd - billed_outstanding_usd))
    collection_rate_pct = (
        quantize_money((billed_collected_usd / billed_usd) * Decimal("100"))
        if billed_usd > ZERO
        else ZERO
    )

    accrued_expenses_usd = quantize_money(sum((e.amount_usd for e in expenses), ZERO))
    accrued_paid_expenses_usd = quantize_money(
        sum((e.amount_usd for e in expenses if e.is_paid), ZERO)
    )
    accrued_unpaid_expenses_usd = quantize_money(accrued_expenses_usd - accrued_paid_expenses_usd)
    accrued_net_usd = quantize_money(billed_usd - accrued_expenses_usd)

    return {
        "filters": {
            "period_key": period_key,
            "from_date": from_date,
            "to_date": to_date,
            "exchange_rate_usd_ves": str(default_rate) if default_rate else None,
        },
        "cash_basis": {
            "income_movements_count": income_count,
            "expense_movements_count": expense_movement_count,
            "income_usd": str(cash_income_usd),
            "income_ves": str(cash_income_ves),
            "income_total_equiv_usd": str(cash_income_equiv_usd),
            "expense_usd": str(cash_expense_usd),
            "expense_ves": str(cash_expense_ves),
            "expense_total_equiv_usd": str(cash_expense_equiv_usd),
            "net_cash_usd": str(net_cash_usd),
            "net_cash_ves": str(net_cash_ves),
            "net_cash_equiv_usd": str(net_cash_equiv_usd),
        },
        "accrual_basis": {
            "billed_notices_usd": str(billed_usd),
            "collected_from_billed_usd": str(billed_collected_usd),
            "outstanding_from_billed_usd": str(billed_outstanding_usd),
            "collection_rate_percent": str(collection_rate_pct),
            "total_expenses_usd": str(accrued_expenses_usd),
            "paid_expenses_usd": str(accrued_paid_expenses_usd),
            "unpaid_expenses_usd": str(accrued_unpaid_expenses_usd),
            "accrued_surplus_usd": str(accrued_net_usd),
        },
    }


def build_expenses_by_category_report(
    expenses: Sequence[ReportExpenseInput],
    period_key: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict[str, Any]:
    """Desglosa gastos por categoría, tipo (Común/Exclusivo) y proveedor."""
    total_usd = quantize_money(sum((e.amount_usd for e in expenses), ZERO))
    common_usd = quantize_money(
        sum((e.amount_usd for e in expenses if e.expense_type == "Común"), ZERO)
    )
    exclusive_usd = quantize_money(
        sum((e.amount_usd for e in expenses if e.expense_type == "Exclusivo"), ZERO)
    )

    cat_map: dict[str, dict[str, Any]] = {}
    sup_map: dict[str, dict[str, Any]] = {}

    for e in expenses:
        cat = (e.category or "Otros").strip() or "Otros"
        entry = cat_map.setdefault(
            cat,
            {
                "category": cat,
                "count": 0,
                "common_usd": ZERO,
                "exclusive_usd": ZERO,
                "total_usd": ZERO,
                "paid_usd": ZERO,
                "unpaid_usd": ZERO,
            },
        )
        amt = quantize_money(e.amount_usd)
        entry["count"] += 1
        entry["total_usd"] = quantize_money(entry["total_usd"] + amt)
        if e.expense_type == "Exclusivo":
            entry["exclusive_usd"] = quantize_money(entry["exclusive_usd"] + amt)
        else:
            entry["common_usd"] = quantize_money(entry["common_usd"] + amt)
        if e.is_paid:
            entry["paid_usd"] = quantize_money(entry["paid_usd"] + amt)
        else:
            entry["unpaid_usd"] = quantize_money(entry["unpaid_usd"] + amt)

        sup = (e.supplier_name or "Sin Proveedor").strip() or "Sin Proveedor"
        s_entry = sup_map.setdefault(sup, {"supplier_name": sup, "count": 0, "total_usd": ZERO})
        s_entry["count"] += 1
        s_entry["total_usd"] = quantize_money(s_entry["total_usd"] + amt)

    categories_out = []
    for row in sorted(cat_map.values(), key=lambda x: (-x["total_usd"], x["category"])):
        pct = quantize_money((row["total_usd"] / total_usd) * Decimal("100")) if total_usd > ZERO else ZERO
        categories_out.append(
            {
                "category": row["category"],
                "count": row["count"],
                "common_usd": str(row["common_usd"]),
                "exclusive_usd": str(row["exclusive_usd"]),
                "total_usd": str(row["total_usd"]),
                "paid_usd": str(row["paid_usd"]),
                "unpaid_usd": str(row["unpaid_usd"]),
                "share_percent": str(pct),
            }
        )

    suppliers_out = [
        {
            "supplier_name": row["supplier_name"],
            "count": row["count"],
            "total_usd": str(row["total_usd"]),
        }
        for row in sorted(sup_map.values(), key=lambda x: (-x["total_usd"], x["supplier_name"]))
    ]

    return {
        "filters": {"period_key": period_key, "from_date": from_date, "to_date": to_date},
        "expense_count": len(expenses),
        "common_total_usd": str(common_usd),
        "exclusive_total_usd": str(exclusive_usd),
        "grand_total_usd": str(total_usd),
        "categories": categories_out,
        "suppliers": suppliers_out,
    }


@dataclass(frozen=True)
class ReportFundInput:
    fund_name: str
    fund_type: str
    status: str
    accounting_balance_usd: Decimal
    available_cash_usd: Decimal
    available_cash_ves: Decimal


@dataclass(frozen=True)
class ReportTreasuryAccountInput:
    account_name: str
    account_type: str
    currency: str
    bank_name: str
    fund: str | None
    current_balance: Decimal
    status: str


def build_funds_reconciliation_report(
    funds: Sequence[ReportFundInput],
    accounts: Sequence[ReportTreasuryAccountInput],
    as_of_date: str,
    exchange_rate_usd_ves: Decimal | str | float | None = None,
) -> dict[str, Any]:
    """Concilia obligación contable vs. efectivo disponible por fondo y cuenta de tesorería."""
    rate = _rate_or_none(exchange_rate_usd_ves)

    total_accounting_usd = ZERO
    total_fund_cash_usd = ZERO
    total_fund_cash_ves = ZERO
    total_fund_cash_equiv_usd = ZERO

    funds_out = []
    for f in funds:
        acc_bal = quantize_money(f.accounting_balance_usd)
        cash_usd = quantize_money(f.available_cash_usd)
        cash_ves = quantize_money(f.available_cash_ves)
        ves_equiv = ves_to_usd(cash_ves, rate) if (rate and cash_ves != ZERO) else ZERO
        cash_equiv = quantize_money(cash_usd + ves_equiv)
        gap = quantize_money(cash_equiv - acc_bal)
        coverage = (
            quantize_money((cash_equiv / acc_bal) * Decimal("100"))
            if acc_bal > ZERO
            else Decimal("100.00")
        )

        total_accounting_usd = quantize_money(total_accounting_usd + acc_bal)
        total_fund_cash_usd = quantize_money(total_fund_cash_usd + cash_usd)
        total_fund_cash_ves = quantize_money(total_fund_cash_ves + cash_ves)
        total_fund_cash_equiv_usd = quantize_money(total_fund_cash_equiv_usd + cash_equiv)

        funds_out.append(
            {
                "fund_name": f.fund_name,
                "fund_type": f.fund_type,
                "status": f.status,
                "accounting_balance_usd": str(acc_bal),
                "available_cash_usd": str(cash_usd),
                "available_cash_ves": str(cash_ves),
                "available_cash_equiv_usd": str(cash_equiv),
                "liquidity_variance_usd": str(gap),
                "coverage_percent": str(coverage),
            }
        )

    total_treasury_usd = ZERO
    total_treasury_ves = ZERO
    total_treasury_equiv_usd = ZERO

    accounts_out = []
    for a in accounts:
        bal = quantize_money(a.current_balance)
        equiv = bal if a.currency == "USD" else (ves_to_usd(bal, rate) if rate else ZERO)
        if a.currency == "USD":
            total_treasury_usd = quantize_money(total_treasury_usd + bal)
        elif a.currency == "VES":
            total_treasury_ves = quantize_money(total_treasury_ves + bal)
        total_treasury_equiv_usd = quantize_money(total_treasury_equiv_usd + equiv)
        accounts_out.append(
            {
                "account_name": a.account_name,
                "account_type": a.account_type,
                "currency": a.currency,
                "bank_name": a.bank_name,
                "fund": a.fund or "",
                "status": a.status,
                "current_balance": str(bal),
                "equiv_usd": str(equiv),
            }
        )

    return {
        "as_of_date": str(as_of_date),
        "exchange_rate_usd_ves": str(rate) if rate else None,
        "summary": {
            "total_funds_accounting_usd": str(total_accounting_usd),
            "total_funds_cash_usd": str(total_fund_cash_usd),
            "total_funds_cash_ves": str(total_fund_cash_ves),
            "total_funds_cash_equiv_usd": str(total_fund_cash_equiv_usd),
            "total_funds_variance_usd": str(quantize_money(total_fund_cash_equiv_usd - total_accounting_usd)),
            "total_treasury_usd": str(total_treasury_usd),
            "total_treasury_ves": str(total_treasury_ves),
            "total_treasury_equiv_usd": str(total_treasury_equiv_usd),
        },
        "funds": funds_out,
        "treasury_accounts": accounts_out,
    }


@dataclass(frozen=True)
class ReportWorkerLiabilityInput:
    worker_code: str
    full_name: str
    position: str
    hire_date: str
    status: str
    base_monthly_usd: Decimal
    accumulated_guarantee_usd: Decimal
    accumulated_interest_usd: Decimal
    accumulated_advances_usd: Decimal
    accumulated_vacation_provision_usd: Decimal
    accumulated_profit_sharing_provision_usd: Decimal
    profit_sharing_days_override: int = 0


def build_labor_liability_report(
    workers: Sequence[ReportWorkerLiabilityInput],
    as_of_date: str,
    payroll_fund_cash_usd: Decimal | str | float = ZERO,
    exchange_rate_usd_ves: Decimal | str | float | None = None,
    params: LotttParams | None = None,
    hide_individual_salaries: bool = False,
) -> dict[str, Any]:
    """Consolida el pasivo laboral LOTTT (con opción de ocultar sueldos individuales para la junta)."""
    rate = _rate_or_none(exchange_rate_usd_ves)
    fund_cash = quantize_money(to_decimal(payroll_fund_cash_usd))

    total_guarantee = ZERO
    total_retroactive = ZERO
    total_applicable = ZERO
    total_interest = ZERO
    total_vacation = ZERO
    total_profit_sharing = ZERO
    total_advances = ZERO
    total_net_liability = ZERO

    rows_out = []
    for w in workers:
        if w.status == "Liquidado":
            continue
        est = calculate_final_settlement(
            hire_date=w.hire_date,
            termination_date=as_of_date,
            base_monthly_usd=w.base_monthly_usd,
            accumulated_guarantee_usd=w.accumulated_guarantee_usd,
            accumulated_interest_usd=w.accumulated_interest_usd,
            accumulated_advances_usd=w.accumulated_advances_usd,
            accumulated_vacation_provision_usd=w.accumulated_vacation_provision_usd,
            accumulated_profit_sharing_provision_usd=w.accumulated_profit_sharing_provision_usd,
            profit_sharing_days_override=w.profit_sharing_days_override,
            available_fund_cash_usd=fund_cash,
            params=params,
        )
        total_guarantee = quantize_money(total_guarantee + est.accumulated_guarantee_usd)
        total_retroactive = quantize_money(total_retroactive + est.retroactive_prestaciones_usd)
        total_applicable = quantize_money(total_applicable + est.applicable_prestaciones_usd)
        total_interest = quantize_money(total_interest + est.accumulated_interest_usd)
        total_vacation = quantize_money(total_vacation + est.fractional_vacation_usd)
        total_profit_sharing = quantize_money(total_profit_sharing + est.fractional_profit_sharing_usd)
        total_advances = quantize_money(total_advances + est.accumulated_advances_usd)
        total_net_liability = quantize_money(total_net_liability + est.net_settlement_usd)

        if not hide_individual_salaries:
            rows_out.append(
                {
                    "worker_code": w.worker_code,
                    "full_name": w.full_name,
                    "position": w.position,
                    "hire_date": w.hire_date,
                    "completed_years": est.completed_years,
                    "retroactive_years": est.retroactive_years,
                    "base_monthly_usd": str(quantize_money(w.base_monthly_usd)),
                    "daily_integral_usd": str(est.daily_integral_usd),
                    "accumulated_guarantee_usd": str(est.accumulated_guarantee_usd),
                    "retroactive_prestaciones_usd": str(est.retroactive_prestaciones_usd),
                    "selected_regime": est.selected_regime,
                    "applicable_prestaciones_usd": str(est.applicable_prestaciones_usd),
                    "accumulated_interest_usd": str(est.accumulated_interest_usd),
                    "vacation_provision_usd": str(est.fractional_vacation_usd),
                    "profit_sharing_provision_usd": str(est.fractional_profit_sharing_usd),
                    "accumulated_advances_usd": str(est.accumulated_advances_usd),
                    "net_liability_usd": str(est.net_settlement_usd),
                    "net_liability_ves": str(usd_to_ves(est.net_settlement_usd, rate)) if rate else None,
                }
            )

    funding_shortfall = quantize_money(max(ZERO, total_net_liability - fund_cash))
    coverage_pct = (
        quantize_money((fund_cash / total_net_liability) * Decimal("100"))
        if total_net_liability > ZERO
        else Decimal("100.00")
    )

    return {
        "as_of_date": str(as_of_date),
        "exchange_rate_usd_ves": str(rate) if rate else None,
        "hide_individual_salaries": bool(hide_individual_salaries),
        "active_workers_count": sum(1 for w in workers if w.status != "Liquidado"),
        "summary": {
            "total_accumulated_guarantee_usd": str(total_guarantee),
            "total_retroactive_prestaciones_usd": str(total_retroactive),
            "total_applicable_prestaciones_usd": str(total_applicable),
            "total_accumulated_interest_usd": str(total_interest),
            "total_vacation_provision_usd": str(total_vacation),
            "total_profit_sharing_provision_usd": str(total_profit_sharing),
            "total_accumulated_advances_usd": str(total_advances),
            "total_net_liability_usd": str(total_net_liability),
            "total_net_liability_ves": str(usd_to_ves(total_net_liability, rate)) if rate else None,
            "payroll_fund_cash_usd": str(fund_cash),
            "funding_shortfall_usd": str(funding_shortfall),
            "coverage_percent": str(coverage_pct),
        },
        "workers": rows_out,
    }


def build_assembly_financial_package(
    condominium_name: str,
    as_of_date: str,
    delinquency: dict[str, Any],
    income_vs_expense: dict[str, Any],
    expenses_by_category: dict[str, Any],
    funds_reconciliation: dict[str, Any],
    labor_liability: dict[str, Any],
    period_key: str | None = None,
) -> dict[str, Any]:
    """Consolida todos los reportes autorizados en el Paquete Financiero para Asamblea."""
    return {
        "condominium_name": condominium_name,
        "period_key": period_key,
        "as_of_date": str(as_of_date),
        "executive_summary": {
            "total_units": delinquency["total_units"],
            "delinquent_units": delinquency["delinquent_units"],
            "accounts_receivable_usd": delinquency["total_outstanding_usd"],
            "accounts_receivable_ves": delinquency.get("total_outstanding_ves"),
            "overdue_receivable_usd": delinquency["total_overdue_usd"],
            "unit_credit_balances_usd": delinquency["total_credit_balance_usd"],
            "cash_income_equiv_usd": income_vs_expense["cash_basis"]["income_total_equiv_usd"],
            "cash_expense_equiv_usd": income_vs_expense["cash_basis"]["expense_total_equiv_usd"],
            "net_cash_flow_equiv_usd": income_vs_expense["cash_basis"]["net_cash_equiv_usd"],
            "total_treasury_equiv_usd": funds_reconciliation["summary"]["total_treasury_equiv_usd"],
            "total_funds_accounting_usd": funds_reconciliation["summary"]["total_funds_accounting_usd"],
            "total_labor_liability_usd": labor_liability["summary"]["total_net_liability_usd"],
            "labor_liability_coverage_percent": labor_liability["summary"]["coverage_percent"],
        },
        "delinquency": delinquency,
        "income_vs_expense": income_vs_expense,
        "expenses_by_category": expenses_by_category,
        "funds_reconciliation": funds_reconciliation,
        "labor_liability": labor_liability,
    }
