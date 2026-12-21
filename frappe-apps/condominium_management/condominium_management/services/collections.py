"""Motor determinista de cobranza, imputación FIFO/manual, estado de cuenta y morosidad (RF-06 / A10)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Sequence

from .money import ZERO, quantize_money, to_decimal, usd_to_ves

VALID_PAYMENT_METHODS = (
    "Pago Móvil",
    "Transferencia",
    "Efectivo",
    "Zelle",
    "Binance",
    "USDT",
    "Saldo a Favor",
)


@dataclass(frozen=True)
class OpenNoticeInput:
    notice_id: str
    period_key: str
    due_date: str
    outstanding_usd: Decimal


@dataclass(frozen=True)
class ManualAllocationInput:
    notice_id: str
    allocated_usd: Decimal


@dataclass(frozen=True)
class AllocationLine:
    notice_id: str
    period_key: str
    allocated_usd: Decimal
    outstanding_before_usd: Decimal
    outstanding_after_usd: Decimal


@dataclass(frozen=True)
class AllocationResult:
    allocations: tuple[AllocationLine, ...]
    allocated_total_usd: Decimal
    excess_credit_usd: Decimal


def allocate_payment_to_notices(
    payment_amount_usd: Decimal | int | float | str,
    open_notices: Sequence[OpenNoticeInput],
    manual_allocations: Sequence[ManualAllocationInput] | None = None,
) -> AllocationResult:
    """Imputa un pago en USD a avisos abiertos (FIFO por defecto o selección manual).

    Todo excedente sobre el monto imputado se retorna como excess_credit_usd (saldo a favor de la unidad).
    """
    payment_amt = quantize_money(to_decimal(payment_amount_usd, "payment_amount_usd"))
    if payment_amt <= 0:
        raise ValueError("El monto del pago en USD debe ser mayor a cero.")

    notice_map: dict[str, OpenNoticeInput] = {}
    for n in open_notices:
        out_amt = quantize_money(n.outstanding_usd)
        if out_amt <= 0:
            continue
        notice_map[n.notice_id] = OpenNoticeInput(
            notice_id=n.notice_id,
            period_key=n.period_key,
            due_date=str(n.due_date or ""),
            outstanding_usd=out_amt,
        )

    lines: list[AllocationLine] = []
    allocated_total = ZERO

    if manual_allocations is not None:
        seen: set[str] = set()
        for req in manual_allocations:
            if req.notice_id in seen:
                raise ValueError(f"Aviso duplicado en imputación manual: {req.notice_id}.")
            seen.add(req.notice_id)
            if req.notice_id not in notice_map:
                raise ValueError(f"El aviso {req.notice_id} no existe o no tiene saldo pendiente.")
            target = notice_map[req.notice_id]
            alloc_amt = quantize_money(to_decimal(req.allocated_usd, f"allocated_usd[{req.notice_id}]"))
            if alloc_amt <= 0:
                raise ValueError(f"El monto imputado al aviso {req.notice_id} debe ser mayor a cero.")
            if alloc_amt > target.outstanding_usd:
                raise ValueError(
                    f"El monto imputado ({alloc_amt} USD) supera el saldo pendiente del aviso "
                    f"{req.notice_id} ({target.outstanding_usd} USD)."
                )
            allocated_total = quantize_money(allocated_total + alloc_amt)
            lines.append(
                AllocationLine(
                    notice_id=target.notice_id,
                    period_key=target.period_key,
                    allocated_usd=alloc_amt,
                    outstanding_before_usd=target.outstanding_usd,
                    outstanding_after_usd=quantize_money(target.outstanding_usd - alloc_amt),
                )
            )
        if allocated_total > payment_amt:
            raise ValueError(
                f"La suma imputada ({allocated_total} USD) supera el monto del pago ({payment_amt} USD)."
            )
    else:
        # FIFO: vencimiento más antiguo primero, luego periodo y código de aviso
        ordered = sorted(
            notice_map.values(),
            key=lambda item: (item.due_date, item.period_key, item.notice_id),
        )
        remaining = payment_amt
        for notice in ordered:
            if remaining <= 0:
                break
            applied = min(remaining, notice.outstanding_usd)
            applied = quantize_money(applied)
            if applied <= 0:
                continue
            remaining = quantize_money(remaining - applied)
            allocated_total = quantize_money(allocated_total + applied)
            lines.append(
                AllocationLine(
                    notice_id=notice.notice_id,
                    period_key=notice.period_key,
                    allocated_usd=applied,
                    outstanding_before_usd=notice.outstanding_usd,
                    outstanding_after_usd=quantize_money(notice.outstanding_usd - applied),
                )
            )

    excess_credit = quantize_money(payment_amt - allocated_total)
    return AllocationResult(
        allocations=tuple(lines),
        allocated_total_usd=allocated_total,
        excess_credit_usd=excess_credit,
    )


@dataclass(frozen=True)
class StatementNoticeInput:
    notice_id: str
    period_key: str
    issue_date: str
    due_date: str
    total_usd: Decimal
    total_ves: Decimal
    outstanding_usd: Decimal
    status: str
    is_opening_balance: bool = False


@dataclass(frozen=True)
class StatementPaymentInput:
    payment_id: str
    payment_date: str
    payment_method: str
    currency: str
    amount_original: Decimal
    amount_usd: Decimal
    allocated_total_usd: Decimal
    excess_credit_usd: Decimal
    reference_number: str = ""


def _aging_bucket(overdue_months: int) -> str:
    if overdue_months <= 0:
        return "Al día"
    if overdue_months == 1:
        return "1 mes"
    if overdue_months == 2:
        return "2 meses"
    return "3+ meses"


def build_unit_statement(
    unit_code: str,
    owner_name: str,
    notices: Sequence[StatementNoticeInput],
    payments: Sequence[StatementPaymentInput],
    credit_balance_usd: Decimal | int | float | str,
    as_of_date: str,
    exchange_rate_usd_ves: Decimal | int | float | str | None = None,
) -> dict:
    """Construye el estado de cuenta auditable y la clasificación de morosidad de una unidad."""
    credit_usd = quantize_money(credit_balance_usd)
    rate: Decimal | None = None
    if exchange_rate_usd_ves is not None and to_decimal(exchange_rate_usd_ves) > 0:
        rate = to_decimal(exchange_rate_usd_ves)

    ledger: list[dict] = []
    open_notices_out: list[dict] = []
    total_outstanding_usd = ZERO
    overdue_usd = ZERO
    current_usd = ZERO
    overdue_count = 0

    for n in notices:
        if n.status == "Anulado":
            continue
        t_usd = quantize_money(n.total_usd)
        out_usd = quantize_money(n.outstanding_usd)
        ledger.append(
            {
                "date": str(n.issue_date),
                "sort_kind": 0,
                "entry_type": "Saldo Inicial" if n.is_opening_balance else "Aviso de Cobro",
                "reference": n.notice_id,
                "period_key": n.period_key,
                "description": (
                    f"Saldo de corte inicial ({n.period_key})"
                    if n.is_opening_balance
                    else f"Aviso de cobro periodo {n.period_key} (vence {n.due_date})"
                ),
                "debit_usd": t_usd,
                "credit_usd": ZERO,
            }
        )
        if out_usd > 0:
            is_overdue = bool(n.due_date and str(n.due_date) < str(as_of_date))
            total_outstanding_usd = quantize_money(total_outstanding_usd + out_usd)
            if is_overdue:
                overdue_usd = quantize_money(overdue_usd + out_usd)
                overdue_count += 1
            else:
                current_usd = quantize_money(current_usd + out_usd)
            open_notices_out.append(
                {
                    "notice_id": n.notice_id,
                    "period_key": n.period_key,
                    "issue_date": str(n.issue_date),
                    "due_date": str(n.due_date),
                    "total_usd": str(t_usd),
                    "outstanding_usd": str(out_usd),
                    "outstanding_ves": str(usd_to_ves(out_usd, rate)) if rate else None,
                    "is_overdue": is_overdue,
                    "status": n.status,
                }
            )

    for p in payments:
        # Los pagos con 'Saldo a Favor' consumen crédito previo (no suman doble dinero recibido)
        if p.payment_method == "Saldo a Favor":
            continue
        amt_usd = quantize_money(p.amount_usd)
        ledger.append(
            {
                "date": str(p.payment_date),
                "sort_kind": 1,
                "entry_type": "Pago",
                "reference": p.payment_id,
                "period_key": "",
                "description": (
                    f"Pago vía {p.payment_method} ({p.currency} {quantize_money(p.amount_original)})"
                    + (f" · Ref: {p.reference_number}" if p.reference_number else "")
                ),
                "debit_usd": ZERO,
                "credit_usd": amt_usd,
            }
        )

    ledger.sort(key=lambda row: (row["date"], row["sort_kind"], row["reference"]))

    running = ZERO
    serialized_ledger: list[dict] = []
    for row in ledger:
        running = quantize_money(running + row["debit_usd"] - row["credit_usd"])
        serialized_ledger.append(
            {
                "date": row["date"],
                "entry_type": row["entry_type"],
                "reference": row["reference"],
                "period_key": row["period_key"],
                "description": row["description"],
                "debit_usd": str(row["debit_usd"]),
                "credit_usd": str(row["credit_usd"]),
                "running_balance_usd": str(running),
            }
        )

    net_balance_usd = quantize_money(total_outstanding_usd - credit_usd)
    return {
        "unit_code": unit_code,
        "owner_name": owner_name,
        "as_of_date": str(as_of_date),
        "exchange_rate_usd_ves": str(rate) if rate else None,
        "outstanding_usd": str(total_outstanding_usd),
        "outstanding_ves": str(usd_to_ves(total_outstanding_usd, rate)) if rate else None,
        "overdue_usd": str(overdue_usd),
        "overdue_ves": str(usd_to_ves(overdue_usd, rate)) if rate else None,
        "current_usd": str(current_usd),
        "credit_balance_usd": str(credit_usd),
        "net_balance_usd": str(net_balance_usd),
        "net_balance_ves": str(usd_to_ves(net_balance_usd, rate)) if rate else None,
        "overdue_months": overdue_count,
        "aging_bucket": _aging_bucket(overdue_count),
        "open_notices": sorted(open_notices_out, key=lambda item: (item["due_date"], item["notice_id"])),
        "ledger": serialized_ledger,
    }


def build_delinquency_summary(statements: Sequence[dict]) -> dict:
    """Consolida morosidad global por tramos de antigüedad y totales USD/VES."""
    buckets: dict[str, dict] = {
        "Al día": {"unit_count": 0, "outstanding_usd": ZERO, "overdue_usd": ZERO},
        "1 mes": {"unit_count": 0, "outstanding_usd": ZERO, "overdue_usd": ZERO},
        "2 meses": {"unit_count": 0, "outstanding_usd": ZERO, "overdue_usd": ZERO},
        "3+ meses": {"unit_count": 0, "outstanding_usd": ZERO, "overdue_usd": ZERO},
    }

    total_outstanding_usd = ZERO
    total_overdue_usd = ZERO
    total_credit_usd = ZERO
    total_outstanding_ves = ZERO
    has_ves = False

    for st in statements:
        b = st["aging_bucket"]
        out_usd = quantize_money(st["outstanding_usd"])
        ov_usd = quantize_money(st["overdue_usd"])
        cr_usd = quantize_money(st["credit_balance_usd"])

        buckets[b]["unit_count"] += 1
        buckets[b]["outstanding_usd"] = quantize_money(buckets[b]["outstanding_usd"] + out_usd)
        buckets[b]["overdue_usd"] = quantize_money(buckets[b]["overdue_usd"] + ov_usd)

        total_outstanding_usd = quantize_money(total_outstanding_usd + out_usd)
        total_overdue_usd = quantize_money(total_overdue_usd + ov_usd)
        total_credit_usd = quantize_money(total_credit_usd + cr_usd)
        if st.get("outstanding_ves") is not None:
            has_ves = True
            total_outstanding_ves = quantize_money(
                total_outstanding_ves + quantize_money(st["outstanding_ves"])
            )

    return {
        "total_units": len(statements),
        "delinquent_units": sum(1 for st in statements if st["overdue_months"] > 0),
        "total_outstanding_usd": str(total_outstanding_usd),
        "total_outstanding_ves": str(total_outstanding_ves) if has_ves else None,
        "total_overdue_usd": str(total_overdue_usd),
        "total_credit_balance_usd": str(total_credit_usd),
        "buckets": {
            label: {
                "unit_count": data["unit_count"],
                "outstanding_usd": str(data["outstanding_usd"]),
                "overdue_usd": str(data["overdue_usd"]),
            }
            for label, data in buckets.items()
        },
        "units": [
            {
                "unit_code": st["unit_code"],
                "owner_name": st["owner_name"],
                "outstanding_usd": st["outstanding_usd"],
                "overdue_usd": st["overdue_usd"],
                "credit_balance_usd": st["credit_balance_usd"],
                "overdue_months": st["overdue_months"],
                "aging_bucket": st["aging_bucket"],
            }
            for st in statements
        ],
    }
