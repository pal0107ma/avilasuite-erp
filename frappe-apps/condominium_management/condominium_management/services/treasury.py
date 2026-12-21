"""Lógica determinista de movimientos de tesorería, transferencias y conversiones USD<->VES (RF-07 / A09)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .money import ZERO, quantize_money, quantize_rate, to_decimal, usd_to_ves, ves_to_usd

VALID_MOVEMENT_TYPES = frozenset({"Ingreso", "Egreso", "Transferencia", "Conversión", "Saldo Inicial"})
VALID_CURRENCIES = frozenset({"USD", "VES"})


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

    if mtype in ("Ingreso", "Saldo Inicial"):
        if src_acc:
            raise ValueError(f"Un movimiento de tipo '{mtype}' no debe tener cuenta origen.")
        if not dst_acc:
            raise ValueError(f"Un movimiento de tipo '{mtype}' requiere una cuenta destino.")
        if dst_cur not in VALID_CURRENCIES:
            raise ValueError(f"Moneda destino no soportada: {dst_cur!r}.")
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
        )

    if mtype == "Egreso":
        if dst_acc:
            raise ValueError("Un movimiento de tipo 'Egreso' no debe tener cuenta destino.")
        if not src_acc:
            raise ValueError("Un movimiento de tipo 'Egreso' requiere una cuenta origen.")
        if src_cur not in VALID_CURRENCIES:
            raise ValueError(f"Moneda origen no soportada: {src_cur!r}.")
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

    if mtype == "Transferencia":
        if src_cur != dst_cur:
            raise ValueError(
                "Una 'Transferencia' requiere cuentas en la misma moneda; usa 'Conversión' para USD↔VES."
            )
        if data.destination_amount is not None and data.destination_amount != "":
            dst_amt_check = quantize_money(to_decimal(data.destination_amount, "destination_amount"))
            if dst_amt_check != ZERO and dst_amt_check != src_amt:
                raise ValueError(
                    f"En una Transferencia el monto destino ({dst_amt_check}) debe coincidir con el monto origen ({src_amt})."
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
        )

    # Conversión USD <-> VES
    if src_cur == dst_cur:
        raise ValueError(
            "Una 'Conversión' requiere monedas distintas (USD→VES o VES→USD); usa 'Transferencia' para la misma moneda."
        )
    if rate is None or rate <= 0:
        raise ValueError("Una 'Conversión' requiere una tasa USD/VES mayor a cero.")

    expected_dst = usd_to_ves(src_amt, rate) if src_cur == "USD" else ves_to_usd(src_amt, rate)
    if data.destination_amount is not None and data.destination_amount != "":
        provided_dst = quantize_money(to_decimal(data.destination_amount, "destination_amount"))
        if provided_dst != ZERO and abs(provided_dst - expected_dst) > Decimal("0.01"):
            raise ValueError(
                f"El monto convertido ({provided_dst} {dst_cur}) no coincide con el cálculo a tasa {rate} ({expected_dst} {dst_cur})."
            )
        dst_amt = provided_dst if provided_dst != ZERO else expected_dst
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
    )
