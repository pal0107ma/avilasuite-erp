"""Motor determinista de Pasivo Laboral Venezolano (LOTTT Art. 142 y Art. 144).

Cubre garantía trimestral, días adicionales por antigüedad, retroactividad comparativa,
intereses sobre prestaciones, tope de anticipos (75%) y liquidación final con verificación
de liquidez contra el fondo de prestaciones.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from condominium_management.services.money import ZERO, quantize_money, to_decimal
from condominium_management.services.payroll import (
    LotttParams,
    compute_completed_service_years,
    compute_integral_daily_salary,
    compute_retroactive_service_years,
    compute_service_duration,
    parse_iso_date,
)

VALID_TERMINATION_REASONS = ("Renuncia", "Despido Justificado", "Despido Injustificado")

VALID_LIABILITY_MOVEMENTS = (
    "Provisión Trimestral",
    "Días Adicionales",
    "Intereses Prestaciones",
    "Anticipo",
    "Pago Intereses",
    "Pago Vacaciones",
    "Pago Utilidades",
    "Liquidación Final",
    "Ajuste Saldo Inicial",
)


def calculate_quarterly_guarantee(
    daily_integral_usd: Decimal | str | float,
    days: int = 15,
) -> Decimal:
    """LOTTT Art. 142(a): 15 días de último salario integral por trimestre."""
    daily = to_decimal(daily_integral_usd, "daily_integral_usd")
    if daily < ZERO:
        raise ValueError("El salario integral diario no puede ser negativo.")
    if int(days) <= 0:
        raise ValueError("Los días de garantía trimestral deben ser mayores a cero.")
    return quantize_money(daily * Decimal(int(days)))


def calculate_additional_seniority_days(
    completed_years: int,
    days_per_year: int = 2,
    max_days: int = 30,
) -> int:
    """LOTTT Art. 142(b): 2 días adicionales por año tras el 1er año, tope 30 días."""
    if completed_years <= 1:
        return 0
    return min((completed_years - 1) * int(days_per_year), int(max_days))


def calculate_additional_seniority_amount(
    daily_integral_usd: Decimal | str | float,
    completed_years: int,
    days_per_year: int = 2,
    max_days: int = 30,
) -> tuple[int, Decimal]:
    days = calculate_additional_seniority_days(completed_years, days_per_year, max_days)
    daily = to_decimal(daily_integral_usd, "daily_integral_usd")
    if daily < ZERO:
        raise ValueError("El salario integral diario no puede ser negativo.")
    return days, quantize_money(daily * Decimal(days))


def calculate_prestaciones_interest(
    net_guarantee_usd: Decimal | str | float,
    annual_rate_percent: Decimal | str | float,
    days_in_period: int = 30,
) -> Decimal:
    """Calcula intereses sobre el capital neto de garantía acumulada a tasa anual BCV."""
    capital = quantize_money(to_decimal(net_guarantee_usd, "net_guarantee_usd"))
    rate = to_decimal(annual_rate_percent, "annual_rate_percent")
    if capital <= ZERO or rate <= ZERO or int(days_in_period) <= 0:
        return ZERO
    return quantize_money(capital * (rate / Decimal("100")) * (Decimal(int(days_in_period)) / Decimal("360")))


def validate_prestaciones_advance(
    accumulated_guarantee_usd: Decimal | str | float,
    accumulated_advances_usd: Decimal | str | float,
    requested_advance_usd: Decimal | str | float,
    max_percent: Decimal | str | float = Decimal("75.00"),
) -> tuple[Decimal, Decimal]:
    """LOTTT Art. 144: valida que el anticipo no exceda el 75% de la garantía disponible.

    Retorna (garantía_neta_actual, máximo_anticipo_permitido).
    """
    guarantee = quantize_money(to_decimal(accumulated_guarantee_usd, "accumulated_guarantee_usd"))
    prev_advances = quantize_money(to_decimal(accumulated_advances_usd, "accumulated_advances_usd"))
    requested = quantize_money(to_decimal(requested_advance_usd, "requested_advance_usd"))
    pct = to_decimal(max_percent, "max_percent")

    if requested <= ZERO:
        raise ValueError("El monto del anticipo debe ser mayor a cero.")
    if pct <= ZERO or pct > Decimal("100"):
        raise ValueError("El porcentaje máximo de anticipo debe estar entre 0 y 100.")

    net_guarantee = quantize_money(max(ZERO, guarantee - prev_advances))
    max_allowed = quantize_money(net_guarantee * (pct / Decimal("100")))
    if requested > max_allowed:
        raise ValueError(
            f"El anticipo solicitado ({requested} USD) excede el máximo permitido "
            f"({pct}% de {net_guarantee} USD = {max_allowed} USD según LOTTT Art. 144)."
        )
    return net_guarantee, max_allowed


def derive_default_reference_period(
    movement_type: str,
    movement_date: date | str,
    completed_years: int = 0,
) -> str:
    """Deriva el período de referencia antiduplicados para provisiones periódicas LOTTT."""
    dt = parse_iso_date(movement_date)
    if movement_type == "Provisión Trimestral":
        quarter = (dt.month - 1) // 3 + 1
        return f"{dt.year:04d}-Q{quarter}"
    if movement_type == "Intereses Prestaciones":
        return f"{dt.year:04d}-{dt.month:02d}"
    if movement_type == "Días Adicionales":
        return f"AÑO-{int(completed_years)}"
    return ""


@dataclass(frozen=True)
class FinalSettlementResult:
    completed_years: int
    remaining_months: int
    remaining_days: int
    retroactive_years: int
    daily_base_usd: Decimal
    daily_integral_usd: Decimal
    accumulated_guarantee_usd: Decimal
    retroactive_prestaciones_usd: Decimal
    selected_regime: str  # "Garantía" | "Retroactividad"
    applicable_prestaciones_usd: Decimal
    termination_reason: str
    indemnification_usd: Decimal
    accumulated_interest_usd: Decimal
    fractional_vacation_usd: Decimal
    fractional_profit_sharing_usd: Decimal
    accumulated_advances_usd: Decimal
    gross_settlement_usd: Decimal
    net_settlement_usd: Decimal
    available_fund_cash_usd: Decimal
    funding_shortfall_usd: Decimal
    is_fully_funded: bool


def calculate_final_settlement(
    hire_date: date | str,
    termination_date: date | str,
    base_monthly_usd: Decimal | str | float,
    accumulated_guarantee_usd: Decimal | str | float,
    accumulated_interest_usd: Decimal | str | float,
    accumulated_advances_usd: Decimal | str | float,
    accumulated_vacation_provision_usd: Decimal | str | float = ZERO,
    accumulated_profit_sharing_provision_usd: Decimal | str | float = ZERO,
    monthly_integral_bonuses_usd: Decimal | str | float = ZERO,
    profit_sharing_days_override: int = 0,
    available_fund_cash_usd: Decimal | str | float = ZERO,
    params: LotttParams | None = None,
    termination_reason: str = "Renuncia",
) -> FinalSettlementResult:
    """Calcula la liquidación final LOTTT comparando garantía vs. retroactividad (Art. 142 c/d) e indemnización Art. 92."""
    reason = (termination_reason or "Renuncia").strip()
    if reason not in VALID_TERMINATION_REASONS:
        raise ValueError(
            f"Motivo de egreso inválido '{reason}'. Use: {', '.join(VALID_TERMINATION_REASONS)}."
        )

    cfg = params or LotttParams()
    years, rem_months, rem_days = compute_service_duration(hire_date, termination_date)
    retro_years = compute_retroactive_service_years(hire_date, termination_date)

    integral = compute_integral_daily_salary(
        base_monthly_usd=base_monthly_usd,
        completed_years=years,
        params=cfg,
        profit_sharing_days_override=profit_sharing_days_override,
        monthly_integral_bonuses_usd=monthly_integral_bonuses_usd,
    )

    guarantee = quantize_money(to_decimal(accumulated_guarantee_usd))
    interest = quantize_money(to_decimal(accumulated_interest_usd))
    advances = quantize_money(to_decimal(accumulated_advances_usd))
    vac_prov = quantize_money(to_decimal(accumulated_vacation_provision_usd))
    ps_prov = quantize_money(to_decimal(accumulated_profit_sharing_provision_usd))
    fund_cash = quantize_money(to_decimal(available_fund_cash_usd))

    retro_amount = quantize_money(
        Decimal(retro_years) * Decimal(cfg.retroactive_days_per_year) * integral.daily_integral_usd
    )

    if retro_amount > guarantee:
        selected_regime = "Retroactividad"
        applicable_prestaciones = retro_amount
    else:
        selected_regime = "Garantía"
        applicable_prestaciones = guarantee

    # LOTTT Art. 92: en despido injustificado corresponde indemnización equivalente al monto de prestaciones
    indemnification = applicable_prestaciones if reason == "Despido Injustificado" else ZERO

    # LOTTT Art. 195-196: vacaciones/utilidades fraccionadas al último salario diario (tomando el mayor frente a lo provisionado)
    calc_vac_frac = quantize_money(
        integral.daily_base_usd
        * Decimal(integral.vacation_days + integral.vacation_bonus_days)
        * (Decimal(rem_months) / Decimal("12"))
    )
    fractional_vacation = max(vac_prov, calc_vac_frac)

    calc_ps_frac = quantize_money(
        integral.daily_base_usd
        * Decimal(integral.profit_sharing_days)
        * (Decimal(rem_months) / Decimal("12"))
    )
    fractional_ps = max(ps_prov, calc_ps_frac)

    gross_total = quantize_money(
        applicable_prestaciones + indemnification + interest + fractional_vacation + fractional_ps
    )
    net_total = quantize_money(max(ZERO, gross_total - advances))
    shortfall = quantize_money(max(ZERO, net_total - fund_cash))

    return FinalSettlementResult(
        completed_years=years,
        remaining_months=rem_months,
        remaining_days=rem_days,
        retroactive_years=retro_years,
        daily_base_usd=integral.daily_base_usd,
        daily_integral_usd=integral.daily_integral_usd,
        accumulated_guarantee_usd=guarantee,
        retroactive_prestaciones_usd=retro_amount,
        selected_regime=selected_regime,
        applicable_prestaciones_usd=applicable_prestaciones,
        termination_reason=reason,
        indemnification_usd=indemnification,
        accumulated_interest_usd=interest,
        fractional_vacation_usd=fractional_vacation,
        fractional_profit_sharing_usd=fractional_ps,
        accumulated_advances_usd=advances,
        gross_settlement_usd=gross_total,
        net_settlement_usd=net_total,
        available_fund_cash_usd=fund_cash,
        funding_shortfall_usd=shortfall,
        is_fully_funded=(shortfall == ZERO),
    )
