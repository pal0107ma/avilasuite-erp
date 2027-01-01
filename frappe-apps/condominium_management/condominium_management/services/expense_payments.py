"""Motor puro (sin Frappe) para abonos multimoneda (USD/VES) y cuotas diferidas de gastos."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Iterable, Sequence

from condominium_management.services.aliquot import hamilton_allocate
from condominium_management.services.money import (
    MONEY_QUANT,
    ZERO,
    quantize_money,
    quantize_rate,
    to_decimal,
    usd_to_ves,
    validate_period_key,
    ves_to_usd,
)

ROUNDING_TOLERANCE_USD = Decimal("0.01")
MIN_DEFERRED_INSTALLMENTS = 2
MAX_DEFERRED_INSTALLMENTS = 36


@dataclass(frozen=True)
class DisbursementCalculation:
    source_amount: Decimal
    source_currency: str
    exchange_rate: Decimal | None
    applied_usd: Decimal
    bank_usd: Decimal = ZERO
    fx_gain_loss_usd: Decimal = ZERO


@dataclass(frozen=True)
class ExpensePaymentSummary:
    total_usd: Decimal
    paid_usd: Decimal
    outstanding_usd: Decimal
    payment_status: str


@dataclass(frozen=True)
class DeferredInstallmentItem:
    installment_number: int
    installment_total: int
    period_key: str
    amount_usd: Decimal


def advance_period_key(start_period_key: str, months_offset: int) -> str:
    """Devuelve el periodo YYYY-MM desplazado `months_offset` meses desde `start_period_key`."""
    year, month = validate_period_key(start_period_key)
    total_months = (year * 12 + (month - 1)) + int(months_offset)
    if total_months < 0:
        raise ValueError("El periodo resultante es inválido.")
    target_year, target_month_zero = divmod(total_months, 12)
    return f"{target_year:04d}-{target_month_zero + 1:02d}"


def build_deferred_installment_schedule(
    *,
    total_usd: Decimal | int | float | str,
    start_period_key: str,
    installment_count: int,
) -> tuple[DeferredInstallmentItem, ...]:
    """Divide un monto USD en `installment_count` cuotas consecutivas exactas al centavo (Hamilton)."""
    count = int(installment_count)
    if count < MIN_DEFERRED_INSTALLMENTS or count > MAX_DEFERRED_INSTALLMENTS:
        raise ValueError(
            f"La cantidad de cuotas diferidas debe estar entre {MIN_DEFERRED_INSTALLMENTS} y {MAX_DEFERRED_INSTALLMENTS}."
        )
    total = quantize_money(to_decimal(total_usd, "total_usd"))
    if total <= ZERO:
        raise ValueError("El monto total en USD para diferir debe ser mayor a cero.")

    periods = [advance_period_key(start_period_key, idx) for idx in range(count)]
    weights = [(period, Decimal("1")) for period in periods]
    alloc = hamilton_allocate(total, weights, quant=MONEY_QUANT)

    items = tuple(
        DeferredInstallmentItem(
            installment_number=idx + 1,
            installment_total=count,
            period_key=period,
            amount_usd=alloc[period],
        )
        for idx, period in enumerate(periods)
    )
    if quantize_money(sum((i.amount_usd for i in items), ZERO)) != total:
        raise RuntimeError("Inconsistencia interna al distribuir cuotas diferidas.")
    return items


def validate_deferred_installments(
    *,
    total_usd: Decimal | int | float | str,
    rows: Sequence[dict[str, Any]],
) -> tuple[DeferredInstallmentItem, ...]:
    """Valida una lista personalizada de cuotas diferidas garantizando suma exacta y periodos únicos."""
    count = len(rows)
    if count < MIN_DEFERRED_INSTALLMENTS or count > MAX_DEFERRED_INSTALLMENTS:
        raise ValueError(
            f"El cronograma diferido debe contener entre {MIN_DEFERRED_INSTALLMENTS} y {MAX_DEFERRED_INSTALLMENTS} cuotas."
        )
    total = quantize_money(to_decimal(total_usd, "total_usd"))
    if total <= ZERO:
        raise ValueError("El monto total del gasto en USD debe ser mayor a cero.")

    seen_periods: set[str] = set()
    normalized: list[DeferredInstallmentItem] = []
    running_sum = ZERO

    for idx, row in enumerate(rows):
        period = str(row.get("period_key") or "").strip()
        validate_period_key(period)
        if period in seen_periods:
            raise ValueError(f"El periodo '{period}' está repetido en el cronograma de cuotas diferidas.")
        seen_periods.add(period)

        amt = quantize_money(to_decimal(row.get("amount_usd") or 0, f"installments[{idx}].amount_usd"))
        if amt <= ZERO:
            raise ValueError(f"La cuota #{idx + 1} ({period}) debe tener un monto USD mayor a cero.")
        running_sum = quantize_money(running_sum + amt)
        normalized.append(
            DeferredInstallmentItem(
                installment_number=idx + 1,
                installment_total=count,
                period_key=period,
                amount_usd=amt,
            )
        )

    if running_sum != total:
        raise ValueError(
            f"La suma de las cuotas diferidas ({running_sum} USD) debe coincidir exactamente con el total del gasto ({total} USD)."
        )

    return tuple(normalized)


def compute_disbursement_usd(
    *,
    amount: Decimal | int | float | str | None,
    account_currency: str,
    exchange_rate: Decimal | int | float | str | None,
    outstanding_usd: Decimal | int | float | str,
    settle_in_ves_full: bool = False,
) -> DisbursementCalculation:
    """Valida y calcula un abono (USD o VES) contra el saldo pendiente en USD de una factura.

    Cuando `settle_in_ves_full=True` (solo facturas pactadas en VES pagadas desde cuentas VES),
    liquida el 100% del saldo pendiente en USD (`applied_usd = pending`) y registra el diferencial
    cambiario realizado (`fx_gain_loss_usd = pending - bank_usd`).
    """
    currency = (account_currency or "").strip().upper()
    if currency not in {"USD", "VES"}:
        raise ValueError(f"Moneda de cuenta no soportada para desembolsos: {account_currency!r}.")

    pending = quantize_money(to_decimal(outstanding_usd, "outstanding_usd"))
    if pending <= ZERO:
        raise ValueError("El gasto ya se encuentra pagado en su totalidad.")

    rate_dec: Decimal | None = None
    if exchange_rate is not None and exchange_rate != "" and to_decimal(exchange_rate, "exchange_rate") > 0:
        rate_dec = quantize_rate(to_decimal(exchange_rate, "exchange_rate"))

    if currency == "VES" and (rate_dec is None or rate_dec <= 0):
        raise ValueError(
            "Los abonos desde cuentas en VES requieren una tasa USD/VES válida (registra una tasa BCV o ingrésala manualmente)."
        )

    if settle_in_ves_full:
        if currency != "VES":
            raise ValueError("La liquidación con diferencial cambiario solo aplica a pagos desde cuentas en VES.")
        if amount is None or amount == "":
            raise ValueError("Indica el monto exacto en Bolívares (VES) pactado para saldar la factura.")
        pay_amount = quantize_money(to_decimal(amount, "amount"))
        if pay_amount <= ZERO:
            raise ValueError("El monto en VES debe ser mayor a cero.")
        assert rate_dec is not None
        bank_usd = ves_to_usd(pay_amount, rate_dec)
        if bank_usd <= ZERO:
            raise ValueError("El equivalente en USD del monto en VES debe ser mayor a cero.")
        fx_diff = quantize_money(pending - bank_usd)
        return DisbursementCalculation(
            source_amount=pay_amount,
            source_currency=currency,
            exchange_rate=rate_dec,
            applied_usd=pending,
            bank_usd=bank_usd,
            fx_gain_loss_usd=fx_diff,
        )

    if amount is None or amount == "":
        if currency == "USD":
            pay_amount = pending
            applied_usd = pending
        else:
            assert rate_dec is not None
            pay_amount = usd_to_ves(pending, rate_dec)
            applied_usd = pending
        return DisbursementCalculation(
            source_amount=pay_amount,
            source_currency=currency,
            exchange_rate=rate_dec,
            applied_usd=applied_usd,
            bank_usd=applied_usd,
            fx_gain_loss_usd=ZERO,
        )

    pay_amount = quantize_money(to_decimal(amount, "amount"))
    if pay_amount <= ZERO:
        raise ValueError("El monto del abono debe ser mayor a cero.")

    if currency == "USD":
        applied_usd = pay_amount
    else:
        assert rate_dec is not None
        applied_usd = ves_to_usd(pay_amount, rate_dec)

    if applied_usd <= ZERO:
        raise ValueError("El monto equivalente en USD del abono debe ser mayor a cero.")

    excess = quantize_money(applied_usd - pending)
    if excess > ROUNDING_TOLERANCE_USD:
        raise ValueError(
            f"El abono ({applied_usd} USD) excede el saldo pendiente de la factura ({pending} USD)."
        )
    if excess > ZERO:
        # Ajuste de <= 0.01 USD por redondeo VES <-> USD al saldar el monto restante
        applied_usd = pending

    return DisbursementCalculation(
        source_amount=pay_amount,
        source_currency=currency,
        exchange_rate=rate_dec,
        applied_usd=applied_usd,
        bank_usd=applied_usd,
        fx_gain_loss_usd=ZERO,
    )


def compute_expense_payment_summary(
    total_usd: Decimal | int | float | str,
    active_disbursements_usd: Iterable[Decimal | int | float | str],
) -> ExpensePaymentSummary:
    """Recalcula el acumulado pagado, pendiente y estado ('Por Pagar', 'Parcial', 'Pagado')."""
    total = quantize_money(to_decimal(total_usd, "total_usd"))
    paid_raw = sum((quantize_money(to_decimal(v)) for v in active_disbursements_usd), ZERO)
    paid = min(total, max(ZERO, quantize_money(paid_raw)))
    outstanding = quantize_money(max(ZERO, total - paid))

    if outstanding == ZERO and total > ZERO:
        status = "Pagado"
    elif paid > ZERO:
        status = "Parcial"
    else:
        status = "Por Pagar"

    return ExpensePaymentSummary(
        total_usd=total,
        paid_usd=paid,
        outstanding_usd=outstanding,
        payment_status=status,
    )
