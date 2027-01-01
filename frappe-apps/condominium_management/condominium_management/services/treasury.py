"""Lógica determinista de movimientos de tesorería, comisiones/IGTF, conversiones USD<->VES y extractos."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from .money import ZERO, quantize_money, quantize_rate, to_decimal, usd_to_ves, ves_to_usd

VALID_MOVEMENT_TYPES = frozenset({"Ingreso", "Egreso", "Transferencia", "Conversión", "Saldo Inicial"})
VALID_CURRENCIES = frozenset({"USD", "VES"})

INCOME_MOVEMENT_CATEGORIES = frozenset(
    {
        "Otros Ingresos",
        "Alquiler Áreas Comunes",
        "Intereses Bancarios",
        "Aporte Directo a Fondo",
        "Ajuste / Sobrante de Arqueo",
    }
)
EXPENSE_MOVEMENT_CATEGORIES = frozenset(
    {
        "Comisión Bancaria / IGTF",
        "Otros Gastos Operativos",
        "Ajuste / Faltante de Arqueo",
    }
)
ALL_MOVEMENT_CATEGORIES = INCOME_MOVEMENT_CATEGORIES | EXPENSE_MOVEMENT_CATEGORIES


@dataclass(frozen=True)
class TreasuryMovementInput:
    movement_type: str
    source_account: str | None = None
    source_currency: str | None = None
    source_amount: Decimal | int | float | str | None = None
    destination_account: str | None = None
    destination_currency: str | None = None
    destination_amount: Decimal | int | float | str | None = None
    exchange_rate: Decimal | int | float | str | None = None
    bank_fee_amount: Decimal | int | float | str | None = None


@dataclass(frozen=True)
class TreasuryMovementResult:
    movement_type: str
    source_account: str | None
    source_currency: str | None
    source_amount: Decimal
    destination_account: str | None
    destination_currency: str | None
    destination_amount: Decimal
    exchange_rate: Decimal | None
    bank_fee_amount: Decimal = ZERO
    total_source_debit: Decimal = ZERO


def validate_and_compute_movement(data: TreasuryMovementInput) -> TreasuryMovementResult:
    """Valida reglas de consistencia y calcula montos exactos con Decimal sin duplicación."""
    mtype = (data.movement_type or "").strip()
    if mtype not in VALID_MOVEMENT_TYPES:
        raise ValueError(f"Tipo de movimiento de tesorería inválido: {mtype!r}.")

    src_acc = (data.source_account or "").strip() or None
    dst_acc = (data.destination_account or "").strip() or None
    src_cur = (data.source_currency or "").strip().upper() or None
    dst_cur = (data.destination_currency or "").strip().upper() or None

    raw_rate = data.exchange_rate
    rate: Decimal | None = None
    if raw_rate is not None and raw_rate != "" and to_decimal(raw_rate, "exchange_rate") != 0:
        rate = quantize_rate(raw_rate)
        if rate <= 0:
            raise ValueError("La tasa de cambio USD/VES debe ser mayor a cero.")

    raw_fee = data.bank_fee_amount
    fee = ZERO
    if raw_fee is not None and raw_fee != "":
        fee = quantize_money(to_decimal(raw_fee, "bank_fee_amount"))
        if fee < ZERO:
            raise ValueError("La comisión bancaria / IGTF no puede ser negativa.")

    if mtype in ("Ingreso", "Saldo Inicial"):
        if src_acc:
            raise ValueError(f"Un movimiento de tipo '{mtype}' no debe tener cuenta origen.")
        if not dst_acc:
            raise ValueError(f"Un movimiento de tipo '{mtype}' requiere una cuenta destino.")
        if dst_cur not in VALID_CURRENCIES:
            raise ValueError(f"Moneda destino no soportada: {dst_cur!r}.")
        if fee > ZERO:
            raise ValueError(f"Un movimiento de tipo '{mtype}' no admite comisión bancaria en cuenta origen.")
        dst_amt = quantize_money(to_decimal(data.destination_amount, "destination_amount"))
        if dst_amt <= 0:
            raise ValueError("El monto destino debe ser mayor a cero.")
        return TreasuryMovementResult(
            movement_type=mtype,
            source_account=None,
            source_currency=None,
            source_amount=ZERO,
            destination_account=dst_acc,
            destination_currency=dst_cur,
            destination_amount=dst_amt,
            exchange_rate=rate,
            bank_fee_amount=ZERO,
            total_source_debit=ZERO,
        )

    if mtype == "Egreso":
        if dst_acc:
            raise ValueError("Un movimiento de tipo 'Egreso' no debe tener cuenta destino.")
        if not src_acc:
            raise ValueError("Un movimiento de tipo 'Egreso' requiere una cuenta origen.")
        if src_cur not in VALID_CURRENCIES:
            raise ValueError(f"Moneda origen no soportada: {src_cur!r}.")
        if fee > ZERO:
            raise ValueError("Para egresos por comisión bancaria usa el tipo 'Egreso' con categoría 'Comisión Bancaria / IGTF'.")
        src_amt = quantize_money(to_decimal(data.source_amount, "source_amount"))
        if src_amt <= 0:
            raise ValueError("El monto origen debe ser mayor a cero.")
        return TreasuryMovementResult(
            movement_type=mtype,
            source_account=src_acc,
            source_currency=src_cur,
            source_amount=src_amt,
            destination_account=None,
            destination_currency=None,
            destination_amount=ZERO,
            exchange_rate=rate,
            bank_fee_amount=ZERO,
            total_source_debit=src_amt,
        )

    # Transferencia o Conversión: requieren ambas cuentas y deben ser distintas
    if not src_acc or not dst_acc:
        raise ValueError(f"Un movimiento de tipo '{mtype}' requiere cuenta origen y cuenta destino.")
    if src_acc == dst_acc:
        raise ValueError("La cuenta origen y la cuenta destino no pueden ser la misma.")
    if src_cur not in VALID_CURRENCIES or dst_cur not in VALID_CURRENCIES:
        raise ValueError("Las monedas de cuenta origen y destino deben ser USD o VES.")

    src_amt = quantize_money(to_decimal(data.source_amount, "source_amount"))
    if src_amt <= 0:
        raise ValueError("El monto origen debe ser mayor a cero.")
    total_debit = quantize_money(src_amt + fee)

    if mtype == "Transferencia":
        if src_cur != dst_cur:
            raise ValueError(
                "Una 'Transferencia' requiere cuentas en la misma moneda; usa 'Conversión' para USD↔VES."
            )
        if data.destination_amount is not None and data.destination_amount != "":
            dst_amt_check = quantize_money(to_decimal(data.destination_amount, "destination_amount"))
            if dst_amt_check != ZERO and dst_amt_check != src_amt:
                raise ValueError(
                    f"En una Transferencia el monto destino ({dst_amt_check}) debe coincidir con el monto neto transferido ({src_amt}). "
                    "Si existe comisión bancaria o IGTF, ingrésala en el campo Comisión / IGTF."
                )
        return TreasuryMovementResult(
            movement_type=mtype,
            source_account=src_acc,
            source_currency=src_cur,
            source_amount=src_amt,
            destination_account=dst_acc,
            destination_currency=dst_cur,
            destination_amount=src_amt,
            exchange_rate=rate,
            bank_fee_amount=fee,
            total_source_debit=total_debit,
        )

    # Conversión USD <-> VES
    if src_cur == dst_cur:
        raise ValueError(
            "Una 'Conversión' requiere monedas distintas (USD→VES o VES→USD); usa 'Transferencia' para la misma moneda."
        )

    provided_dst: Decimal | None = None
    if data.destination_amount is not None and data.destination_amount != "":
        candidate = quantize_money(to_decimal(data.destination_amount, "destination_amount"))
        if candidate > ZERO:
            provided_dst = candidate

    if (rate is None or rate <= ZERO) and provided_dst is not None:
        # Deriva la tasa efectiva real (VES por USD) desde el monto neto recibido
        raw_derived = (provided_dst / src_amt) if src_cur == "USD" else (src_amt / provided_dst)
        rate = quantize_rate(raw_derived)

    if rate is None or rate <= ZERO:
        raise ValueError("Una 'Conversión' requiere una tasa USD/VES mayor a cero o indicar el monto destino recibido.")

    expected_dst = usd_to_ves(src_amt, rate) if src_cur == "USD" else ves_to_usd(src_amt, rate)
    if provided_dst is not None:
        if abs(provided_dst - expected_dst) > Decimal("0.01"):
            raise ValueError(
                f"El monto convertido ({provided_dst} {dst_cur}) no coincide con el cálculo a tasa {rate} ({expected_dst} {dst_cur})."
            )
        dst_amt = provided_dst
    else:
        dst_amt = expected_dst

    return TreasuryMovementResult(
        movement_type=mtype,
        source_account=src_acc,
        source_currency=src_cur,
        source_amount=src_amt,
        destination_account=dst_acc,
        destination_currency=dst_cur,
        destination_amount=dst_amt,
        exchange_rate=rate,
        bank_fee_amount=fee,
        total_source_debit=total_debit,
    )


def build_account_statement_ledger(
    *,
    account_id: str,
    currency: str,
    movements: list[dict[str, Any]],
    account_name_map: dict[str, str] | None = None,
    movement_type_filter: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    reconciled_filter: str | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    """Calcula el extracto completo con saldo corrido y métricas de conciliación para una cuenta."""
    acc_names = account_name_map or {}
    cur = (currency or "USD").upper()
    mtype_f = (movement_type_filter or "").strip()
    from_f = (from_date or "").strip()
    to_f = (to_date or "").strip()
    rec_f = (reconciled_filter or "").strip().lower()

    ordered = sorted(
        movements,
        key=lambda m: (
            str(m.get("movement_date") or ""),
            str(m.get("creation") or ""),
            str(m.get("name") or ""),
        ),
    )

    running = ZERO
    reconciled_balance = ZERO
    total_inflows = ZERO
    total_outflows = ZERO
    unreconciled_count = 0
    entries_asc: list[dict[str, Any]] = []

    for m in ordered:
        src_acc = str(m.get("source_account") or "")
        dst_acc = str(m.get("destination_account") or "")
        fee = quantize_money(to_decimal(m.get("bank_fee_amount") or 0))
        is_rec = bool(int(m.get("is_reconciled") or 0))

        if dst_acc == account_id and src_acc != account_id:
            direction = "in"
            amount = quantize_money(to_decimal(m.get("destination_amount") or 0))
            fee_applied = ZERO
            delta = amount
            counterparty_id = src_acc
            total_inflows = quantize_money(total_inflows + amount)
        elif src_acc == account_id and dst_acc != account_id:
            direction = "out"
            net_out = quantize_money(to_decimal(m.get("source_amount") or 0))
            fee_applied = fee
            amount = quantize_money(net_out + fee)
            delta = -amount
            counterparty_id = dst_acc
            total_outflows = quantize_money(total_outflows + amount)
        else:
            continue

        running = quantize_money(running + delta)
        if is_rec:
            reconciled_balance = quantize_money(reconciled_balance + delta)
        else:
            unreconciled_count += 1

        ref_doctype = str(m.get("reference_doctype") or "")
        can_cancel = not is_rec and ref_doctype not in (
            "Condominium Payment",
            "Condominium Payroll Slip",
            "Labor Liability Movement",
        )

        entry = {
            "name": str(m.get("name") or ""),
            "movement_date": str(m.get("movement_date") or ""),
            "movement_type": str(m.get("movement_type") or ""),
            "movement_category": str(m.get("movement_category") or ""),
            "direction": direction,
            "currency": cur,
            "amount": float(amount),
            "signed_amount": float(delta),
            "bank_fee_amount": float(fee_applied),
            "running_balance": float(running),
            "counterparty_account": counterparty_id,
            "counterparty_account_name": acc_names.get(counterparty_id, "") if counterparty_id else "",
            "reference_doctype": ref_doctype,
            "reference_name": str(m.get("reference_name") or ""),
            "reference_number": str(m.get("reference_number") or ""),
            "receipt_s3_key": str(m.get("receipt_s3_key") or ""),
            "notes": str(m.get("notes") or ""),
            "is_reconciled": 1 if is_rec else 0,
            "reconciled_at": str(m.get("reconciled_at") or ""),
            "reconciled_by": str(m.get("reconciled_by") or ""),
            "can_cancel": can_cancel,
        }
        entries_asc.append(entry)

    filtered = entries_asc
    if mtype_f:
        filtered = [e for e in filtered if e["movement_type"] == mtype_f]
    if from_f:
        filtered = [e for e in filtered if e["movement_date"] >= from_f]
    if to_f:
        filtered = [e for e in filtered if e["movement_date"] <= to_f]
    if rec_f in ("1", "true", "yes", "reconciled"):
        filtered = [e for e in filtered if e["is_reconciled"] == 1]
    elif rec_f in ("0", "false", "no", "pending"):
        filtered = [e for e in filtered if e["is_reconciled"] == 0]

    entries_desc = list(reversed(filtered))
    resolved_limit = min(max(int(limit or 200), 1), 500)

    return {
        "book_balance": float(running),
        "reconciled_balance": float(reconciled_balance),
        "unreconciled_count": unreconciled_count,
        "total_inflows": float(total_inflows),
        "total_outflows": float(total_outflows),
        "movement_count": len(entries_asc),
        "filtered_count": len(filtered),
        "entries": entries_desc[:resolved_limit],
    }
