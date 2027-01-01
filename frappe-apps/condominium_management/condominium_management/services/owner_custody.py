"""Motor puro (sin Frappe) para historial y saldo corrido de cuentas en custodia de propietarios."""

from __future__ import annotations

from typing import Any

from condominium_management.services.money import ZERO, quantize_money, to_decimal


def _build_movement_concept(
    *,
    movement: dict[str, Any],
    direction: str,
    counterparty_name: str,
    expense_info: dict[str, Any] | None,
) -> str:
    mtype = str(movement.get("movement_type") or "").strip()
    notes = str(movement.get("notes") or "").strip()

    if mtype == "Saldo Inicial":
        return notes or "Saldo inicial asignado en custodia"

    if mtype == "Ingreso":
        return notes or "Entrega directa a custodia"

    if mtype == "Transferencia":
        if direction == "in":
            base = f"Asignación recibida desde {counterparty_name}" if counterparty_name else "Asignación recibida"
        else:
            base = f"Devolución enviada a {counterparty_name}" if counterparty_name else "Devolución enviada"
        return f"{base} · {notes}" if notes and notes.lower() not in base.lower() else base

    if mtype == "Conversión":
        src_cur = str(movement.get("source_currency") or "").upper()
        dst_cur = str(movement.get("destination_currency") or "").upper()
        rate = movement.get("exchange_rate")
        rate_str = f" (tasa {float(rate):.2f})" if rate and float(rate) > 0 else ""
        if direction == "in":
            base = f"Conversión recibida {src_cur}→{dst_cur} desde {counterparty_name or 'otra cuenta'}{rate_str}"
        else:
            base = f"Conversión enviada {src_cur}→{dst_cur} hacia {counterparty_name or 'otra cuenta'}{rate_str}"
        return f"{base} · {notes}" if notes else base

    if mtype == "Egreso":
        if expense_info:
            supplier = str(expense_info.get("supplier_name") or "").strip()
            desc = str(expense_info.get("description") or "").strip()
            inv = str(expense_info.get("invoice_number") or "").strip()
            parts = [p for p in (supplier, desc) if p]
            label = " — ".join(parts) if parts else str(movement.get("reference_name") or "Gasto")
            if inv:
                label = f"{label} (Fact. {inv})"
            return f"Pago de gasto: {label}"
        return notes or "Egreso registrado desde custodia"

    return notes or mtype or "Movimiento de custodia"


def build_custody_account_ledger(
    *,
    account_id: str,
    currency: str,
    movements: list[dict[str, Any]],
    account_name_map: dict[str, str] | None = None,
    expense_map: dict[str, dict[str, Any]] | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    """Calcula el historial con saldo corrido exacto (Decimal) para una cuenta en custodia.

    Procesa los movimientos en orden cronológico ascendente para obtener el saldo resultante
    exacto después de cada operación y devuelve las entradas ordenadas de más reciente a más antigua.
    """
    acc_names = account_name_map or {}
    exp_map = expense_map or {}
    cur = (currency or "USD").upper()

    ordered = sorted(
        movements,
        key=lambda m: (
            str(m.get("movement_date") or ""),
            str(m.get("creation") or ""),
            str(m.get("name") or ""),
        ),
    )

    running = ZERO
    total_inflows = ZERO
    total_outflows = ZERO
    entries_asc: list[dict[str, Any]] = []

    for m in ordered:
        src_acc = str(m.get("source_account") or "")
        dst_acc = str(m.get("destination_account") or "")

        if dst_acc == account_id and src_acc != account_id:
            direction = "in"
            amount = quantize_money(to_decimal(m.get("destination_amount") or 0))
            counterparty_id = src_acc
            running = quantize_money(running + amount)
            total_inflows = quantize_money(total_inflows + amount)
        elif src_acc == account_id and dst_acc != account_id:
            direction = "out"
            fee = quantize_money(to_decimal(m.get("bank_fee_amount") or 0))
            amount = quantize_money(to_decimal(m.get("source_amount") or 0) + fee)
            counterparty_id = dst_acc
            running = quantize_money(running - amount)
            total_outflows = quantize_money(total_outflows + amount)
        else:
            continue

        counterparty_name = acc_names.get(counterparty_id, "") if counterparty_id else ""
        ref_doctype = str(m.get("reference_doctype") or "")
        ref_name = str(m.get("reference_name") or "")
        expense_info = exp_map.get(ref_name) if ref_doctype == "Condominium Expense" and ref_name else None

        receipt_key = str(m.get("receipt_s3_key") or "").strip()
        if not receipt_key and expense_info:
            receipt_key = str(expense_info.get("receipt_s3_key") or "").strip()

        concept = _build_movement_concept(
            movement=m,
            direction=direction,
            counterparty_name=counterparty_name,
            expense_info=expense_info,
        )
        fee_val = quantize_money(to_decimal(m.get("bank_fee_amount") or 0))
        if direction == "out" and fee_val > ZERO:
            concept = f"{concept} (incl. comisión/IGTF {fee_val:.2f} {cur})"

        entries_asc.append(
            {
                "movement_id": str(m.get("name") or ""),
                "movement_date": str(m.get("movement_date") or ""),
                "movement_type": str(m.get("movement_type") or ""),
                "direction": direction,
                "currency": cur,
                "amount": float(amount),
                "signed_amount": float(amount if direction == "in" else -amount),
                "running_balance": float(running),
                "concept": concept,
                "counterparty_account_name": counterparty_name,
                "reference_doctype": ref_doctype,
                "reference_name": ref_name,
                "reference_number": str(m.get("reference_number") or ""),
                "receipt_s3_key": receipt_key,
                "notes": str(m.get("notes") or ""),
            }
        )

    entries_desc = list(reversed(entries_asc))
    resolved_limit = min(max(int(limit or 200), 1), 500)

    return {
        "total_inflows": float(total_inflows),
        "total_outflows": float(total_outflows),
        "computed_balance": float(running),
        "movement_count": len(entries_asc),
        "entries": entries_desc[:resolved_limit],
    }
