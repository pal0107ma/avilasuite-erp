"""Motor determinista de nómina venezolana (LOTTT) bimoneda USD/VES.

Sin dependencias de Frappe para permitir pruebas unitarias puras y auditoría exacta
con aritmética Decimal (ROUND_HALF_UP).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Mapping, Sequence

from condominium_management.services.money import (
    ZERO,
    quantize_money,
    quantize_rate,
    to_decimal,
    usd_to_ves,
    ves_to_usd,
)

RATE_4 = Decimal("0.0001")
VALID_FREQUENCIES = ("Quincenal", "Mensual")
VALID_CONCEPT_TYPES = ("Asignación", "Deducción", "Aporte Patronal")
VALID_CALC_MODES = ("Porcentaje del Salario Base", "Monto Fijo", "Días de Salario")
VALID_CURRENCIES = ("USD", "VES")

DEFAULT_VEN_CONCEPTS: tuple[dict, ...] = (
    {
        "concept_code": "SAL_BASE",
        "concept_name": "Salario Base",
        "concept_type": "Asignación",
        "calc_mode": "Monto Fijo",
        "default_currency": "USD",
        "default_rate_or_amount": 0,
        "affects_integral_salary": 1,
        "is_statutory": 1,
        "notes": "Salario base del período (calculado automáticamente desde la ficha del trabajador).",
    },
    {
        "concept_code": "CESTATICKET",
        "concept_name": "Cestaticket Socialista",
        "concept_type": "Asignación",
        "calc_mode": "Monto Fijo",
        "default_currency": "USD",
        "default_rate_or_amount": 40,
        "affects_integral_salary": 0,
        "is_statutory": 1,
        "notes": "Beneficio de alimentación no salarial (no incide en salario integral).",
    },
    {
        "concept_code": "BONO_CONDOMINIO",
        "concept_name": "Bono Especial de Condominio",
        "concept_type": "Asignación",
        "calc_mode": "Monto Fijo",
        "default_currency": "USD",
        "default_rate_or_amount": 0,
        "affects_integral_salary": 0,
        "is_statutory": 0,
        "notes": "Bonificación configurable por trabajador.",
    },
    {
        "concept_code": "IVSS_EMP",
        "concept_name": "Retención IVSS Trabajador (4%)",
        "concept_type": "Deducción",
        "calc_mode": "Porcentaje del Salario Base",
        "default_currency": "USD",
        "default_rate_or_amount": 4,
        "affects_integral_salary": 0,
        "is_statutory": 1,
        "notes": "Aporte laboral al Seguro Social Obligatorio.",
    },
    {
        "concept_code": "RPE_EMP",
        "concept_name": "Retención Régimen Prestacional de Empleo (0.5%)",
        "concept_type": "Deducción",
        "calc_mode": "Porcentaje del Salario Base",
        "default_currency": "USD",
        "default_rate_or_amount": 0.5,
        "affects_integral_salary": 0,
        "is_statutory": 1,
        "notes": "Retención laboral RPE / Paro Forzoso.",
    },
    {
        "concept_code": "FAOV_EMP",
        "concept_name": "Retención FAOV Trabajador (1%)",
        "concept_type": "Deducción",
        "calc_mode": "Porcentaje del Salario Base",
        "default_currency": "USD",
        "default_rate_or_amount": 1,
        "affects_integral_salary": 0,
        "is_statutory": 1,
        "notes": "Fondo de Ahorro Obligatorio para la Vivienda (trabajador).",
    },
    {
        "concept_code": "IVSS_PAT",
        "concept_name": "Aporte Patronal IVSS (9%)",
        "concept_type": "Aporte Patronal",
        "calc_mode": "Porcentaje del Salario Base",
        "default_currency": "USD",
        "default_rate_or_amount": 9,
        "affects_integral_salary": 0,
        "is_statutory": 1,
        "notes": "Aporte patronal IVSS (riesgo mínimo 9%, configurable hasta 11%).",
    },
    {
        "concept_code": "RPE_PAT",
        "concept_name": "Aporte Patronal RPE (2%)",
        "concept_type": "Aporte Patronal",
        "calc_mode": "Porcentaje del Salario Base",
        "default_currency": "USD",
        "default_rate_or_amount": 2,
        "affects_integral_salary": 0,
        "is_statutory": 1,
        "notes": "Aporte patronal Régimen Prestacional de Empleo.",
    },
    {
        "concept_code": "FAOV_PAT",
        "concept_name": "Aporte Patronal FAOV (2%)",
        "concept_type": "Aporte Patronal",
        "calc_mode": "Porcentaje del Salario Base",
        "default_currency": "USD",
        "default_rate_or_amount": 2,
        "affects_integral_salary": 0,
        "is_statutory": 1,
        "notes": "Aporte patronal Fondo de Ahorro Obligatorio para la Vivienda.",
    },
)


def parse_iso_date(value: date | str) -> date:
    if isinstance(value, date):
        return value
    cleaned = str(value or "").strip()[:10]
    if not cleaned:
        raise ValueError("La fecha es obligatoria.")
    return date.fromisoformat(cleaned)


def compute_service_duration(hire_date: date | str, as_of_date: date | str) -> tuple[int, int, int]:
    """Retorna (años_completos, meses_restantes, días_restantes) de antigüedad."""
    start = parse_iso_date(hire_date)
    end = parse_iso_date(as_of_date)
    if end < start:
        raise ValueError("La fecha de corte no puede ser anterior a la fecha de ingreso.")

    years = end.year - start.year
    if (end.month, end.day) < (start.month, start.day):
        years -= 1

    # Calcular meses restantes desde el último aniversario
    anniv_year = start.year + years
    # Manejar 29 de febrero
    try:
        anniv = date(anniv_year, start.month, start.day)
    except ValueError:
        anniv = date(anniv_year, 2, 28)

    months = (end.year - anniv.year) * 12 + (end.month - anniv.month)
    if end.day < anniv.day:
        months -= 1

    # Fecha tras sumar months completos desde anniv
    total_m = anniv.month - 1 + months
    m_year = anniv.year + total_m // 12
    m_month = total_m % 12 + 1
    # Ajustar día si el mes destino tiene menos días
    day_target = anniv.day
    while day_target >= 28:
        try:
            anchor = date(m_year, m_month, day_target)
            break
        except ValueError:
            day_target -= 1
    else:
        anchor = date(m_year, m_month, day_target)

    days = (end - anchor).days
    return years, months, days


def compute_completed_service_years(hire_date: date | str, as_of_date: date | str) -> int:
    years, _, _ = compute_service_duration(hire_date, as_of_date)
    return years


def compute_retroactive_service_years(hire_date: date | str, as_of_date: date | str) -> int:
    """LOTTT Art. 142(c): años completos + 1 si la fracción excede 6 meses."""
    years, months, days = compute_service_duration(hire_date, as_of_date)
    if months > 6 or (months == 6 and days > 0):
        return years + 1
    return years


def compute_vacation_days(
    completed_years: int,
    base_days: int = 15,
    extra_per_year: int = 1,
    max_extra: int = 15,
) -> int:
    """LOTTT Art. 190/192: 15 días base + 1 día adicional por año subsiguiente (tope +15)."""
    if completed_years <= 1:
        return int(base_days)
    extra = min((completed_years - 1) * int(extra_per_year), int(max_extra))
    return int(base_days) + extra


def quantize_daily(value: Decimal) -> Decimal:
    return value.quantize(RATE_4, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class LotttParams:
    vacation_base_days: int = 15
    vacation_extra_days_per_year: int = 1
    vacation_bonus_base_days: int = 15
    vacation_bonus_extra_per_year: int = 1
    profit_sharing_days: int = 30
    guarantee_days_per_quarter: int = 15
    additional_days_per_year: int = 2
    max_additional_days: int = 30
    retroactive_days_per_year: int = 30
    max_advance_percent: Decimal = Decimal("75.00")


@dataclass(frozen=True)
class IntegralSalaryBreakdown:
    daily_base_usd: Decimal
    daily_profit_sharing_aliquot_usd: Decimal
    daily_vacation_bonus_aliquot_usd: Decimal
    daily_integral_bonuses_usd: Decimal
    daily_integral_usd: Decimal
    vacation_days: int
    vacation_bonus_days: int
    profit_sharing_days: int


def compute_integral_daily_salary(
    base_monthly_usd: Decimal | str | float,
    completed_years: int,
    params: LotttParams | None = None,
    profit_sharing_days_override: int | None = None,
    monthly_integral_bonuses_usd: Decimal | str | float = ZERO,
) -> IntegralSalaryBreakdown:
    """Calcula el salario integral diario LOTTT (Art. 104)."""
    cfg = params or LotttParams()
    base_usd = to_decimal(base_monthly_usd, "base_monthly_usd")
    if base_usd < 0:
        raise ValueError("El salario base mensual no puede ser negativo.")
    bonuses_usd = to_decimal(monthly_integral_bonuses_usd, "monthly_integral_bonuses_usd")
    if bonuses_usd < 0:
        raise ValueError("Los bonos salariales no pueden ser negativos.")

    ps_days = int(profit_sharing_days_override) if profit_sharing_days_override and int(profit_sharing_days_override) > 0 else cfg.profit_sharing_days
    vac_days = compute_vacation_days(
        completed_years,
        base_days=cfg.vacation_base_days,
        extra_per_year=cfg.vacation_extra_days_per_year,
    )
    vac_bonus_days = compute_vacation_days(
        completed_years,
        base_days=cfg.vacation_bonus_base_days,
        extra_per_year=cfg.vacation_bonus_extra_per_year,
    )

    daily_base = base_usd / Decimal("30")
    daily_ps = daily_base * (Decimal(ps_days) / Decimal("360"))
    daily_vb = daily_base * (Decimal(vac_bonus_days) / Decimal("360"))
    daily_bonus = bonuses_usd / Decimal("30")
    daily_integral = daily_base + daily_ps + daily_vb + daily_bonus

    return IntegralSalaryBreakdown(
        daily_base_usd=quantize_daily(daily_base),
        daily_profit_sharing_aliquot_usd=quantize_daily(daily_ps),
        daily_vacation_bonus_aliquot_usd=quantize_daily(daily_vb),
        daily_integral_bonuses_usd=quantize_daily(daily_bonus),
        daily_integral_usd=quantize_daily(daily_integral),
        vacation_days=vac_days,
        vacation_bonus_days=vac_bonus_days,
        profit_sharing_days=ps_days,
    )


@dataclass(frozen=True)
class PayrollConceptInput:
    concept_code: str
    concept_name: str
    concept_type: str  # Asignación | Deducción | Aporte Patronal
    calc_mode: str  # Porcentaje del Salario Base | Monto Fijo | Días de Salario
    currency: str  # USD | VES
    rate_or_amount: Decimal
    affects_integral_salary: bool = False
    prorate_by_frequency: bool = True


@dataclass(frozen=True)
class WorkerPayrollInput:
    worker_code: str
    full_name: str
    position: str
    hire_date: str
    salary_currency: str
    base_salary_monthly: Decimal
    cestaticket_monthly_usd: Decimal = ZERO
    profit_sharing_days_override: int = 0
    concepts: tuple[PayrollConceptInput, ...] = ()


@dataclass(frozen=True)
class WorkerPeriodAdjustment:
    """Novedades puntuales de un trabajador para una corrida de nómina específica."""

    days_worked: Decimal | None = None
    overtime_hours: Decimal = ZERO
    holiday_days: Decimal = ZERO
    bonus_usd: Decimal = ZERO
    bonus_label: str = "Bono Puntual"
    deduction_usd: Decimal = ZERO
    deduction_label: str = "Descuento Puntual"


@dataclass(frozen=True)
class PayrollSlipItemResult:
    concept_code: str
    concept_name: str
    concept_type: str
    currency: str
    amount_original: Decimal
    amount_usd: Decimal
    amount_ves: Decimal
    affects_integral_salary: bool


@dataclass(frozen=True)
class PayrollSlipResult:
    worker_code: str
    full_name: str
    position: str
    completed_years: int
    daily_base_salary_usd: Decimal
    daily_integral_salary_usd: Decimal
    items: tuple[PayrollSlipItemResult, ...]
    gross_earnings_usd: Decimal
    total_deductions_usd: Decimal
    net_pay_usd: Decimal
    net_pay_ves: Decimal
    employer_contributions_usd: Decimal
    vacation_provision_usd: Decimal
    profit_sharing_provision_usd: Decimal
    total_provisions_usd: Decimal


@dataclass(frozen=True)
class PayrollRunResult:
    period_key: str
    pay_frequency: str
    exchange_rate_usd_ves: Decimal
    slips: tuple[PayrollSlipResult, ...]
    total_earnings_usd: Decimal
    total_deductions_usd: Decimal
    total_net_pay_usd: Decimal
    total_net_pay_ves: Decimal
    total_employer_contributions_usd: Decimal
    total_provisions_usd: Decimal
    total_condominium_cost_usd: Decimal


def _convert_pair(amount: Decimal, currency: str, rate: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    orig = quantize_money(amount)
    if currency == "USD":
        return orig, orig, usd_to_ves(orig, rate)
    if currency == "VES":
        return orig, ves_to_usd(orig, rate), orig
    raise ValueError(f"Moneda no soportada en concepto de nómina: {currency}")


def calculate_worker_payroll_slip(
    worker: WorkerPayrollInput,
    pay_frequency: str,
    as_of_date: date | str,
    exchange_rate_usd_ves: Decimal | str | float,
    params: LotttParams | None = None,
    adjustment: WorkerPeriodAdjustment | None = None,
) -> PayrollSlipResult:
    """Calcula un recibo de nómina completo para un trabajador (con soporte de novedades)."""
    if pay_frequency not in VALID_FREQUENCIES:
        raise ValueError(f"Frecuencia inválida '{pay_frequency}'. Use: {', '.join(VALID_FREQUENCIES)}.")

    rate = to_decimal(exchange_rate_usd_ves, "exchange_rate_usd_ves")
    if rate <= 0:
        raise ValueError("La tasa USD/VES debe ser mayor a cero.")
    rate = quantize_rate(rate)

    base_monthly_orig = to_decimal(worker.base_salary_monthly, "base_salary_monthly")
    if base_monthly_orig <= 0:
        raise ValueError(f"El trabajador {worker.worker_code} debe tener un salario base mayor a cero.")
    if worker.salary_currency not in VALID_CURRENCIES:
        raise ValueError(f"Moneda salarial inválida '{worker.salary_currency}' en {worker.worker_code}.")

    period_factor = Decimal("0.5") if pay_frequency == "Quincenal" else Decimal("1")
    expected_period_days = Decimal("15") if pay_frequency == "Quincenal" else Decimal("30")
    completed_years = compute_completed_service_years(worker.hire_date, as_of_date)

    # Prorrateo por días trabajados si el trabajador ingresó a mitad de período o tuvo ausencias
    work_ratio = Decimal("1")
    sal_base_label = "Salario Base"
    if adjustment and adjustment.days_worked is not None:
        dw = to_decimal(adjustment.days_worked, "days_worked")
        if dw < ZERO or dw > expected_period_days:
            raise ValueError(
                f"Los días trabajados ({dw}) para {worker.worker_code} deben estar entre 0 y {expected_period_days}."
            )
        work_ratio = dw / expected_period_days
        if dw != expected_period_days:
            sal_base_label = f"Salario Base ({dw:g}/{expected_period_days:g} días)"

    # Salario base mensual en USD y VES
    if worker.salary_currency == "USD":
        base_monthly_usd = quantize_money(base_monthly_orig)
        base_monthly_ves = usd_to_ves(base_monthly_usd, rate)
    else:
        base_monthly_ves = quantize_money(base_monthly_orig)
        base_monthly_usd = ves_to_usd(base_monthly_ves, rate)

    base_period_orig = quantize_money(base_monthly_orig * period_factor * work_ratio)
    base_orig, base_period_usd, base_period_ves = _convert_pair(
        base_period_orig, worker.salary_currency, rate
    )

    items: list[PayrollSlipItemResult] = [
        PayrollSlipItemResult(
            concept_code="SAL_BASE",
            concept_name=sal_base_label,
            concept_type="Asignación",
            currency=worker.salary_currency,
            amount_original=base_orig,
            amount_usd=base_period_usd,
            amount_ves=base_period_ves,
            affects_integral_salary=True,
        )
    ]

    explicit_codes = {c.concept_code.strip().upper() for c in worker.concepts}
    cestaticket_monthly = quantize_money(to_decimal(worker.cestaticket_monthly_usd))
    if cestaticket_monthly > ZERO and "CESTATICKET" not in explicit_codes:
        ct_period = quantize_money(cestaticket_monthly * period_factor)
        ct_orig, ct_usd, ct_ves = _convert_pair(ct_period, "USD", rate)
        items.append(
            PayrollSlipItemResult(
                concept_code="CESTATICKET",
                concept_name="Cestaticket Socialista",
                concept_type="Asignación",
                currency="USD",
                amount_original=ct_orig,
                amount_usd=ct_usd,
                amount_ves=ct_ves,
                affects_integral_salary=False,
            )
        )

    monthly_integral_bonuses_usd = ZERO
    daily_base_usd_exact = base_monthly_usd / Decimal("30")
    daily_base_ves_exact = base_monthly_ves / Decimal("30")

    for concept in worker.concepts:
        code = concept.concept_code.strip().upper()
        if code == "SAL_BASE":
            continue
        if concept.concept_type not in VALID_CONCEPT_TYPES:
            raise ValueError(f"Tipo de concepto inválido '{concept.concept_type}' en {code}.")
        if concept.calc_mode not in VALID_CALC_MODES:
            raise ValueError(f"Modo de cálculo inválido '{concept.calc_mode}' en {code}.")
        if concept.currency not in VALID_CURRENCIES:
            raise ValueError(f"Moneda inválida '{concept.currency}' en {code}.")

        val = to_decimal(concept.rate_or_amount, code)
        if val < 0:
            raise ValueError(f"El valor del concepto {code} no puede ser negativo.")
        if val == ZERO:
            continue

        if concept.calc_mode == "Porcentaje del Salario Base":
            base_in_cur = base_period_usd if concept.currency == "USD" else base_period_ves
            raw_amt = base_in_cur * (val / Decimal("100"))
        elif concept.calc_mode == "Monto Fijo":
            raw_amt = val * (period_factor if concept.prorate_by_frequency else Decimal("1"))
        else:  # Días de Salario
            daily_in_cur = daily_base_usd_exact if concept.currency == "USD" else daily_base_ves_exact
            raw_amt = daily_in_cur * val

        amt_orig, amt_usd, amt_ves = _convert_pair(raw_amt, concept.currency, rate)
        if amt_usd == ZERO:
            continue

        items.append(
            PayrollSlipItemResult(
                concept_code=code,
                concept_name=concept.concept_name.strip() or code,
                concept_type=concept.concept_type,
                currency=concept.currency,
                amount_original=amt_orig,
                amount_usd=amt_usd,
                amount_ves=amt_ves,
                affects_integral_salary=bool(concept.affects_integral_salary),
            )
        )
        if concept.concept_type == "Asignación" and concept.affects_integral_salary:
            monthly_equiv = amt_usd / period_factor
            monthly_integral_bonuses_usd = quantize_money(monthly_integral_bonuses_usd + monthly_equiv)

    # Novedades puntuales del período (horas extras Art. 118, feriados/domingos Art. 120, bono/descuento puntual)
    if adjustment:
        ot_hours = to_decimal(adjustment.overtime_hours or 0, "overtime_hours")
        if ot_hours < ZERO:
            raise ValueError(f"Las horas extras no pueden ser negativas ({worker.worker_code}).")
        if ot_hours > ZERO:
            ot_raw_usd = (daily_base_usd_exact / Decimal("8")) * Decimal("1.50") * ot_hours
            ot_orig, ot_usd, ot_ves = _convert_pair(ot_raw_usd, "USD", rate)
            if ot_usd > ZERO:
                items.append(
                    PayrollSlipItemResult(
                        concept_code="HORAS_EXTRAS",
                        concept_name=f"Horas Extras Diurnas (+50% · {ot_hours:g}h)",
                        concept_type="Asignación",
                        currency="USD",
                        amount_original=ot_orig,
                        amount_usd=ot_usd,
                        amount_ves=ot_ves,
                        affects_integral_salary=False,
                    )
                )

        hol_days = to_decimal(adjustment.holiday_days or 0, "holiday_days")
        if hol_days < ZERO:
            raise ValueError(f"Los días feriados trabajados no pueden ser negativos ({worker.worker_code}).")
        if hol_days > ZERO:
            hol_raw_usd = daily_base_usd_exact * Decimal("1.50") * hol_days
            hol_orig, hol_usd, hol_ves = _convert_pair(hol_raw_usd, "USD", rate)
            if hol_usd > ZERO:
                items.append(
                    PayrollSlipItemResult(
                        concept_code="FERIADO_TRAB",
                        concept_name=f"Feriado / Domingo Trabajado (+50% · {hol_days:g}d)",
                        concept_type="Asignación",
                        currency="USD",
                        amount_original=hol_orig,
                        amount_usd=hol_usd,
                        amount_ves=hol_ves,
                        affects_integral_salary=False,
                    )
                )

        bonus_usd = quantize_money(to_decimal(adjustment.bonus_usd or 0, "bonus_usd"))
        if bonus_usd < ZERO:
            raise ValueError(f"El bono puntual no puede ser negativo ({worker.worker_code}).")
        if bonus_usd > ZERO:
            b_orig, b_usd, b_ves = _convert_pair(bonus_usd, "USD", rate)
            items.append(
                PayrollSlipItemResult(
                    concept_code="BONO_PUNTUAL",
                    concept_name=(adjustment.bonus_label or "Bono Puntual").strip() or "Bono Puntual",
                    concept_type="Asignación",
                    currency="USD",
                    amount_original=b_orig,
                    amount_usd=b_usd,
                    amount_ves=b_ves,
                    affects_integral_salary=False,
                )
            )

        ded_usd = quantize_money(to_decimal(adjustment.deduction_usd or 0, "deduction_usd"))
        if ded_usd < ZERO:
            raise ValueError(f"El descuento puntual no puede ser negativo ({worker.worker_code}).")
        if ded_usd > ZERO:
            d_orig, d_usd, d_ves = _convert_pair(ded_usd, "USD", rate)
            items.append(
                PayrollSlipItemResult(
                    concept_code="DESC_PUNTUAL",
                    concept_name=(adjustment.deduction_label or "Descuento Puntual").strip() or "Descuento Puntual",
                    concept_type="Deducción",
                    currency="USD",
                    amount_original=d_orig,
                    amount_usd=d_usd,
                    amount_ves=d_ves,
                    affects_integral_salary=False,
                )
            )

    gross_earnings_usd = quantize_money(
        sum((i.amount_usd for i in items if i.concept_type == "Asignación"), ZERO)
    )
    total_deductions_usd = quantize_money(
        sum((i.amount_usd for i in items if i.concept_type == "Deducción"), ZERO)
    )
    employer_contributions_usd = quantize_money(
        sum((i.amount_usd for i in items if i.concept_type == "Aporte Patronal"), ZERO)
    )

    net_pay_usd = quantize_money(gross_earnings_usd - total_deductions_usd)
    if net_pay_usd < ZERO:
        raise ValueError(
            f"Las deducciones ({total_deductions_usd} USD) superan las asignaciones "
            f"({gross_earnings_usd} USD) para el trabajador {worker.worker_code}."
        )
    net_pay_ves = usd_to_ves(net_pay_usd, rate)

    integral = compute_integral_daily_salary(
        base_monthly_usd=base_monthly_usd,
        completed_years=completed_years,
        params=params,
        profit_sharing_days_override=worker.profit_sharing_days_override,
        monthly_integral_bonuses_usd=monthly_integral_bonuses_usd,
    )

    # Provisión mensual proporcional de vacaciones + bono vacacional y utilidades/aguinaldos
    vacation_provision_usd = quantize_money(
        (daily_base_usd_exact * Decimal(integral.vacation_days + integral.vacation_bonus_days) / Decimal("12"))
        * period_factor
    )
    profit_sharing_provision_usd = quantize_money(
        (daily_base_usd_exact * Decimal(integral.profit_sharing_days) / Decimal("12")) * period_factor
    )
    total_provisions_usd = quantize_money(vacation_provision_usd + profit_sharing_provision_usd)

    return PayrollSlipResult(
        worker_code=worker.worker_code,
        full_name=worker.full_name,
        position=worker.position,
        completed_years=completed_years,
        daily_base_salary_usd=integral.daily_base_usd,
        daily_integral_salary_usd=integral.daily_integral_usd,
        items=tuple(items),
        gross_earnings_usd=gross_earnings_usd,
        total_deductions_usd=total_deductions_usd,
        net_pay_usd=net_pay_usd,
        net_pay_ves=net_pay_ves,
        employer_contributions_usd=employer_contributions_usd,
        vacation_provision_usd=vacation_provision_usd,
        profit_sharing_provision_usd=profit_sharing_provision_usd,
        total_provisions_usd=total_provisions_usd,
    )


def calculate_payroll_run(
    period_key: str,
    pay_frequency: str,
    as_of_date: date | str,
    exchange_rate_usd_ves: Decimal | str | float,
    workers: Sequence[WorkerPayrollInput],
    params: LotttParams | None = None,
    include_employer_contributions_in_expense: bool = True,
    include_provisions_in_expense: bool = False,
    adjustments_by_worker: Mapping[str, WorkerPeriodAdjustment] | None = None,
) -> PayrollRunResult:
    """Ejecuta el cálculo completo de una corrida de nómina para todos los trabajadores."""
    if not workers:
        raise ValueError("Debe haber al menos un trabajador activo para calcular la nómina.")

    rate = quantize_rate(to_decimal(exchange_rate_usd_ves, "exchange_rate_usd_ves"))
    adj_map = adjustments_by_worker or {}
    slips = tuple(
        calculate_worker_payroll_slip(
            worker=w,
            pay_frequency=pay_frequency,
            as_of_date=as_of_date,
            exchange_rate_usd_ves=rate,
            params=params,
            adjustment=adj_map.get(w.worker_code),
        )
        for w in workers
    )

    total_earnings = quantize_money(sum((s.gross_earnings_usd for s in slips), ZERO))
    total_deductions = quantize_money(sum((s.total_deductions_usd for s in slips), ZERO))
    total_net_usd = quantize_money(sum((s.net_pay_usd for s in slips), ZERO))
    total_net_ves = quantize_money(sum((s.net_pay_ves for s in slips), ZERO))
    total_employer = quantize_money(sum((s.employer_contributions_usd for s in slips), ZERO))
    total_provisions = quantize_money(sum((s.total_provisions_usd for s in slips), ZERO))

    total_cost = total_earnings
    if include_employer_contributions_in_expense:
        total_cost = quantize_money(total_cost + total_employer)
    if include_provisions_in_expense:
        total_cost = quantize_money(total_cost + total_provisions)

    return PayrollRunResult(
        period_key=period_key,
        pay_frequency=pay_frequency,
        exchange_rate_usd_ves=rate,
        slips=slips,
        total_earnings_usd=total_earnings,
        total_deductions_usd=total_deductions,
        total_net_pay_usd=total_net_usd,
        total_net_pay_ves=total_net_ves,
        total_employer_contributions_usd=total_employer,
        total_provisions_usd=total_provisions,
        total_condominium_cost_usd=total_cost,
    )
