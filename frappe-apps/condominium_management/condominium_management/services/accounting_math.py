"""Motor matemático contable puro (sin dependencia de Frappe) para partida doble USD + multi-moneda VES.

Convenciones:
- Moneda funcional de la compañía: USD.
- Tasa BCV en ÁvilaSuite: VES por 1 USD (ej. 940.7704).
- Tasa `exchange_rate` en ERPNext `Journal Entry Account` (cuenta VES -> compañía USD):
  USD por 1 VES = 1 / tasa_BCV (precisión 9 decimales).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Iterable, Sequence

from condominium_management.services.money import (
    ZERO,
    quantize_money,
    to_decimal,
    ves_to_usd,
)

ERPNEXT_RATE_QUANT = Decimal("0.000000001")  # 9 decimales para 1 / tasa_VES_por_USD

EXPENSE_CATEGORY_ACCOUNT_MAP: dict[str, str] = {
    "mantenimiento": "5.1.01",
    "reparación": "5.1.01",
    "reparacion": "5.1.01",
    "ascensor": "5.1.01",
    "ascensores": "5.1.01",
    "limpieza": "5.1.01",
    "jardinería": "5.1.01",
    "jardineria": "5.1.01",
    "servicios": "5.1.02",
    "servicios públicos": "5.1.02",
    "servicios publicos": "5.1.02",
    "electricidad": "5.1.02",
    "agua": "5.1.02",
    "gas": "5.1.02",
    "internet": "5.1.02",
    "aseo": "5.1.02",
    "nómina": "5.1.03",
    "nomina": "5.1.03",
    "personal": "5.1.03",
    "vigilancia": "5.1.03",
    "prestaciones": "5.1.04",
    "honorarios": "5.1.05",
    "administración": "5.1.05",
    "administracion": "5.1.05",
    "seguros": "5.1.05",
    "contabilidad": "5.1.05",
    "legal": "5.1.05",
}


@dataclass(frozen=True)
class ConversionFxResult:
    source_usd: Decimal
    destination_usd: Decimal
    gain_usd: Decimal
    loss_usd: Decimal


@dataclass(frozen=True)
class VesRevaluationLine:
    account: str
    account_name: str
    balance_ves: Decimal
    book_balance_usd: Decimal
    fair_balance_usd: Decimal
    diff_usd: Decimal  # > 0 ganancia cambiaria, < 0 pérdida cambiaria


def ves_to_erpnext_exchange_rate(ves_per_usd: Decimal | int | float | str) -> Decimal:
    """Convierte tasa BCV (VES por 1 USD) a factor ERPNext (USD por 1 VES = 1 / tasa)."""
    rate = to_decimal(ves_per_usd, "ves_per_usd")
    if rate <= ZERO:
        raise ValueError("La tasa USD/VES debe ser mayor a cero.")
    return (Decimal("1") / rate).quantize(ERPNEXT_RATE_QUANT, rounding=ROUND_HALF_UP)


def map_expense_category_to_account_code(category: str | None) -> str:
    """Mapea la categoría operativa del gasto al código contable 5.1.xx del Plan de Cuentas VE."""
    cleaned = (category or "").strip().lower()
    if cleaned in EXPENSE_CATEGORY_ACCOUNT_MAP:
        return EXPENSE_CATEGORY_ACCOUNT_MAP[cleaned]
    for keyword, code in EXPENSE_CATEGORY_ACCOUNT_MAP.items():
        if keyword in cleaned:
            return code
    return "5.1.06"


def compute_conversion_fx_diff(
    *,
    source_currency: str,
    source_amount: Decimal | int | float | str,
    dest_currency: str,
    dest_amount: Decimal | int | float | str,
    bcv_rate_ves_per_usd: Decimal | int | float | str,
) -> ConversionFxResult:
    """Calcula ganancia o pérdida por diferencial cambiario realizado en conversiones USD <-> VES."""
    src_cur = (source_currency or "").strip().upper()
    dst_cur = (dest_currency or "").strip().upper()
    if {src_cur, dst_cur} != {"USD", "VES"}:
        raise ValueError("La conversión cambiaria requiere una cuenta en USD y otra en VES.")

    bcv = to_decimal(bcv_rate_ves_per_usd, "bcv_rate_ves_per_usd")
    if bcv <= ZERO:
        raise ValueError("La tasa BCV de referencia debe ser mayor a cero.")

    src_amt = quantize_money(to_decimal(source_amount, "source_amount"))
    dst_amt = quantize_money(to_decimal(dest_amount, "dest_amount"))
    if src_amt <= ZERO or dst_amt <= ZERO:
        raise ValueError("Los montos de origen y destino deben ser mayores a cero.")

    source_usd = src_amt if src_cur == "USD" else ves_to_usd(src_amt, bcv)
    destination_usd = dst_amt if dst_cur == "USD" else ves_to_usd(dst_amt, bcv)

    diff = quantize_money(destination_usd - source_usd)
    gain = diff if diff > ZERO else ZERO
    loss = abs(diff) if diff < ZERO else ZERO
    return ConversionFxResult(
        source_usd=source_usd,
        destination_usd=destination_usd,
        gain_usd=gain,
        loss_usd=loss,
    )


def compute_ves_revaluation_delta(
    *,
    account: str,
    account_name: str,
    balance_ves: Decimal | int | float | str,
    book_balance_usd: Decimal | int | float | str,
    closing_rate_ves_per_usd: Decimal | int | float | str,
) -> VesRevaluationLine:
    """Calcula el ajuste NIC 21 (USD) de una cuenta en VES frente a la tasa BCV de cierre."""
    rate = to_decimal(closing_rate_ves_per_usd, "closing_rate_ves_per_usd")
    if rate <= ZERO:
        raise ValueError("La tasa BCV de cierre debe ser mayor a cero.")

    ves_bal = quantize_money(to_decimal(balance_ves, "balance_ves"))
    book_usd = quantize_money(to_decimal(book_balance_usd, "book_balance_usd"))
    fair_usd = ves_to_usd(ves_bal, rate) if ves_bal != ZERO else ZERO
    diff_usd = quantize_money(fair_usd - book_usd)
    return VesRevaluationLine(
        account=account,
        account_name=account_name,
        balance_ves=ves_bal,
        book_balance_usd=book_usd,
        fair_balance_usd=fair_usd,
        diff_usd=diff_usd,
    )


def validate_balanced_journal_lines(
    lines: Iterable[dict[str, Any]],
) -> tuple[Decimal, Decimal]:
    """Valida que un asiento manual tenga >= 2 líneas válidas y cuadre exactamente Debe == Haber."""
    rows = list(lines)
    if len(rows) < 2:
        raise ValueError("Un asiento contable debe tener al menos 2 líneas (Debe y Haber).")

    total_debit = ZERO
    total_credit = ZERO
    for idx, row in enumerate(rows, start=1):
        account = str(row.get("account") or "").strip()
        if not account:
            raise ValueError(f"La línea #{idx} debe especificar una cuenta contable.")
        debit = quantize_money(to_decimal(row.get("debit") or 0, f"line[{idx}].debit"))
        credit = quantize_money(to_decimal(row.get("credit") or 0, f"line[{idx}].credit"))
        if debit < ZERO or credit < ZERO:
            raise ValueError(f"La línea #{idx} no puede tener montos negativos.")
        if debit > ZERO and credit > ZERO:
            raise ValueError(f"La línea #{idx} no puede tener Debe y Haber simultáneamente.")
        if debit == ZERO and credit == ZERO:
            raise ValueError(f"La línea #{idx} debe tener un monto mayor a cero en Debe o Haber.")
        total_debit = quantize_money(total_debit + debit)
        total_credit = quantize_money(total_credit + credit)

    if total_debit <= ZERO:
        raise ValueError("El total del asiento debe ser mayor a cero.")
    if total_debit != total_credit:
        raise ValueError(
            f"El asiento está descuadrado: Total Debe ({total_debit} USD) ≠ Total Haber ({total_credit} USD)."
        )
    return total_debit, total_credit


def build_financial_statements_from_gl(
    accounts: list[dict[str, Any]],
    gl_rows: list[dict[str, Any]],
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict[str, Any]:
    """Construye Balance de Comprobación, Estado de Resultados y Balance General desde GL Entries.

    Cada `account` incluye: `name`, `account_number`, `account_name`, `root_type`, `account_currency`, `is_group`.
    Cada `gl_row` incluye: `account`, `posting_date`, `debit`, `credit`, `debit_in_account_currency`, `credit_in_account_currency`.
    """
    acc_meta = {a["name"]: a for a in accounts if not int(a.get("is_group") or 0)}

    opening_dr: dict[str, Decimal] = {}
    opening_cr: dict[str, Decimal] = {}
    period_dr: dict[str, Decimal] = {}
    period_cr: dict[str, Decimal] = {}
    period_dr_excl_closing: dict[str, Decimal] = {}
    period_cr_excl_closing: dict[str, Decimal] = {}
    closing_acc_cur: dict[str, Decimal] = {}

    for row in gl_rows:
        acc = row.get("account")
        if acc not in acc_meta:
            continue
        pdate = str(row.get("posting_date") or "")
        if to_date and pdate > to_date:
            continue

        dr = quantize_money(to_decimal(row.get("debit") or 0))
        cr = quantize_money(to_decimal(row.get("credit") or 0))
        dr_cur = quantize_money(to_decimal(row.get("debit_in_account_currency") or 0))
        cr_cur = quantize_money(to_decimal(row.get("credit_in_account_currency") or 0))
        is_closing_entry = str(row.get("voucher_type") or "") == "Closing Entry"

        closing_acc_cur[acc] = quantize_money(closing_acc_cur.get(acc, ZERO) + dr_cur - cr_cur)

        if from_date and pdate < from_date:
            opening_dr[acc] = quantize_money(opening_dr.get(acc, ZERO) + dr)
            opening_cr[acc] = quantize_money(opening_cr.get(acc, ZERO) + cr)
        else:
            period_dr[acc] = quantize_money(period_dr.get(acc, ZERO) + dr)
            period_cr[acc] = quantize_money(period_cr.get(acc, ZERO) + cr)
            if not is_closing_entry:
                period_dr_excl_closing[acc] = quantize_money(period_dr_excl_closing.get(acc, ZERO) + dr)
                period_cr_excl_closing[acc] = quantize_money(period_cr_excl_closing.get(acc, ZERO) + cr)

    trial_rows: list[dict[str, Any]] = []
    tot_open_dr = ZERO
    tot_open_cr = ZERO
    tot_per_dr = ZERO
    tot_per_cr = ZERO
    tot_close_dr = ZERO
    tot_close_cr = ZERO

    assets: list[dict[str, Any]] = []
    liabilities: list[dict[str, Any]] = []
    equity: list[dict[str, Any]] = []
    income: list[dict[str, Any]] = []
    expenses: list[dict[str, Any]] = []

    sorted_accounts = sorted(
        acc_meta.values(),
        key=lambda a: (str(a.get("account_number") or "9.9.99"), str(a.get("account_name") or "")),
    )

    for a in sorted_accounts:
        name = a["name"]
        o_dr = opening_dr.get(name, ZERO)
        o_cr = opening_cr.get(name, ZERO)
        p_dr = period_dr.get(name, ZERO)
        p_cr = period_cr.get(name, ZERO)

        net_open = quantize_money(o_dr - o_cr)
        open_dr_col = net_open if net_open > ZERO else ZERO
        open_cr_col = abs(net_open) if net_open < ZERO else ZERO

        net_close = quantize_money((o_dr + p_dr) - (o_cr + p_cr))
        close_dr_col = net_close if net_close > ZERO else ZERO
        close_cr_col = abs(net_close) if net_close < ZERO else ZERO

        cur_bal = closing_acc_cur.get(name, ZERO)
        has_activity = any(x != ZERO for x in (net_open, p_dr, p_cr, net_close))

        if has_activity:
            tot_open_dr = quantize_money(tot_open_dr + open_dr_col)
            tot_open_cr = quantize_money(tot_open_cr + open_cr_col)
            tot_per_dr = quantize_money(tot_per_dr + p_dr)
            tot_per_cr = quantize_money(tot_per_cr + p_cr)
            tot_close_dr = quantize_money(tot_close_dr + close_dr_col)
            tot_close_cr = quantize_money(tot_close_cr + close_cr_col)

            trial_rows.append(
                {
                    "account": name,
                    "account_number": a.get("account_number") or "",
                    "account_name": a.get("account_name") or name,
                    "root_type": a.get("root_type") or "",
                    "account_currency": a.get("account_currency") or "USD",
                    "opening_debit_usd": float(open_dr_col),
                    "opening_credit_usd": float(open_cr_col),
                    "period_debit_usd": float(p_dr),
                    "period_credit_usd": float(p_cr),
                    "closing_debit_usd": float(close_dr_col),
                    "closing_credit_usd": float(close_cr_col),
                    "balance_account_currency": float(cur_bal),
                }
            )

        rt = a.get("root_type")
        if rt == "Asset" and net_close != ZERO:
            assets.append(
                {
                    "account": name,
                    "account_number": a.get("account_number") or "",
                    "account_name": a.get("account_name") or name,
                    "account_currency": a.get("account_currency") or "USD",
                    "balance_usd": float(net_close),
                    "balance_account_currency": float(cur_bal),
                }
            )
        elif rt == "Liability" and net_close != ZERO:
            liabilities.append(
                {
                    "account": name,
                    "account_number": a.get("account_number") or "",
                    "account_name": a.get("account_name") or name,
                    "account_currency": a.get("account_currency") or "USD",
                    "balance_usd": float(quantize_money(-net_close)),
                    "balance_account_currency": float(quantize_money(-cur_bal)),
                }
            )
        elif rt == "Equity" and net_close != ZERO:
            equity.append(
                {
                    "account": name,
                    "account_number": a.get("account_number") or "",
                    "account_name": a.get("account_name") or name,
                    "account_currency": a.get("account_currency") or "USD",
                    "balance_usd": float(quantize_money(-net_close)),
                    "balance_account_currency": float(quantize_money(-cur_bal)),
                }
            )
        elif rt == "Income":
            op_dr = period_dr_excl_closing.get(name, ZERO)
            op_cr = period_cr_excl_closing.get(name, ZERO)
            period_net_inc = quantize_money(op_cr - op_dr)
            if period_net_inc != ZERO:
                income.append(
                    {
                        "account": name,
                        "account_number": a.get("account_number") or "",
                        "account_name": a.get("account_name") or name,
                        "amount_usd": float(period_net_inc),
                    }
                )
        elif rt == "Expense":
            op_dr = period_dr_excl_closing.get(name, ZERO)
            op_cr = period_cr_excl_closing.get(name, ZERO)
            period_net_exp = quantize_money(op_dr - op_cr)
            if period_net_exp != ZERO:
                expenses.append(
                    {
                        "account": name,
                        "account_number": a.get("account_number") or "",
                        "account_name": a.get("account_name") or name,
                        "amount_usd": float(period_net_exp),
                    }
                )

    # Resultado acumulado hasta to_date para que el Balance General siempre cuadre Activo == Pasivo + Patrimonio
    cum_income = ZERO
    cum_expense = ZERO
    for a in sorted_accounts:
        name = a["name"]
        net_close = quantize_money(
            (opening_dr.get(name, ZERO) + period_dr.get(name, ZERO))
            - (opening_cr.get(name, ZERO) + period_cr.get(name, ZERO))
        )
        if a.get("root_type") == "Income":
            cum_income = quantize_money(cum_income - net_close)
        elif a.get("root_type") == "Expense":
            cum_expense = quantize_money(cum_expense + net_close)
    retained_net_result = quantize_money(cum_income - cum_expense)

    total_assets = sum((quantize_money(r["balance_usd"]) for r in assets), ZERO)
    total_liabilities = sum((quantize_money(r["balance_usd"]) for r in liabilities), ZERO)
    total_equity_accounts = sum((quantize_money(r["balance_usd"]) for r in equity), ZERO)
    total_equity = quantize_money(total_equity_accounts + retained_net_result)
    total_liab_plus_eq = quantize_money(total_liabilities + total_equity)

    total_period_income = sum((quantize_money(r["amount_usd"]) for r in income), ZERO)
    total_period_expenses = sum((quantize_money(r["amount_usd"]) for r in expenses), ZERO)
    net_period_result = quantize_money(total_period_income - total_period_expenses)

    return {
        "trial_balance": {
            "from_date": from_date,
            "to_date": to_date,
            "rows": trial_rows,
            "totals": {
                "opening_debit_usd": float(tot_open_dr),
                "opening_credit_usd": float(tot_open_cr),
                "period_debit_usd": float(tot_per_dr),
                "period_credit_usd": float(tot_per_cr),
                "closing_debit_usd": float(tot_close_dr),
                "closing_credit_usd": float(tot_close_cr),
                "is_balanced": tot_close_dr == tot_close_cr and tot_per_dr == tot_per_cr,
            },
        },
        "balance_sheet": {
            "as_of_date": to_date,
            "assets": assets,
            "liabilities": liabilities,
            "equity": equity,
            "current_result_usd": float(retained_net_result),
            "totals": {
                "assets_usd": float(total_assets),
                "liabilities_usd": float(total_liabilities),
                "equity_usd": float(total_equity),
                "liabilities_and_equity_usd": float(total_liab_plus_eq),
                "difference_usd": float(quantize_money(total_assets - total_liab_plus_eq)),
                "is_balanced": total_assets == total_liab_plus_eq,
            },
        },
        "income_statement": {
            "from_date": from_date,
            "to_date": to_date,
            "income": income,
            "expenses": expenses,
            "totals": {
                "income_usd": float(total_period_income),
                "expenses_usd": float(total_period_expenses),
                "net_result_usd": float(net_period_result),
            },
        },
    }


def compute_fiscal_year_closing_lines(
    accounts: list[dict[str, Any]],
    gl_rows: list[dict[str, Any]],
    fiscal_year: int,
) -> dict[str, Any]:
    """Calcula las líneas para cerrar cuentas nominales (4.x Ingresos y 5.x Gastos) hasta YYYY-12-31.

    Devuelve los saldos acumulados abiertos en cuentas Income/Expense al 31/12/{fiscal_year}
    y el resultado neto a trasladar a Resultados Acumulados (3.2.01).
    """
    year_int = int(fiscal_year)
    if year_int < 2000 or year_int > 2100:
        raise ValueError("Año fiscal inválido.")
    closing_date = f"{year_int:04d}-12-31"

    nominal_meta = {
        a["name"]: a
        for a in accounts
        if not int(a.get("is_group") or 0) and a.get("root_type") in ("Income", "Expense")
    }
    net_by_acc: dict[str, Decimal] = {}
    for row in gl_rows:
        acc = row.get("account")
        if acc not in nominal_meta:
            continue
        pdate = str(row.get("posting_date") or "")
        if pdate > closing_date:
            continue
        dr = quantize_money(to_decimal(row.get("debit") or 0))
        cr = quantize_money(to_decimal(row.get("credit") or 0))
        net_by_acc[acc] = quantize_money(net_by_acc.get(acc, ZERO) + dr - cr)

    closing_lines: list[dict[str, Any]] = []
    total_income_closed = ZERO
    total_expense_closed = ZERO

    sorted_nominal = sorted(
        nominal_meta.values(),
        key=lambda a: (str(a.get("account_number") or "9.9.99"), str(a.get("account_name") or "")),
    )
    for a in sorted_nominal:
        name = a["name"]
        net_dr_minus_cr = net_by_acc.get(name, ZERO)
        if net_dr_minus_cr == ZERO:
            continue
        # Para dejar la cuenta en 0: si tiene saldo acreedor (net < 0) debitamos abs(net); si deudor (net > 0) acreditamos net.
        debit_to_close = abs(net_dr_minus_cr) if net_dr_minus_cr < ZERO else ZERO
        credit_to_close = net_dr_minus_cr if net_dr_minus_cr > ZERO else ZERO
        if a.get("root_type") == "Income":
            total_income_closed = quantize_money(total_income_closed + (debit_to_close - credit_to_close))
        else:
            total_expense_closed = quantize_money(total_expense_closed + (credit_to_close - debit_to_close))
        closing_lines.append(
            {
                "account": name,
                "account_number": a.get("account_number") or "",
                "account_name": a.get("account_name") or name,
                "root_type": a.get("root_type") or "",
                "debit_usd": float(debit_to_close),
                "credit_usd": float(credit_to_close),
            }
        )

    net_result = quantize_money(total_income_closed - total_expense_closed)
    return {
        "fiscal_year": year_int,
        "closing_date": closing_date,
        "lines": closing_lines,
        "total_income_usd": float(total_income_closed),
        "total_expense_usd": float(total_expense_closed),
        "net_result_usd": float(net_result),
        "has_entries": len(closing_lines) > 0,
    }


def build_account_ledger_rows(
    *,
    opening_raw_usd: Decimal | int | float | str,
    opening_raw_cur: Decimal | int | float | str,
    entries: Sequence[dict[str, Any]],
    root_type: str,
) -> dict[str, Any]:
    """Construye el Mayor Analítico con saldo corrido respetando la naturaleza de la cuenta.

    Para Liability / Equity / Income invierte el signo (Haber - Debe) para lectura natural positiva.
    """
    credit_normal = root_type in ("Liability", "Equity", "Income")
    sign = Decimal("-1") if credit_normal else Decimal("1")

    run_raw_usd = quantize_money(to_decimal(opening_raw_usd or 0))
    run_raw_cur = quantize_money(to_decimal(opening_raw_cur or 0))
    opening_display_usd = quantize_money(run_raw_usd * sign)
    opening_display_cur = quantize_money(run_raw_cur * sign)

    total_dr_usd = ZERO
    total_cr_usd = ZERO
    total_dr_cur = ZERO
    total_cr_cur = ZERO
    rows: list[dict[str, Any]] = []

    for e in entries:
        dr_usd = quantize_money(to_decimal(e.get("debit") or 0))
        cr_usd = quantize_money(to_decimal(e.get("credit") or 0))
        dr_cur = quantize_money(to_decimal(e.get("debit_in_account_currency") or 0))
        cr_cur = quantize_money(to_decimal(e.get("credit_in_account_currency") or 0))

        total_dr_usd = quantize_money(total_dr_usd + dr_usd)
        total_cr_usd = quantize_money(total_cr_usd + cr_usd)
        total_dr_cur = quantize_money(total_dr_cur + dr_cur)
        total_cr_cur = quantize_money(total_cr_cur + cr_cur)

        run_raw_usd = quantize_money(run_raw_usd + dr_usd - cr_usd)
        run_raw_cur = quantize_money(run_raw_cur + dr_cur - cr_cur)

        rows.append(
            {
                "name": e.get("name") or "",
                "posting_date": str(e.get("posting_date") or ""),
                "voucher_type": e.get("voucher_type") or "",
                "voucher_no": e.get("voucher_no") or "",
                "against": e.get("against") or "",
                "remarks": e.get("remarks") or "",
                "debit_usd": float(dr_usd),
                "credit_usd": float(cr_usd),
                "debit_account_currency": float(dr_cur),
                "credit_account_currency": float(cr_cur),
                "running_balance_usd": float(quantize_money(run_raw_usd * sign)),
                "running_balance_account_currency": float(quantize_money(run_raw_cur * sign)),
            }
        )

    return {
        "opening_balance_usd": float(opening_display_usd),
        "opening_balance_account_currency": float(opening_display_cur),
        "total_debit_usd": float(total_dr_usd),
        "total_credit_usd": float(total_cr_usd),
        "total_debit_account_currency": float(total_dr_cur),
        "total_credit_account_currency": float(total_cr_cur),
        "closing_balance_usd": float(quantize_money(run_raw_usd * sign)),
        "closing_balance_account_currency": float(quantize_money(run_raw_cur * sign)),
        "rows": rows,
    }
