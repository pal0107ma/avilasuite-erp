"""Reglas puras para reportes de pago/abono de propietarios, multipropiedad e historial unificado.

Este módulo no importa `frappe` al nivel superior para permitir pruebas unitarias rápidas en host.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
import hashlib
import json
import re
from typing import Any

from condominium_management.services.money import (
    ZERO,
    quantize_money,
    quantize_rate,
    to_decimal,
    ves_to_usd,
)

OWNER_PAYMENT_TYPES = frozenset({"Pago Total", "Abono"})
OWNER_PAYMENT_METHODS = frozenset(
    {"Pago Móvil", "Transferencia", "Efectivo", "Zelle", "Binance", "USDT"}
)
ELECTRONIC_PAYMENT_METHODS = OWNER_PAYMENT_METHODS - {"Efectivo"}
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass(frozen=True)
class ValidatedOwnerPaymentReport:
    payment_type: str
    payment_date: str
    payment_method: str
    currency: str
    amount_original: Decimal
    exchange_rate: Decimal | None
    amount_usd_estimated: Decimal
    reference_number: str
    receipt_s3_key: str


@dataclass(frozen=True)
class ValidatedOwnerReceiptSubmission:
    unit_ids: tuple[str, ...]
    receipt_s3_key: str
    target_notice: str
    notes: str


@dataclass(frozen=True)
class ValidatedMultipropertySplit:
    unit_id: str
    amount_original: Decimal
    allocation_mode: str
    manual_allocations: tuple[dict[str, Any], ...]


def compute_receipt_sha256(raw_bytes: bytes) -> str:
    """Calcula huella SHA-256 hexadecimal para detección de comprobantes duplicados."""
    return hashlib.sha256(bytes(raw_bytes)).hexdigest()


def is_date_within_ownership_window(
    target_date: str | None,
    start_date: str | None,
    end_date: str | None,
) -> bool:
    """Verifica si una fecha YYYY-MM-DD cae dentro del rango histórico [start_date, end_date]."""
    cleaned = (target_date or "").strip()[:10]
    if not ISO_DATE_RE.match(cleaned):
        return False
    try:
        d = date.fromisoformat(cleaned)
    except ValueError:
        return False
    if start_date and ISO_DATE_RE.match(str(start_date).strip()[:10]):
        if d < date.fromisoformat(str(start_date).strip()[:10]):
            return False
    if end_date and ISO_DATE_RE.match(str(end_date).strip()[:10]):
        if d > date.fromisoformat(str(end_date).strip()[:10]):
            return False
    return True


def parse_target_units_json(raw: Any) -> list[dict[str, str]]:
    if not raw:
        return []
    parsed: Any = raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except Exception:
            return []
    if not isinstance(parsed, list):
        return []
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in parsed:
        if isinstance(item, dict):
            uid = str(item.get("unit_id") or item.get("unit") or "").strip()
            code = str(item.get("unit_code") or uid).strip()
        elif isinstance(item, str):
            uid = item.strip()
            code = uid
        else:
            continue
        if uid and uid not in seen:
            seen.add(uid)
            out.append({"unit_id": uid, "unit_code": code})
    return out


def parse_approved_payments_json(raw: Any) -> list[dict[str, Any]]:
    if not raw:
        return []
    parsed: Any = raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except Exception:
            return []
    if not isinstance(parsed, list):
        return []
    return [item for item in parsed if isinstance(item, dict) and item.get("payment_name")]


def validate_approval_payment_date(payment_date: str | None, today_iso: str) -> str:
    resolved = (payment_date or "").strip()
    if not ISO_DATE_RE.match(resolved):
        raise ValueError("La fecha del pago debe tener formato YYYY-MM-DD.")
    try:
        pay_d = date.fromisoformat(resolved)
        today_d = date.fromisoformat((today_iso or "").strip())
    except ValueError as exc:
        raise ValueError("La fecha del pago no es una fecha calendario válida.") from exc
    if pay_d > today_d:
        raise ValueError(
            f"La fecha del pago ({resolved}) no puede ser posterior a la fecha actual ({today_iso})."
        )
    return resolved


def validate_owner_receipt_submission(
    *,
    unit_ids: list[str] | tuple[str, ...],
    receipt_s3_key: str | None,
    target_notice: str | None = None,
    notes: str | None = None,
) -> ValidatedOwnerReceiptSubmission:
    cleaned_units: list[str] = []
    seen: set[str] = set()
    for raw_uid in unit_ids or []:
        uid = str(raw_uid or "").strip()
        if uid and uid not in seen:
            seen.add(uid)
            cleaned_units.append(uid)

    if not cleaned_units:
        raise ValueError("Debes seleccionar al menos una unidad para asociar el comprobante.")

    cleaned_key = (receipt_s3_key or "").strip()
    if not cleaned_key:
        raise ValueError("Debes adjuntar el comprobante de pago (imagen o PDF).")

    cleaned_notes = (notes or "").strip()
    if len(cleaned_notes) > 400:
        raise ValueError("Las observaciones no pueden superar los 400 caracteres.")

    cleaned_notice = (target_notice or "").strip()
    return ValidatedOwnerReceiptSubmission(
        unit_ids=tuple(cleaned_units),
        receipt_s3_key=cleaned_key,
        target_notice=cleaned_notice,
        notes=cleaned_notes,
    )


def validate_multiproperty_splits(
    *,
    total_amount_original: Any,
    splits: list[dict[str, Any]],
    allowed_unit_ids: set[str] | None = None,
) -> list[ValidatedMultipropertySplit]:
    total_dec = quantize_money(to_decimal(total_amount_original, "amount_original"))
    if total_dec <= ZERO:
        raise ValueError("El monto total del comprobante debe ser mayor a cero.")
    if not splits:
        raise ValueError("Debes indicar al menos una unidad en la distribución del comprobante.")

    validated: list[ValidatedMultipropertySplit] = []
    seen_units: set[str] = set()
    acc_total = ZERO

    for item in splits:
        uid = str(item.get("unit_id") or item.get("unit") or "").strip()
        if not uid:
            raise ValueError("Cada línea de distribución debe especificar una unidad válida.")
        if uid in seen_units:
            raise ValueError(f"La unidad '{uid}' está repetida en la distribución del comprobante.")
        if allowed_unit_ids is not None and uid not in allowed_unit_ids:
            raise ValueError(f"La unidad '{uid}' no pertenece a las unidades habilitadas para este reporte.")
        seen_units.add(uid)

        amt = quantize_money(to_decimal(item.get("amount_original"), "amount_original"))
        if amt <= ZERO:
            raise ValueError(f"El monto asignado a la unidad '{uid}' debe ser mayor a cero.")

        mode = str(item.get("allocation_mode") or "FIFO").strip()
        if mode not in ("FIFO", "Manual"):
            raise ValueError(f"Modo de imputación inválido para '{uid}': {mode!r}.")

        raw_manual = item.get("manual_allocations") or []
        manual_list: list[dict[str, Any]] = []
        if mode == "Manual":
            if not isinstance(raw_manual, list) or not raw_manual:
                raise ValueError(
                    f"En modo Manual para la unidad '{uid}' debes indicar al menos un aviso."
                )
            for m in raw_manual:
                notice_id = str(m.get("notice") or "").strip()
                alloc_usd = quantize_money(to_decimal(m.get("allocated_usd"), "allocated_usd"))
                if not notice_id or alloc_usd <= ZERO:
                    raise ValueError(f"Imputación manual inválida en la unidad '{uid}'.")
                manual_list.append({"notice": notice_id, "allocated_usd": float(alloc_usd)})

        acc_total = quantize_money(acc_total + amt)
        validated.append(
            ValidatedMultipropertySplit(
                unit_id=uid,
                amount_original=amt,
                allocation_mode=mode,
                manual_allocations=tuple(manual_list),
            )
        )

    if acc_total != total_dec:
        raise ValueError(
            f"La suma de los montos distribuidos ({acc_total:.2f}) debe coincidir exactamente "
            f"con el monto total del comprobante ({total_dec:.2f})."
        )

    return validated


def validate_owner_payment_report_input(
    *,
    payment_type: str | None,
    payment_date: str | None,
    payment_method: str | None,
    currency: str | None,
    account_currency: str | None,
    amount_original: Any,
    exchange_rate: Any = None,
    reference_number: str | None = None,
    receipt_s3_key: str | None = None,
) -> ValidatedOwnerPaymentReport:
    resolved_type = (payment_type or "Pago Total").strip()
    if resolved_type not in OWNER_PAYMENT_TYPES:
        raise ValueError("El tipo de pago debe ser 'Pago Total' o 'Abono'.")

    resolved_date = (payment_date or "").strip()
    if not ISO_DATE_RE.match(resolved_date):
        raise ValueError("La fecha del pago debe tener formato YYYY-MM-DD.")

    resolved_method = (payment_method or "").strip()
    if resolved_method not in OWNER_PAYMENT_METHODS:
        raise ValueError(
            f"Método de pago no permitido: {resolved_method!r}. "
            f"Usa uno de: {', '.join(sorted(OWNER_PAYMENT_METHODS))}."
        )

    resolved_currency = (currency or "").strip().upper()
    if resolved_currency not in {"USD", "VES"}:
        raise ValueError("La moneda debe ser 'USD' o 'VES'.")

    expected_acc_currency = (account_currency or "").strip().upper()
    if expected_acc_currency and expected_acc_currency != resolved_currency:
        raise ValueError(
            f"La moneda del pago ({resolved_currency}) no coincide con la moneda de la cuenta destino ({expected_acc_currency})."
        )

    amount_dec = quantize_money(to_decimal(amount_original, "amount_original"))
    if amount_dec <= ZERO:
        raise ValueError("El monto reportado debe ser mayor a cero.")

    resolved_ref = (reference_number or "").strip()
    resolved_receipt = (receipt_s3_key or "").strip()

    if resolved_method in ELECTRONIC_PAYMENT_METHODS:
        if not resolved_receipt:
            raise ValueError(
                f"El comprobante de pago es obligatorio para el método '{resolved_method}'."
            )
        if not resolved_ref:
            raise ValueError(
                f"El número de referencia es obligatorio para el método '{resolved_method}'."
            )

    rate_dec: Decimal | None = None
    if resolved_currency == "USD":
        amount_usd = amount_dec
        if exchange_rate not in (None, "", 0, "0"):
            rate_dec = quantize_rate(to_decimal(exchange_rate, "exchange_rate"))
            if rate_dec <= ZERO:
                raise ValueError("La tasa de cambio USD/VES debe ser mayor a cero.")
    else:
        if exchange_rate in (None, "", 0, "0"):
            raise ValueError(
                "Los pagos en VES requieren una tasa de cambio USD/VES vigente."
            )
        rate_dec = quantize_rate(to_decimal(exchange_rate, "exchange_rate"))
        if rate_dec <= ZERO:
            raise ValueError("La tasa de cambio USD/VES debe ser mayor a cero.")
        amount_usd = ves_to_usd(amount_dec, rate_dec)

    return ValidatedOwnerPaymentReport(
        payment_type=resolved_type,
        payment_date=resolved_date,
        payment_method=resolved_method,
        currency=resolved_currency,
        amount_original=amount_dec,
        exchange_rate=rate_dec,
        amount_usd_estimated=amount_usd,
        reference_number=resolved_ref,
        receipt_s3_key=resolved_receipt,
    )


def build_unified_payment_history(
    reports: list[dict[str, Any]],
    confirmed_payments: list[dict[str, Any]],
    allocations_by_payment: dict[str, list[dict[str, Any]]],
    unit_code_map: dict[str, str] | None = None,
    account_name_map: dict[str, str] | None = None,
    current_owner_cedula: str | None = None,
    target_unit_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Combina reportes (Pendiente/Rechazado/Anulado/Revertido) con pagos contabilizados."""
    u_map = unit_code_map or {}
    a_map = account_name_map or {}
    me_cedula = (current_owner_cedula or "").strip().upper()

    confirmed_ids = {str(p["name"]) for p in confirmed_payments if p.get("name")}
    approved_report_by_payment: dict[str, dict[str, Any]] = {}
    entries: list[dict[str, Any]] = []

    for rep in reports:
        status = str(rep.get("status") or "Pendiente")
        if status == "Borrador":
            continue

        approved_splits = parse_approved_payments_json(rep.get("approved_payments_json"))
        scoped_splits = (
            [
                item
                for item in approved_splits
                if not item.get("unit_id") or str(item.get("unit_id")) in target_unit_ids
            ]
            if target_unit_ids is not None
            else approved_splits
        )
        linked_payment_ids: list[str] = []
        if scoped_splits:
            for item in scoped_splits:
                pid = str(item.get("payment_name") or "")
                if pid and pid not in linked_payment_ids:
                    linked_payment_ids.append(pid)
        elif rep.get("approved_payment"):
            if target_unit_ids is None or str(rep.get("unit") or "") in target_unit_ids:
                linked_payment_ids.append(str(rep["approved_payment"]))

        if status == "Aprobado" and linked_payment_ids:
            matched_ids: list[str] = []
            missing_ids: list[str] = []
            for pid in linked_payment_ids:
                approved_report_by_payment[pid] = rep
                if pid in confirmed_ids:
                    matched_ids.append(pid)
                else:
                    missing_ids.append(pid)

            if matched_ids and not missing_ids:
                continue

            if matched_ids and missing_ids:
                # Reversión parcial en multipropiedad: los pagos vigentes salen en confirmed_payments
                # y cada split cancelado aparece explícitamente como Revertido.
                acc_id = str(rep.get("treasury_account") or "")
                sub_cedula = str(rep.get("submitted_by_cedula") or "").strip().upper()
                sort_ts = str(rep.get("submitted_at") or rep.get("creation") or rep.get("payment_date") or "")
                display_date = str(rep.get("payment_date") or "").strip() or (
                    sort_ts[:10] if len(sort_ts) >= 10 else ""
                )
                split_by_pid = {
                    str(item.get("payment_name") or ""): item for item in scoped_splits
                }
                for missing_pid in missing_ids:
                    sp = split_by_pid.get(missing_pid) or {}
                    sp_unit_id = str(sp.get("unit_id") or rep.get("unit") or "")
                    sp_unit_code = (
                        u_map.get(sp_unit_id)
                        or str(sp.get("unit_code") or rep.get("unit_code_snapshot") or sp_unit_id)
                    )
                    sp_amt_orig = float(quantize_money(sp.get("amount_original") or 0))
                    sp_amt_usd = float(quantize_money(sp.get("amount_usd") or 0))
                    entries.append(
                        {
                            "entry_id": f"report:{rep['name']}:reverted:{missing_pid}",
                            "entry_kind": "report",
                            "report_id": rep["name"],
                            "payment_id": missing_pid,
                            "status": "Revertido",
                            "origin": "Reporte Propietario",
                            "payment_type": rep.get("payment_type") or "Pago Total",
                            "is_receipt_only": False,
                            "unit_id": sp_unit_id,
                            "unit_code": sp_unit_code,
                            "target_units": [{"unit_id": sp_unit_id, "unit_code": sp_unit_code}],
                            "payment_date": display_date,
                            "sort_timestamp": sort_ts,
                            "payment_method": rep.get("payment_method") or "",
                            "treasury_account": acc_id,
                            "treasury_account_name": a_map.get(acc_id, acc_id) if acc_id else "",
                            "currency": rep.get("currency") or "USD",
                            "amount_original": sp_amt_orig,
                            "exchange_rate": float(rep.get("exchange_rate") or 0),
                            "amount_usd": sp_amt_usd,
                            "allocated_total_usd": 0.0,
                            "excess_credit_usd": 0.0,
                            "reference_number": rep.get("reference_number") or "",
                            "receipt_s3_key": rep.get("receipt_s3_key") or "",
                            "notes": rep.get("owner_notes") or "",
                            "rejection_reason": "",
                            "reversal_reason": rep.get("reversal_reason")
                            or f"Pago {missing_pid} revertido por la administradora.",
                            "reviewed_at": str(rep.get("reviewed_at") or "") or None,
                            "submitted_by_name": str(rep.get("owner_name_snapshot") or ""),
                            "submitted_by_cedula": sub_cedula,
                            "is_own_report": bool(me_cedula and sub_cedula == me_cedula),
                            "allocations": [],
                        }
                    )
                continue

            # Si fue aprobado pero todos sus pagos fueron cancelados/revertidos, mostrarlo como Revertido
            status = "Revertido"

        unit_id = str(rep.get("unit") or "")
        acc_id = str(rep.get("treasury_account") or "")
        target_units = parse_target_units_json(rep.get("target_units_json"))
        if not target_units and unit_id:
            target_units = [
                {
                    "unit_id": unit_id,
                    "unit_code": u_map.get(unit_id) or str(rep.get("unit_code_snapshot") or unit_id),
                }
            ]
        else:
            for tu in target_units:
                if tu["unit_id"] in u_map:
                    tu["unit_code"] = u_map[tu["unit_id"]]

        unit_codes_label = ", ".join(tu["unit_code"] for tu in target_units) or (
            u_map.get(unit_id) or str(rep.get("unit_code_snapshot") or unit_id)
        )
        amt_orig = float(quantize_money(rep.get("amount_original") or 0))
        is_receipt_only = amt_orig <= 0 and not (rep.get("payment_method") or "").strip()
        sub_cedula = str(rep.get("submitted_by_cedula") or "").strip().upper()
        sort_ts = str(rep.get("submitted_at") or rep.get("creation") or rep.get("payment_date") or "")
        display_date = str(rep.get("payment_date") or "").strip() or (sort_ts[:10] if len(sort_ts) >= 10 else "")

        entries.append(
            {
                "entry_id": f"report:{rep['name']}",
                "entry_kind": "report",
                "report_id": rep["name"],
                "payment_id": rep.get("approved_payment") or None,
                "status": status,
                "origin": "Reporte Propietario",
                "payment_type": "Comprobante" if is_receipt_only else (rep.get("payment_type") or "Pago Total"),
                "is_receipt_only": is_receipt_only,
                "unit_id": unit_id,
                "unit_code": unit_codes_label,
                "target_units": target_units,
                "payment_date": display_date,
                "sort_timestamp": sort_ts,
                "payment_method": rep.get("payment_method") or "",
                "treasury_account": acc_id,
                "treasury_account_name": a_map.get(acc_id, acc_id) if acc_id else "",
                "currency": (rep.get("currency") or "USD") if not is_receipt_only else "",
                "amount_original": amt_orig,
                "exchange_rate": float(rep.get("exchange_rate") or 0),
                "amount_usd": float(quantize_money(rep.get("amount_usd_estimated") or 0)),
                "allocated_total_usd": 0.0,
                "excess_credit_usd": 0.0,
                "reference_number": rep.get("reference_number") or "",
                "receipt_s3_key": rep.get("receipt_s3_key") or "",
                "notes": rep.get("owner_notes") or "",
                "rejection_reason": rep.get("rejection_reason") or "",
                "reversal_reason": rep.get("reversal_reason") or "",
                "reviewed_at": str(rep.get("reviewed_at") or "") or None,
                "submitted_by_name": str(rep.get("owner_name_snapshot") or ""),
                "submitted_by_cedula": sub_cedula,
                "is_own_report": bool(me_cedula and sub_cedula == me_cedula),
                "allocations": [],
            }
        )

    for pay in confirmed_payments:
        pay_name = str(pay["name"])
        unit_id = str(pay.get("unit") or "")
        acc_id = str(pay.get("treasury_account") or "")
        linked_report = approved_report_by_payment.get(pay_name)
        allocs = allocations_by_payment.get(pay_name, [])
        sub_cedula = str(linked_report.get("submitted_by_cedula") or "").strip().upper() if linked_report else ""

        entries.append(
            {
                "entry_id": f"payment:{pay_name}",
                "entry_kind": "payment",
                "report_id": linked_report["name"] if linked_report else None,
                "payment_id": pay_name,
                "status": "Confirmado",
                "origin": "Reporte Propietario" if linked_report else "Administradora",
                "payment_type": (
                    linked_report.get("payment_type")
                    if linked_report and linked_report.get("payment_type") not in (None, "", "Comprobante")
                    else ("Saldo a Favor" if pay.get("payment_method") == "Saldo a Favor" else "Pago Confirmado")
                ),
                "is_receipt_only": False,
                "unit_id": unit_id,
                "unit_code": u_map.get(unit_id) or unit_id,
                "target_units": [{"unit_id": unit_id, "unit_code": u_map.get(unit_id) or unit_id}],
                "payment_date": str(pay.get("payment_date") or ""),
                "sort_timestamp": str(pay.get("creation") or pay.get("payment_date") or ""),
                "payment_method": pay.get("payment_method") or "",
                "treasury_account": acc_id,
                "treasury_account_name": a_map.get(acc_id, acc_id),
                "currency": pay.get("currency") or "USD",
                "amount_original": float(quantize_money(pay.get("amount_original") or 0)),
                "exchange_rate": float(pay.get("exchange_rate") or 0),
                "amount_usd": float(quantize_money(pay.get("amount_usd") or 0)),
                "allocated_total_usd": float(quantize_money(pay.get("allocated_total_usd") or 0)),
                "excess_credit_usd": float(quantize_money(pay.get("excess_credit_usd") or 0)),
                "reference_number": pay.get("reference_number") or "",
                "receipt_s3_key": pay.get("receipt_s3_key")
                or (linked_report.get("receipt_s3_key") if linked_report else "")
                or "",
                "notes": pay.get("notes") or "",
                "rejection_reason": "",
                "reversal_reason": "",
                "reviewed_at": str(linked_report.get("reviewed_at") or "") or None if linked_report else None,
                "submitted_by_name": str(linked_report.get("owner_name_snapshot") or "") if linked_report else "",
                "submitted_by_cedula": sub_cedula,
                "is_own_report": bool(me_cedula and sub_cedula == me_cedula) if linked_report else False,
                "allocations": [
                    {
                        "notice": str(a.get("notice") or ""),
                        "period_key": str(a.get("period_key") or ""),
                        "allocated_usd": float(quantize_money(a.get("allocated_usd") or 0)),
                    }
                    for a in allocs
                ],
            }
        )

    entries.sort(key=lambda e: (e["payment_date"], e["sort_timestamp"], e["entry_id"]), reverse=True)
    return entries
