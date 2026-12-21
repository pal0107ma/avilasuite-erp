"""Validación y parseo idempotente de saldos iniciales de corte (RF-10 / A07)."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from decimal import Decimal
import io
from typing import Any, Sequence

from .aliquot import calculate_aliquots_by_area
from .money import ZERO, quantize_money, to_decimal
from .treasury import VALID_CURRENCIES

VALID_ACCOUNT_TYPES = frozenset({"Banco", "Caja", "Custodia Terceros", "Billetera Digital"})
VALID_FUND_TYPES = frozenset({"Reserva", "Prestaciones", "Especial"})


@dataclass(frozen=True)
class OpeningImportValidation:
    valid: bool
    units: tuple[dict[str, Any], ...]
    accounts: tuple[dict[str, Any], ...]
    funds: tuple[dict[str, Any], ...]
    total_units_receivable_usd: Decimal
    total_units_credit_usd: Decimal
    total_treasury_usd: Decimal
    total_treasury_ves: Decimal
    total_aliquot_percent: Decimal
    errors: tuple[str, ...]


def parse_csv_rows(csv_text: str) -> list[dict[str, str]]:
    """Convierte texto CSV con encabezados en una lista de diccionarios normalizados."""
    cleaned = (csv_text or "").strip()
    if not cleaned:
        return []
    reader = csv.DictReader(io.StringIO(cleaned))
    rows: list[dict[str, str]] = []
    for raw in reader:
        normalized = {
            (k or "").strip(): (v or "").strip()
            for k, v in raw.items()
            if k is not None and k.strip() != ""
        }
        if any(normalized.values()):
            rows.append(normalized)
    return rows


def validate_opening_payload(
    units: Sequence[dict[str, Any]] | str | None = None,
    accounts: Sequence[dict[str, Any]] | str | None = None,
    funds: Sequence[dict[str, Any]] | str | None = None,
    aliquot_tolerance: Decimal | int | float | str = Decimal("0.0100"),
    auto_calculate_aliquots: bool = True,
) -> OpeningImportValidation:
    """Valida lotes de unidades, cuentas y fondos iniciales devolviendo totales conciliables."""
    unit_rows = parse_csv_rows(units) if isinstance(units, str) else list(units or [])
    account_rows = parse_csv_rows(accounts) if isinstance(accounts, str) else list(accounts or [])
    fund_rows = parse_csv_rows(funds) if isinstance(funds, str) else list(funds or [])

    errors: list[str] = []
    clean_units: list[dict[str, Any]] = []
    clean_accounts: list[dict[str, Any]] = []
    clean_funds: list[dict[str, Any]] = []

    seen_units: set[str] = set()
    total_receivable = ZERO
    total_credit = ZERO

    for idx, row in enumerate(unit_rows, start=1):
        code = str(row.get("unit_code") or "").strip().upper()
        if not code:
            errors.append(f"units[{idx}]: unit_code es obligatorio.")
            continue
        if code in seen_units:
            errors.append(f"units[{idx}]: unit_code duplicado '{code}'.")
            continue
        seen_units.add(code)

        try:
            area = to_decimal(row.get("area_m2"), "area_m2")
            if area <= 0:
                errors.append(f"units[{idx}] ({code}): area_m2 debe ser mayor a cero.")
                continue
        except ValueError as exc:
            errors.append(f"units[{idx}] ({code}): {exc}")
            continue

        try:
            debt_usd = quantize_money(to_decimal(row.get("opening_debt_usd") or 0, "opening_debt_usd"))
            credit_usd = quantize_money(
                to_decimal(row.get("opening_credit_usd") or 0, "opening_credit_usd")
            )
        except ValueError as exc:
            errors.append(f"units[{idx}] ({code}): {exc}")
            continue

        if debt_usd < 0 or credit_usd < 0:
            errors.append(f"units[{idx}] ({code}): saldos iniciales no pueden ser negativos.")
            continue
        if debt_usd > 0 and credit_usd > 0:
            errors.append(
                f"units[{idx}] ({code}): no puede tener simultáneamente deuda inicial y saldo a favor inicial."
            )
            continue

        total_receivable = quantize_money(total_receivable + debt_usd)
        total_credit = quantize_money(total_credit + credit_usd)

        clean_units.append(
            {
                "unit_code": code,
                "tower_block": str(row.get("tower_block") or "").strip(),
                "floor": str(row.get("floor") or "").strip(),
                "area_m2": str(area),
                "aliquot_percent": "",
                "owner_name": str(row.get("owner_name") or "").strip(),
                "owner_cedula": str(row.get("owner_cedula") or "").strip().upper(),
                "owner_email": str(row.get("owner_email") or "").strip(),
                "owner_phone": str(row.get("owner_phone") or "").strip(),
                "opening_debt_usd": str(debt_usd),
                "opening_credit_usd": str(credit_usd),
            }
        )

    total_aliquot = Decimal("0.0000")
    if clean_units and not errors:
        # Las unidades guardan únicamente m²; las alícuotas siempre se calculan dinámicamente por área
        computed = calculate_aliquots_by_area([(u["unit_code"], u["area_m2"]) for u in clean_units])
        for u in clean_units:
            u["aliquot_percent"] = str(computed[u["unit_code"]])
        total_aliquot = Decimal("100.0000")

    seen_funds: set[str] = set()
    default_reserve_count = 0
    for idx, row in enumerate(fund_rows, start=1):
        fname = str(row.get("fund_name") or "").strip()
        if not fname:
            errors.append(f"funds[{idx}]: fund_name es obligatorio.")
            continue
        if fname in seen_funds:
            errors.append(f"funds[{idx}]: fund_name duplicado '{fname}'.")
            continue
        seen_funds.add(fname)

        ftype = str(row.get("fund_type") or "Reserva").strip()
        if ftype not in VALID_FUND_TYPES:
            errors.append(f"funds[{idx}] ({fname}): fund_type inválido '{ftype}'.")
            continue

        is_def = str(row.get("is_default_reserve") or "0").strip().lower() in ("1", "true", "yes", "si")
        if is_def:
            default_reserve_count += 1
            if ftype != "Reserva":
                errors.append(f"funds[{idx}] ({fname}): solo un fondo 'Reserva' puede ser reserva por defecto.")

        try:
            acc_bal = quantize_money(to_decimal(row.get("accounting_balance_usd") or 0))
            cash_usd = quantize_money(to_decimal(row.get("available_cash_usd") or 0))
            cash_ves = quantize_money(to_decimal(row.get("available_cash_ves") or 0))
        except ValueError as exc:
            errors.append(f"funds[{idx}] ({fname}): {exc}")
            continue

        clean_funds.append(
            {
                "fund_name": fname,
                "fund_type": ftype,
                "is_default_reserve": 1 if is_def else 0,
                "accounting_balance_usd": str(acc_bal),
                "available_cash_usd": str(cash_usd),
                "available_cash_ves": str(cash_ves),
            }
        )

    if default_reserve_count > 1:
        errors.append("No puede haber más de un Fondo de Reserva por defecto en el lote.")

    seen_accounts: set[str] = set()
    total_treasury_usd = ZERO
    total_treasury_ves = ZERO

    for idx, row in enumerate(account_rows, start=1):
        aname = str(row.get("account_name") or "").strip()
        if not aname:
            errors.append(f"accounts[{idx}]: account_name es obligatorio.")
            continue
        if aname in seen_accounts:
            errors.append(f"accounts[{idx}]: account_name duplicado '{aname}'.")
            continue
        seen_accounts.add(aname)

        atype = str(row.get("account_type") or "Banco").strip()
        if atype not in VALID_ACCOUNT_TYPES:
            errors.append(f"accounts[{idx}] ({aname}): account_type inválido '{atype}'.")
            continue

        cur = str(row.get("currency") or "USD").strip().upper()
        if cur not in VALID_CURRENCIES:
            errors.append(f"accounts[{idx}] ({aname}): moneda inválida '{cur}'.")
            continue

        try:
            bal = quantize_money(to_decimal(row.get("opening_balance") or 0, "opening_balance"))
            if bal < 0:
                errors.append(f"accounts[{idx}] ({aname}): opening_balance no puede ser negativo.")
                continue
        except ValueError as exc:
            errors.append(f"accounts[{idx}] ({aname}): {exc}")
            continue

        if cur == "USD":
            total_treasury_usd = quantize_money(total_treasury_usd + bal)
        else:
            total_treasury_ves = quantize_money(total_treasury_ves + bal)

        clean_accounts.append(
            {
                "account_name": aname,
                "account_type": atype,
                "currency": cur,
                "bank_name": str(row.get("bank_name") or "").strip(),
                "account_number": str(row.get("account_number") or "").strip(),
                "holder_name": str(row.get("holder_name") or "").strip(),
                "fund": str(row.get("fund") or "").strip(),
                "opening_balance": str(bal),
            }
        )

    if not clean_units and not clean_accounts and not clean_funds:
        errors.append("El lote de saldos iniciales debe incluir al menos una unidad, cuenta o fondo.")

    return OpeningImportValidation(
        valid=len(errors) == 0,
        units=tuple(clean_units),
        accounts=tuple(clean_accounts),
        funds=tuple(clean_funds),
        total_units_receivable_usd=total_receivable,
        total_units_credit_usd=total_credit,
        total_treasury_usd=total_treasury_usd,
        total_treasury_ves=total_treasury_ves,
        total_aliquot_percent=total_aliquot,
        errors=tuple(errors),
    )
