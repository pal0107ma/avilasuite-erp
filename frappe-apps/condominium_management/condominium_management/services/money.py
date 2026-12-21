"""Utilidades monetarias y de validación estricta con decimal.Decimal (cero floats binarios)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re

ZERO = Decimal("0.00")
MONEY_QUANT = Decimal("0.01")
ALIQUOT_QUANT = Decimal("0.0001")
RATE_QUANT = Decimal("0.000001")

PERIOD_KEY_PATTERN = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")
RIF_PATTERN = re.compile(r"^[JGVEjgve]-[0-9]{7,9}(-[0-9])?$")


def to_decimal(value: Decimal | int | float | str | None, field_name: str = "value") -> Decimal:
    """Convierte de forma segura a Decimal evitando imprecisiones de float binario."""
    if value is None or value == "":
        return Decimal("0")
    if isinstance(value, bool):
        raise ValueError(f"{field_name} no puede ser booleano.")
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, int):
        result = Decimal(value)
    elif isinstance(value, float):
        result = Decimal(str(value))
    elif isinstance(value, str):
        try:
            result = Decimal(value.strip())
        except InvalidOperation as exc:
            raise ValueError(f"{field_name} no es un número decimal válido: {value!r}") from exc
    else:
        raise ValueError(f"Tipo no soportado para {field_name}: {type(value).__name__}")

    if not result.is_finite():
        raise ValueError(f"{field_name} debe ser un número finito.")
    return result


def quantize_money(value: Decimal | int | float | str | None) -> Decimal:
    return to_decimal(value).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def quantize_aliquot(value: Decimal | int | float | str | None) -> Decimal:
    return to_decimal(value).quantize(ALIQUOT_QUANT, rounding=ROUND_HALF_UP)


def quantize_rate(value: Decimal | int | float | str | None) -> Decimal:
    return to_decimal(value).quantize(RATE_QUANT, rounding=ROUND_HALF_UP)


def usd_to_ves(amount_usd: Decimal | int | float | str, exchange_rate_usd_ves: Decimal | int | float | str) -> Decimal:
    rate = to_decimal(exchange_rate_usd_ves, "exchange_rate_usd_ves")
    if rate <= 0:
        raise ValueError("La tasa de cambio USD/VES debe ser mayor a cero.")
    return quantize_money(to_decimal(amount_usd, "amount_usd") * rate)


def ves_to_usd(amount_ves: Decimal | int | float | str, exchange_rate_usd_ves: Decimal | int | float | str) -> Decimal:
    rate = to_decimal(exchange_rate_usd_ves, "exchange_rate_usd_ves")
    if rate <= 0:
        raise ValueError("La tasa de cambio USD/VES debe ser mayor a cero.")
    return quantize_money(to_decimal(amount_ves, "amount_ves") / rate)


def validate_period_key(period_key: str) -> tuple[int, int]:
    """Valida formato YYYY-MM y retorna (year, month)."""
    cleaned = (period_key or "").strip()
    match = PERIOD_KEY_PATTERN.match(cleaned)
    if not match:
        raise ValueError("El periodo debe tener formato YYYY-MM (por ejemplo, 2026-12).")
    return int(match.group(1)), int(match.group(2))


def normalize_rif(rif: str) -> str:
    cleaned = (rif or "").strip().upper()
    if not RIF_PATTERN.match(cleaned):
        raise ValueError("Formato de RIF inválido (ej. J-12345678-9).")
    return cleaned
