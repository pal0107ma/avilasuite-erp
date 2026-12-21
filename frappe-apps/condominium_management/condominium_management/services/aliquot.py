"""Cálculo y validación determinista de alícuotas y prorrateo por método del mayor resto (Hamilton)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP
from typing import Iterable, Sequence

from .money import ALIQUOT_QUANT, to_decimal


@dataclass(frozen=True)
class AliquotValidationResult:
    valid: bool
    total_percent: Decimal
    difference: Decimal
    tolerance: Decimal
    error: str | None = None


def hamilton_allocate(
    total: Decimal | int | float | str,
    weighted_items: Sequence[tuple[str, Decimal | int | float | str]],
    quant: Decimal = Decimal("0.01"),
) -> dict[str, Decimal]:
    """Distribuye un total exacto proporcionalmente a los pesos usando el método de Hamilton.

    Garantiza que sum(resultado.values()) == quantize(total, quant) con desempate
    determinista por clave lexicográfica.
    """
    if not weighted_items:
        raise ValueError("Se requiere al menos un elemento para prorratear.")

    total_dec = to_decimal(total, "total").quantize(quant, rounding=ROUND_HALF_UP)
    if total_dec < 0:
        raise ValueError("El total a distribuir no puede ser negativo.")

    normalized_weights: list[tuple[str, Decimal]] = []
    seen_keys: set[str] = set()
    total_weight = Decimal("0")
    for key, raw_weight in weighted_items:
        if key in seen_keys:
            raise ValueError(f"Clave duplicada en prorrateo: {key}")
        seen_keys.add(key)
        weight = to_decimal(raw_weight, f"weight[{key}]")
        if weight <= 0:
            raise ValueError(f"El peso de {key} debe ser mayor a cero.")
        normalized_weights.append((key, weight))
        total_weight += weight

    if total_dec == 0:
        return {key: Decimal("0").quantize(quant) for key, _ in normalized_weights}

    # Escala a unidades discretas de `quant` (ej. centavos o diezmilésimas de %)
    total_units = int((total_dec / quant).to_integral_exact())

    floors: dict[str, int] = {}
    remainders: list[tuple[Decimal, str]] = []
    allocated_units = 0

    for key, weight in normalized_weights:
        exact_units = (Decimal(total_units) * weight) / total_weight
        floor_units = int(exact_units.to_integral_value(rounding=ROUND_DOWN))
        remainder = exact_units - Decimal(floor_units)
        floors[key] = floor_units
        allocated_units += floor_units
        remainders.append((remainder, key))

    missing_units = total_units - allocated_units
    # Mayor residuo primero; ante empate exacto, clave ascendente para 100% determinismo
    remainders.sort(key=lambda pair: (-pair[0], pair[1]))

    for idx in range(missing_units):
        _, target_key = remainders[idx]
        floors[target_key] += 1

    return {key: (Decimal(units) * quant).quantize(quant) for key, units in floors.items()}


def calculate_aliquots_by_area(
    units: Sequence[tuple[str, Decimal | int | float | str]],
) -> dict[str, Decimal]:
    """Calcula alícuotas por superficie (m²) con suma exacta 100.0000%."""
    if not units:
        raise ValueError("No hay unidades para calcular alícuotas.")
    return hamilton_allocate(Decimal("100.0000"), units, quant=ALIQUOT_QUANT)


def validate_aliquot_sum(
    aliquots: Iterable[tuple[str, Decimal | int | float | str]],
    tolerance: Decimal | int | float | str = Decimal("0.0100"),
) -> AliquotValidationResult:
    """Valida que cada alícuota sea positiva y que la suma sea 100% dentro de la tolerancia."""
    tol = to_decimal(tolerance, "tolerance")
    if tol < 0:
        raise ValueError("La tolerancia de alícuotas no puede ser negativa.")

    total = Decimal("0")
    count = 0
    for unit_code, raw_aliquot in aliquots:
        count += 1
        aliquot = to_decimal(raw_aliquot, f"aliquot[{unit_code}]")
        if aliquot <= 0:
            return AliquotValidationResult(
                valid=False,
                total_percent=total.quantize(ALIQUOT_QUANT, rounding=ROUND_HALF_UP),
                difference=(total - Decimal("100")).quantize(ALIQUOT_QUANT, rounding=ROUND_HALF_UP),
                tolerance=tol,
                error=f"La unidad {unit_code} tiene una alícuota inválida ({aliquot}%). Debe ser mayor a 0.",
            )
        total += aliquot

    if count == 0:
        return AliquotValidationResult(
            valid=False,
            total_percent=Decimal("0.0000"),
            difference=Decimal("-100.0000"),
            tolerance=tol,
            error="Debe existir al menos una unidad activa para cerrar el periodo.",
        )

    total_q = total.quantize(ALIQUOT_QUANT, rounding=ROUND_HALF_UP)
    diff = (total_q - Decimal("100.0000")).quantize(ALIQUOT_QUANT, rounding=ROUND_HALF_UP)
    if abs(diff) > tol:
        return AliquotValidationResult(
            valid=False,
            total_percent=total_q,
            difference=diff,
            tolerance=tol,
            error=(
                f"La suma de alícuotas activas es {total_q}% (diferencia {diff}%), "
                f"fuera de la tolerancia permitida (±{tol}%)."
            ),
        )

    return AliquotValidationResult(
        valid=True,
        total_percent=total_q,
        difference=diff,
        tolerance=tol,
        error=None,
    )
