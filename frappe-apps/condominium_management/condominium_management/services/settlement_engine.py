"""Motor determinista de cierre mensual y prorrateo (alícuota, partes iguales, por torre y exclusivos).

Fórmula conceptual:
    cuota_i = suma_cubetas_prorrateo_i + aporte_reserva_i + gastos_exclusivos_i

Todo el cálculo usa decimal.Decimal y el método del mayor resto (Hamilton) para
garantizar que la suma distribuida coincida al centavo exacto con el total del cierre.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Sequence

from .aliquot import hamilton_allocate, validate_aliquot_sum
from .money import MONEY_QUANT, ZERO, quantize_aliquot, quantize_money, quantize_rate, to_decimal, usd_to_ves

COMMON_EXPENSE_TYPES = frozenset({"Común", "Extraordinario"})
EXCLUSIVE_EXPENSE_TYPE = "Exclusivo"
VALID_EXPENSE_TYPES = COMMON_EXPENSE_TYPES | {EXCLUSIVE_EXPENSE_TYPE}

ALLOCATION_ALIQUOT = "Alícuota"
ALLOCATION_EQUAL = "Partes Iguales"
ALLOCATION_TOWER_ALIQUOT = "Por Torre (Alícuota)"
ALLOCATION_TOWER_EQUAL = "Por Torre (Partes Iguales)"
VALID_ALLOCATION_BASES = frozenset(
    {
        ALLOCATION_ALIQUOT,
        ALLOCATION_EQUAL,
        ALLOCATION_TOWER_ALIQUOT,
        ALLOCATION_TOWER_EQUAL,
    }
)


@dataclass(frozen=True)
class SettlementUnitInput:
    unit_code: str
    aliquot_percent: Decimal
    owner_snapshot: str = ""
    tower_block: str = ""


@dataclass(frozen=True)
class SettlementExpenseInput:
    expense_id: str
    description: str
    expense_type: str
    amount_usd: Decimal
    target_unit: str | None = None
    category: str = ""
    original_currency: str = "USD"
    original_amount: Decimal = ZERO
    allocation_basis: str = ALLOCATION_ALIQUOT
    target_tower: str | None = None
    apply_reserve_fund: bool | None = None
    installment_label: str = ""


@dataclass(frozen=True)
class SettlementConfigInput:
    period_key: str
    exchange_rate_usd_ves: Decimal
    reserve_fund_percent: Decimal = Decimal("10.00")
    aliquot_tolerance: Decimal = Decimal("0.0100")


@dataclass(frozen=True)
class SettlementLineResult:
    unit_code: str
    owner_snapshot: str
    aliquot_percent: Decimal
    common_share_usd: Decimal
    reserve_share_usd: Decimal
    exclusive_charges_usd: Decimal
    rounding_adjustment_usd: Decimal
    total_usd: Decimal
    total_ves: Decimal


@dataclass(frozen=True)
class SettlementPreviewResult:
    period_key: str
    exchange_rate_usd_ves: Decimal
    reserve_fund_percent: Decimal
    total_aliquot_percent: Decimal
    common_expenses_usd: Decimal
    reserve_contribution_usd: Decimal
    exclusive_expenses_usd: Decimal
    grand_total_usd: Decimal
    grand_total_ves: Decimal
    lines: tuple[SettlementLineResult, ...]
    reserve_eligible_base_usd: Decimal = ZERO
    extraordinary_expenses_usd: Decimal = ZERO


def _resolve_bucket_weights(
    sorted_units: list[SettlementUnitInput],
    basis: str,
    target_tower: str | None,
    expense_id: str,
) -> list[tuple[str, Decimal]]:
    if basis == ALLOCATION_ALIQUOT:
        return [(u.unit_code, to_decimal(u.aliquot_percent)) for u in sorted_units]
    if basis == ALLOCATION_EQUAL:
        return [(u.unit_code, Decimal("1")) for u in sorted_units]

    tower_norm = (target_tower or "").strip().lower()
    if not tower_norm:
        raise ValueError(f"El gasto {expense_id} requiere especificar la torre objetivo ({basis}).")
    tower_units = [u for u in sorted_units if (u.tower_block or "").strip().lower() == tower_norm]
    if not tower_units:
        raise ValueError(
            f"El gasto {expense_id} apunta a la torre '{target_tower}', pero no hay unidades activas en esa torre."
        )
    if basis == ALLOCATION_TOWER_ALIQUOT:
        return [(u.unit_code, to_decimal(u.aliquot_percent)) for u in tower_units]
    if basis == ALLOCATION_TOWER_EQUAL:
        return [(u.unit_code, Decimal("1")) for u in tower_units]
    raise ValueError(f"Criterio de prorrateo no soportado en {expense_id}: {basis!r}")


def calculate_monthly_settlement(
    units: Sequence[SettlementUnitInput],
    expenses: Sequence[SettlementExpenseInput],
    config: SettlementConfigInput,
) -> SettlementPreviewResult:
    """Calcula de forma determinista las cuotas por unidad de un cierre mensual."""
    if not units:
        raise ValueError("No existen unidades activas para calcular el cierre mensual.")
    if not expenses:
        raise ValueError("No existen gastos aprobados pendientes de liquidar para este periodo.")

    rate = quantize_rate(config.exchange_rate_usd_ves)
    if rate <= 0:
        raise ValueError("La tasa de cambio USD/VES debe ser mayor a cero.")

    reserve_pct = to_decimal(config.reserve_fund_percent, "reserve_fund_percent")
    if reserve_pct < 0 or reserve_pct > Decimal("100"):
        raise ValueError("El porcentaje de aporte al fondo de reserva debe estar entre 0 y 100.")

    # Orden determinista por unit_code
    sorted_units = sorted(units, key=lambda u: u.unit_code)
    unit_codes = {u.unit_code for u in sorted_units}
    if len(unit_codes) != len(sorted_units):
        raise ValueError("Existen códigos de unidad duplicados en el cierre.")

    validation = validate_aliquot_sum(
        [(u.unit_code, u.aliquot_percent) for u in sorted_units],
        tolerance=config.aliquot_tolerance,
    )
    if not validation.valid:
        raise ValueError(validation.error or "La suma de alícuotas activas no es válida.")

    common_total = ZERO
    extraordinary_total = ZERO
    exclusive_total = ZERO
    reserve_base_total = ZERO
    exclusive_by_unit: dict[str, Decimal] = {u.unit_code: ZERO for u in sorted_units}

    # Cubetas de prorrateo: clave = (basis, tower_norm)
    bucket_totals: dict[tuple[str, str], Decimal] = {}
    bucket_reserve_bases: dict[tuple[str, str], Decimal] = {}
    bucket_weights_map: dict[tuple[str, str], list[tuple[str, Decimal]]] = {}

    for exp in expenses:
        if exp.expense_type not in VALID_EXPENSE_TYPES:
            raise ValueError(f"Tipo de gasto no soportado en {exp.expense_id}: {exp.expense_type!r}")
        amt = quantize_money(exp.amount_usd)
        if amt <= 0:
            raise ValueError(f"El monto en USD del gasto {exp.expense_id} debe ser mayor a cero.")

        if exp.expense_type == EXCLUSIVE_EXPENSE_TYPE:
            if not exp.target_unit or exp.target_unit not in unit_codes:
                raise ValueError(
                    f"El gasto exclusivo {exp.expense_id} apunta a una unidad inexistente o inactiva: "
                    f"{exp.target_unit!r}"
                )
            exclusive_by_unit[exp.target_unit] = quantize_money(
                exclusive_by_unit[exp.target_unit] + amt
            )
            exclusive_total = quantize_money(exclusive_total + amt)
            continue

        basis = (exp.allocation_basis or ALLOCATION_ALIQUOT).strip()
        if basis not in VALID_ALLOCATION_BASES:
            raise ValueError(f"Criterio de prorrateo no soportado en {exp.expense_id}: {basis!r}")
        tower_key = (exp.target_tower or "").strip().lower() if basis.startswith("Por Torre") else ""
        bucket_key = (basis, tower_key)

        if bucket_key not in bucket_weights_map:
            bucket_weights_map[bucket_key] = _resolve_bucket_weights(
                sorted_units, basis, exp.target_tower, exp.expense_id
            )

        bucket_totals[bucket_key] = quantize_money(bucket_totals.get(bucket_key, ZERO) + amt)
        common_total = quantize_money(common_total + amt)
        if exp.expense_type == "Extraordinario":
            extraordinary_total = quantize_money(extraordinary_total + amt)

        # Por defecto: Común -> True, Extraordinario -> False (si apply_reserve_fund es None)
        applies_reserve = (
            bool(exp.apply_reserve_fund)
            if exp.apply_reserve_fund is not None
            else (exp.expense_type == "Común")
        )
        if applies_reserve:
            reserve_base_total = quantize_money(reserve_base_total + amt)
            bucket_reserve_bases[bucket_key] = quantize_money(
                bucket_reserve_bases.get(bucket_key, ZERO) + amt
            )

    common_share_by_unit: dict[str, Decimal] = {u.unit_code: ZERO for u in sorted_units}
    naive_common_by_unit: dict[str, Decimal] = {u.unit_code: ZERO for u in sorted_units}
    reserve_weight_by_unit: dict[str, Decimal] = {u.unit_code: ZERO for u in sorted_units}

    for bucket_key, bucket_total in bucket_totals.items():
        weights = bucket_weights_map[bucket_key]
        total_w = sum((w for _, w in weights), ZERO)
        alloc = hamilton_allocate(bucket_total, weights, quant=MONEY_QUANT)
        for ucode, w in weights:
            common_share_by_unit[ucode] = quantize_money(common_share_by_unit[ucode] + alloc[ucode])
            naive_piece = ((bucket_total * w) / total_w).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
            naive_common_by_unit[ucode] = quantize_money(naive_common_by_unit[ucode] + naive_piece)

        res_base_bucket = bucket_reserve_bases.get(bucket_key, ZERO)
        if res_base_bucket > ZERO:
            for ucode, w in weights:
                # Peso exacto sin redondear para distribuir el aporte de reserva proporcionalmente
                reserve_weight_by_unit[ucode] = reserve_weight_by_unit[ucode] + (res_base_bucket * w) / total_w

    reserve_total = quantize_money((reserve_base_total * reserve_pct) / Decimal("100"))
    grand_total_usd = quantize_money(common_total + reserve_total + exclusive_total)

    reserve_alloc: dict[str, Decimal] = {u.unit_code: ZERO for u in sorted_units}
    naive_reserve_by_unit: dict[str, Decimal] = {u.unit_code: ZERO for u in sorted_units}

    if reserve_total > ZERO:
        active_reserve_weights = [
            (u.unit_code, reserve_weight_by_unit[u.unit_code])
            for u in sorted_units
            if reserve_weight_by_unit[u.unit_code] > ZERO
        ]
        if not active_reserve_weights:
            active_reserve_weights = [(u.unit_code, to_decimal(u.aliquot_percent)) for u in sorted_units]
        total_rw = sum((w for _, w in active_reserve_weights), ZERO)
        alloc_res = hamilton_allocate(reserve_total, active_reserve_weights, quant=MONEY_QUANT)
        for ucode, w in active_reserve_weights:
            reserve_alloc[ucode] = alloc_res[ucode]
            naive_reserve_by_unit[ucode] = ((reserve_total * w) / total_rw).quantize(
                MONEY_QUANT, rounding=ROUND_HALF_UP
            )

    lines: list[SettlementLineResult] = []
    for unit in sorted_units:
        weight = to_decimal(unit.aliquot_percent)
        common_share = common_share_by_unit[unit.unit_code]
        reserve_share = reserve_alloc[unit.unit_code]
        exclusive_share = exclusive_by_unit[unit.unit_code]

        rounding_adj = quantize_money(
            (common_share - naive_common_by_unit[unit.unit_code])
            + (reserve_share - naive_reserve_by_unit[unit.unit_code])
        )

        unit_total_usd = quantize_money(common_share + reserve_share + exclusive_share)
        unit_total_ves = usd_to_ves(unit_total_usd, rate)

        lines.append(
            SettlementLineResult(
                unit_code=unit.unit_code,
                owner_snapshot=unit.owner_snapshot,
                aliquot_percent=quantize_aliquot(weight),
                common_share_usd=common_share,
                reserve_share_usd=reserve_share,
                exclusive_charges_usd=exclusive_share,
                rounding_adjustment_usd=rounding_adj,
                total_usd=unit_total_usd,
                total_ves=unit_total_ves,
            )
        )

    # Invariante contable estricta al centavo exacto
    distributed_usd = quantize_money(sum((line.total_usd for line in lines), ZERO))
    if distributed_usd != grand_total_usd:
        raise RuntimeError(
            f"Inconsistencia interna de prorrateo: distribuido={distributed_usd} != total={grand_total_usd}"
        )

    grand_total_ves = quantize_money(sum((line.total_ves for line in lines), ZERO))

    return SettlementPreviewResult(
        period_key=config.period_key,
        exchange_rate_usd_ves=rate,
        reserve_fund_percent=quantize_money(reserve_pct),
        total_aliquot_percent=validation.total_percent,
        common_expenses_usd=common_total,
        reserve_contribution_usd=reserve_total,
        exclusive_expenses_usd=exclusive_total,
        grand_total_usd=grand_total_usd,
        grand_total_ves=grand_total_ves,
        lines=tuple(lines),
        reserve_eligible_base_usd=reserve_base_total,
        extraordinary_expenses_usd=extraordinary_total,
    )
