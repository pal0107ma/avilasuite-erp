from __future__ import annotations

from decimal import Decimal
import json

import frappe
from frappe.model.document import Document
from frappe.utils import nowdate

from condominium_management.condominium_management.doctype.condominium_payroll_run.condominium_payroll_run import (
    get_worker_monthly_integral_bonuses_usd,
    resolve_payroll_fund,
)
from condominium_management.condominium_management.doctype.condominium_settings.condominium_settings import (
    get_lottt_params_from_settings,
)
from condominium_management.condominium_management.doctype.exchange_rate_snapshot.exchange_rate_snapshot import (
    get_latest_exchange_rate,
)
from condominium_management.services.erpnext_accounting import (
    assert_accounting_period_open,
    cancel_linked_journal_entry,
    post_labor_liability_journal_entry,
)
from condominium_management.services.labor_liability import (
    calculate_additional_seniority_amount,
    calculate_final_settlement,
    calculate_prestaciones_interest,
    calculate_quarterly_guarantee,
    derive_default_reference_period,
    validate_prestaciones_advance,
)
from condominium_management.services.money import (
    ZERO,
    quantize_money,
    quantize_rate,
    to_decimal,
    usd_to_ves,
    ves_to_usd,
)
from condominium_management.services.payroll import (
    compute_completed_service_years,
    compute_integral_daily_salary,
)


def _get_fund_cash_usd(fund_name: str | None, rate: Decimal | None) -> Decimal:
    if not fund_name:
        return ZERO
    vals = frappe.db.get_value(
        "Condominium Fund",
        fund_name,
        ["available_cash_usd", "available_cash_ves"],
        as_dict=True,
    )
    if not vals:
        return ZERO
    usd = quantize_money(to_decimal(vals["available_cash_usd"]))
    ves = quantize_money(to_decimal(vals["available_cash_ves"]))
    if ves > ZERO and rate and rate > ZERO:
        return quantize_money(usd + ves_to_usd(ves, rate))
    return usd


def _adjust_fund_accounting(fund_name: str | None, delta_usd: Decimal) -> None:
    if not fund_name or delta_usd == ZERO:
        return
    prev = to_decimal(frappe.db.get_value("Condominium Fund", fund_name, "accounting_balance_usd"))
    frappe.db.set_value(
        "Condominium Fund",
        fund_name,
        "accounting_balance_usd",
        float(quantize_money(prev + delta_usd)),
    )


class LaborLiabilityMovement(Document):
    def _resolve_rate(self) -> Decimal | None:
        if self.exchange_rate_usd_ves and to_decimal(self.exchange_rate_usd_ves) > ZERO:
            return quantize_rate(to_decimal(self.exchange_rate_usd_ves))
        latest = get_latest_exchange_rate(str(self.movement_date or nowdate()))
        if latest:
            return quantize_rate(to_decimal(latest["rate"]))
        return None

    def validate(self) -> None:
        assert_accounting_period_open(self.movement_date, f"el movimiento laboral {self.name or ''}".strip())
        if not self.worker:
            frappe.throw("Debe indicar el trabajador.")
        worker = frappe.get_doc("Condominium Worker", self.worker)
        if worker.status == "Liquidado" and self.docstatus == 0:
            frappe.throw(f"El trabajador {worker.name} ya se encuentra liquidado.")

        settings = frappe.get_single("Condominium Settings")
        params = get_lottt_params_from_settings(settings)
        if not self.fund:
            self.fund = resolve_payroll_fund(settings)

        rate = self._resolve_rate()
        if rate:
            self.exchange_rate_usd_ves = float(rate)

        base_monthly_usd = worker.get_base_monthly_usd(
            exchange_rate_usd_ves=rate, as_of_date=str(self.movement_date)
        )
        monthly_integral_bonuses_usd = get_worker_monthly_integral_bonuses_usd(worker, rate)
        completed_years = compute_completed_service_years(worker.hire_date, self.movement_date)
        integral = compute_integral_daily_salary(
            base_monthly_usd=base_monthly_usd,
            completed_years=completed_years,
            params=params,
            profit_sharing_days_override=int(worker.profit_sharing_days_override or 0),
            monthly_integral_bonuses_usd=monthly_integral_bonuses_usd,
        )
        self.daily_integral_salary_usd = float(integral.daily_integral_usd)

        mtype = self.movement_type
        # Período de referencia antiduplicados para provisiones periódicas
        if mtype in ("Provisión Trimestral", "Días Adicionales", "Intereses Prestaciones"):
            ref_period = (getattr(self, "reference_period", None) or "").strip().upper()
            if not ref_period:
                ref_period = derive_default_reference_period(mtype, self.movement_date, completed_years)
            self.reference_period = ref_period
            if ref_period:
                dup = frappe.db.get_value(
                    "Labor Liability Movement",
                    {
                        "worker": self.worker,
                        "movement_type": mtype,
                        "reference_period": ref_period,
                        "docstatus": 1,
                        "name": ["!=", self.name or ""],
                    },
                    "name",
                )
                if dup:
                    frappe.throw(
                        f"Ya existe un movimiento '{mtype}' para {worker.full_name} en el período "
                        f"'{ref_period}' ({dup})."
                    )
        if mtype == "Provisión Trimestral":
            days = int(self.days_applied or params.guarantee_days_per_quarter)
            self.days_applied = days
            if not self.amount_usd or to_decimal(self.amount_usd) <= ZERO:
                self.amount_usd = float(calculate_quarterly_guarantee(integral.daily_integral_usd, days))
            else:
                self.amount_usd = float(quantize_money(self.amount_usd))

        elif mtype == "Días Adicionales":
            calc_days, calc_amt = calculate_additional_seniority_amount(
                integral.daily_integral_usd,
                completed_years,
                days_per_year=params.additional_days_per_year,
                max_days=params.max_additional_days,
            )
            if not self.days_applied:
                self.days_applied = calc_days
            if int(self.days_applied) <= 0:
                frappe.throw(
                    f"El trabajador {worker.name} aún no acumula días adicionales por antigüedad ({completed_years} año(s))."
                )
            if not self.amount_usd or to_decimal(self.amount_usd) <= ZERO:
                self.amount_usd = float(
                    quantize_money(integral.daily_integral_usd * Decimal(int(self.days_applied)))
                )
            else:
                self.amount_usd = float(quantize_money(self.amount_usd))

        elif mtype == "Intereses Prestaciones":
            days = int(self.days_applied or 30)
            self.days_applied = days
            ann_rate = to_decimal(
                self.annual_interest_rate or settings.get("lottt_annual_interest_rate") or 0
            )
            self.annual_interest_rate = float(quantize_rate(ann_rate))
            net_guar = quantize_money(
                max(
                    ZERO,
                    to_decimal(worker.accumulated_guarantee_usd)
                    - to_decimal(worker.accumulated_advances_usd),
                )
            )
            if not self.amount_usd or to_decimal(self.amount_usd) <= ZERO:
                amt = calculate_prestaciones_interest(net_guar, ann_rate, days)
                if amt <= ZERO:
                    frappe.throw(
                        "El interés calculado es 0.00 USD (verifica garantía neta acumulada y tasa anual BCV)."
                    )
                self.amount_usd = float(amt)
            else:
                self.amount_usd = float(quantize_money(self.amount_usd))

        elif mtype == "Anticipo":
            try:
                validate_prestaciones_advance(
                    accumulated_guarantee_usd=worker.accumulated_guarantee_usd,
                    accumulated_advances_usd=worker.accumulated_advances_usd,
                    requested_advance_usd=self.amount_usd,
                    max_percent=params.max_advance_percent,
                )
            except ValueError as exc:
                frappe.throw(str(exc))
            self.amount_usd = float(quantize_money(self.amount_usd))

        elif mtype in ("Pago Intereses", "Pago Vacaciones", "Pago Utilidades"):
            amt = quantize_money(to_decimal(self.amount_usd))
            if amt <= ZERO:
                frappe.throw("El monto a pagar debe ser mayor a cero.")
            field_map = {
                "Pago Intereses": ("accumulated_interest_usd", "intereses acumulados"),
                "Pago Vacaciones": ("accumulated_vacation_provision_usd", "provisión de vacaciones"),
                "Pago Utilidades": ("accumulated_profit_sharing_provision_usd", "provisión de utilidades"),
            }
            w_field, label = field_map[mtype]
            avail = quantize_money(to_decimal(getattr(worker, w_field) or 0))
            if amt > avail:
                frappe.throw(f"El monto ({amt} USD) supera el saldo disponible de {label} ({avail} USD).")
            self.amount_usd = float(amt)

        elif mtype == "Liquidación Final":
            fund_cash = _get_fund_cash_usd(self.fund, rate)
            reason = (getattr(self, "termination_reason", None) or "Renuncia").strip() or "Renuncia"
            res = calculate_final_settlement(
                hire_date=worker.hire_date,
                termination_date=self.movement_date,
                base_monthly_usd=base_monthly_usd,
                accumulated_guarantee_usd=worker.accumulated_guarantee_usd,
                accumulated_interest_usd=worker.accumulated_interest_usd,
                accumulated_advances_usd=worker.accumulated_advances_usd,
                accumulated_vacation_provision_usd=worker.accumulated_vacation_provision_usd,
                accumulated_profit_sharing_provision_usd=worker.accumulated_profit_sharing_provision_usd,
                monthly_integral_bonuses_usd=monthly_integral_bonuses_usd,
                profit_sharing_days_override=int(worker.profit_sharing_days_override or 0),
                available_fund_cash_usd=fund_cash,
                params=params,
                termination_reason=reason,
            )
            self.termination_reason = res.termination_reason
            self.retroactive_prestaciones_usd = float(res.retroactive_prestaciones_usd)
            self.selected_regime = res.selected_regime
            self.applicable_prestaciones_usd = float(res.applicable_prestaciones_usd)
            self.indemnification_usd = float(res.indemnification_usd)
            self.fractional_vacation_usd = float(res.fractional_vacation_usd)
            self.fractional_profit_sharing_usd = float(res.fractional_profit_sharing_usd)
            self.amount_usd = float(res.net_settlement_usd)
            self.available_fund_cash_usd = float(res.available_fund_cash_usd)
            self.funding_shortfall_usd = float(res.funding_shortfall_usd)

        elif mtype == "Ajuste Saldo Inicial":
            g = quantize_money(to_decimal(self.guarantee_delta_usd or 0))
            i = quantize_money(to_decimal(self.interest_delta_usd or 0))
            a = quantize_money(to_decimal(self.advances_delta_usd or 0))
            v = quantize_money(to_decimal(self.vacation_delta_usd or 0))
            p = quantize_money(to_decimal(self.profit_sharing_delta_usd or 0))
            if min(g, i, a, v, p) < ZERO:
                frappe.throw("Los saldos iniciales de pasivo laboral no pueden ser negativos.")
            net_init = quantize_money(max(ZERO, g + i + v + p - a))
            self.amount_usd = float(net_init)

    def before_submit(self) -> None:
        if self.movement_type == "Liquidación Final":
            shortfall = quantize_money(to_decimal(self.funding_shortfall_usd or 0))
            if shortfall > ZERO and not int(self.allow_underfunded_settlement or 0):
                frappe.throw(
                    f"Fondos insuficientes para liquidar a {self.worker}: "
                    f"neto requerido {quantize_money(self.amount_usd)} USD, "
                    f"efectivo en fondo {quantize_money(self.available_fund_cash_usd)} USD "
                    f"(brecha: {shortfall} USD). Fondea el fondo de prestaciones o autoriza "
                    f"explícitamente allow_underfunded_settlement=1."
                )

    def on_submit(self) -> None:
        worker = frappe.get_doc("Condominium Worker", self.worker)
        amt = quantize_money(to_decimal(self.amount_usd))
        mtype = self.movement_type

        if mtype in ("Provisión Trimestral", "Días Adicionales"):
            new_g = quantize_money(to_decimal(worker.accumulated_guarantee_usd) + amt)
            frappe.db.set_value("Condominium Worker", worker.name, "accumulated_guarantee_usd", float(new_g))
            _adjust_fund_accounting(self.fund, amt)

        elif mtype == "Intereses Prestaciones":
            new_i = quantize_money(to_decimal(worker.accumulated_interest_usd) + amt)
            frappe.db.set_value("Condominium Worker", worker.name, "accumulated_interest_usd", float(new_i))
            _adjust_fund_accounting(self.fund, amt)

        elif mtype == "Anticipo":
            new_a = quantize_money(to_decimal(worker.accumulated_advances_usd) + amt)
            frappe.db.set_value("Condominium Worker", worker.name, "accumulated_advances_usd", float(new_a))
            _adjust_fund_accounting(self.fund, -amt)

        elif mtype == "Pago Intereses":
            new_i = quantize_money(max(ZERO, to_decimal(worker.accumulated_interest_usd) - amt))
            frappe.db.set_value("Condominium Worker", worker.name, "accumulated_interest_usd", float(new_i))
            _adjust_fund_accounting(self.fund, -amt)

        elif mtype == "Pago Vacaciones":
            new_v = quantize_money(max(ZERO, to_decimal(worker.accumulated_vacation_provision_usd) - amt))
            frappe.db.set_value(
                "Condominium Worker", worker.name, "accumulated_vacation_provision_usd", float(new_v)
            )
            _adjust_fund_accounting(self.fund, -amt)

        elif mtype == "Pago Utilidades":
            new_p = quantize_money(
                max(ZERO, to_decimal(worker.accumulated_profit_sharing_provision_usd) - amt)
            )
            frappe.db.set_value(
                "Condominium Worker", worker.name, "accumulated_profit_sharing_provision_usd", float(new_p)
            )
            _adjust_fund_accounting(self.fund, -amt)

        elif mtype == "Ajuste Saldo Inicial":
            g = quantize_money(to_decimal(self.guarantee_delta_usd or 0))
            i = quantize_money(to_decimal(self.interest_delta_usd or 0))
            a = quantize_money(to_decimal(self.advances_delta_usd or 0))
            v = quantize_money(to_decimal(self.vacation_delta_usd or 0))
            p = quantize_money(to_decimal(self.profit_sharing_delta_usd or 0))
            frappe.db.set_value(
                "Condominium Worker",
                worker.name,
                {
                    "accumulated_guarantee_usd": float(quantize_money(to_decimal(worker.accumulated_guarantee_usd) + g)),
                    "accumulated_interest_usd": float(quantize_money(to_decimal(worker.accumulated_interest_usd) + i)),
                    "accumulated_advances_usd": float(quantize_money(to_decimal(worker.accumulated_advances_usd) + a)),
                    "accumulated_vacation_provision_usd": float(
                        quantize_money(to_decimal(worker.accumulated_vacation_provision_usd) + v)
                    ),
                    "accumulated_profit_sharing_provision_usd": float(
                        quantize_money(to_decimal(worker.accumulated_profit_sharing_provision_usd) + p)
                    ),
                },
            )
            _adjust_fund_accounting(self.fund, quantize_money(g + i + v + p - a))

        elif mtype == "Liquidación Final":
            snap = {
                "prev_status": worker.status,
                "prev_termination_date": str(worker.termination_date) if worker.termination_date else None,
                "accumulated_guarantee_usd": str(quantize_money(worker.accumulated_guarantee_usd)),
                "accumulated_interest_usd": str(quantize_money(worker.accumulated_interest_usd)),
                "accumulated_advances_usd": str(quantize_money(worker.accumulated_advances_usd)),
                "accumulated_vacation_provision_usd": str(quantize_money(worker.accumulated_vacation_provision_usd)),
                "accumulated_profit_sharing_provision_usd": str(
                    quantize_money(worker.accumulated_profit_sharing_provision_usd)
                ),
            }
            frappe.db.set_value("Labor Liability Movement", self.name, "snapshot_json", json.dumps(snap))
            self.snapshot_json = json.dumps(snap)

            prev_net_provisioned = quantize_money(
                to_decimal(worker.accumulated_guarantee_usd)
                + to_decimal(worker.accumulated_interest_usd)
                + to_decimal(worker.accumulated_vacation_provision_usd)
                + to_decimal(worker.accumulated_profit_sharing_provision_usd)
                - to_decimal(worker.accumulated_advances_usd)
            )
            frappe.db.set_value(
                "Condominium Worker",
                worker.name,
                {
                    "status": "Liquidado",
                    "termination_date": self.movement_date,
                    "accumulated_guarantee_usd": 0.0,
                    "accumulated_interest_usd": 0.0,
                    "accumulated_advances_usd": 0.0,
                    "accumulated_vacation_provision_usd": 0.0,
                    "accumulated_profit_sharing_provision_usd": 0.0,
                },
            )
            _adjust_fund_accounting(self.fund, -prev_net_provisioned)

        if self.treasury_account and mtype in (
            "Anticipo",
            "Pago Intereses",
            "Pago Vacaciones",
            "Pago Utilidades",
            "Liquidación Final",
        ):
            self.register_disbursement(
                treasury_account=self.treasury_account,
                movement_date=str(self.movement_date),
                reference_number=self.reference_number,
            )

        post_labor_liability_journal_entry(self)

    def register_disbursement(
        self,
        treasury_account: str | None = None,
        movement_date: str | None = None,
        reference_number: str | None = None,
    ) -> Document:
        if self.docstatus != 1:
            frappe.throw("El movimiento laboral debe estar sometido antes de desembolsar.")
        if self.treasury_movement:
            tm_status = frappe.db.get_value("Treasury Movement", self.treasury_movement, "docstatus")
            if tm_status == 1:
                frappe.throw(f"El movimiento {self.name} ya tiene un desembolso ({self.treasury_movement}).")

        acc_name = treasury_account or self.treasury_account
        if not acc_name:
            frappe.throw("Debe indicar la cuenta de tesorería para desembolsar.")
        acc = frappe.db.get_value("Treasury Account", acc_name, ["currency", "status"], as_dict=True)
        if not acc or acc["status"] != "Activa":
            frappe.throw(f"La cuenta '{acc_name}' no existe o está inactiva.")

        amt_usd = quantize_money(to_decimal(self.amount_usd))
        rate = self._resolve_rate()
        if acc["currency"] == "USD":
            src_amt = amt_usd
        else:
            if not rate or rate <= ZERO:
                frappe.throw("Se requiere tasa USD/VES para desembolsar en VES.")
            src_amt = usd_to_ves(amt_usd, rate)

        tm = frappe.get_doc(
            {
                "doctype": "Treasury Movement",
                "movement_date": movement_date or self.movement_date or nowdate(),
                "movement_type": "Egreso",
                "source_account": acc_name,
                "source_amount": float(src_amt),
                "exchange_rate": float(rate) if rate else 0,
                "fund": self.fund or None,
                "reference_doctype": "Labor Liability Movement",
                "reference_name": self.name,
                "reference_number": reference_number or self.reference_number or "",
                "notes": f"{self.movement_type} trabajador {self.worker} ({self.name})",
            }
        )
        tm.insert()
        tm.submit()
        frappe.db.set_value(
            "Labor Liability Movement",
            self.name,
            {"treasury_account": acc_name, "treasury_movement": tm.name},
        )
        self.treasury_account = acc_name
        self.treasury_movement = tm.name
        return tm

    def before_cancel(self) -> None:
        assert_accounting_period_open(self.movement_date, f"el movimiento laboral {self.name}")
        if self.treasury_movement:
            tm_status = frappe.db.get_value("Treasury Movement", self.treasury_movement, "docstatus")
            if tm_status == 1:
                frappe.throw(
                    f"Cancela primero el movimiento de tesorería {self.treasury_movement} antes de cancelar {self.name}."
                )

    def on_cancel(self) -> None:
        worker = frappe.get_doc("Condominium Worker", self.worker)
        amt = quantize_money(to_decimal(self.amount_usd))
        mtype = self.movement_type

        if mtype in ("Provisión Trimestral", "Días Adicionales"):
            frappe.db.set_value(
                "Condominium Worker",
                worker.name,
                "accumulated_guarantee_usd",
                float(quantize_money(max(ZERO, to_decimal(worker.accumulated_guarantee_usd) - amt))),
            )
            _adjust_fund_accounting(self.fund, -amt)

        elif mtype == "Intereses Prestaciones":
            frappe.db.set_value(
                "Condominium Worker",
                worker.name,
                "accumulated_interest_usd",
                float(quantize_money(max(ZERO, to_decimal(worker.accumulated_interest_usd) - amt))),
            )
            _adjust_fund_accounting(self.fund, -amt)

        elif mtype == "Anticipo":
            frappe.db.set_value(
                "Condominium Worker",
                worker.name,
                "accumulated_advances_usd",
                float(quantize_money(max(ZERO, to_decimal(worker.accumulated_advances_usd) - amt))),
            )
            _adjust_fund_accounting(self.fund, amt)

        elif mtype == "Pago Intereses":
            frappe.db.set_value(
                "Condominium Worker",
                worker.name,
                "accumulated_interest_usd",
                float(quantize_money(to_decimal(worker.accumulated_interest_usd) + amt)),
            )
            _adjust_fund_accounting(self.fund, amt)

        elif mtype == "Pago Vacaciones":
            frappe.db.set_value(
                "Condominium Worker",
                worker.name,
                "accumulated_vacation_provision_usd",
                float(quantize_money(to_decimal(worker.accumulated_vacation_provision_usd) + amt)),
            )
            _adjust_fund_accounting(self.fund, amt)

        elif mtype == "Pago Utilidades":
            frappe.db.set_value(
                "Condominium Worker",
                worker.name,
                "accumulated_profit_sharing_provision_usd",
                float(quantize_money(to_decimal(worker.accumulated_profit_sharing_provision_usd) + amt)),
            )
            _adjust_fund_accounting(self.fund, amt)

        elif mtype == "Ajuste Saldo Inicial":
            g = quantize_money(to_decimal(self.guarantee_delta_usd or 0))
            i = quantize_money(to_decimal(self.interest_delta_usd or 0))
            a = quantize_money(to_decimal(self.advances_delta_usd or 0))
            v = quantize_money(to_decimal(self.vacation_delta_usd or 0))
            p = quantize_money(to_decimal(self.profit_sharing_delta_usd or 0))
            frappe.db.set_value(
                "Condominium Worker",
                worker.name,
                {
                    "accumulated_guarantee_usd": float(quantize_money(max(ZERO, to_decimal(worker.accumulated_guarantee_usd) - g))),
                    "accumulated_interest_usd": float(quantize_money(max(ZERO, to_decimal(worker.accumulated_interest_usd) - i))),
                    "accumulated_advances_usd": float(quantize_money(max(ZERO, to_decimal(worker.accumulated_advances_usd) - a))),
                    "accumulated_vacation_provision_usd": float(
                        quantize_money(max(ZERO, to_decimal(worker.accumulated_vacation_provision_usd) - v))
                    ),
                    "accumulated_profit_sharing_provision_usd": float(
                        quantize_money(max(ZERO, to_decimal(worker.accumulated_profit_sharing_provision_usd) - p))
                    ),
                },
            )
            _adjust_fund_accounting(self.fund, -quantize_money(g + i + v + p - a))

        elif mtype == "Liquidación Final" and self.snapshot_json:
            snap = json.loads(self.snapshot_json)
            g = to_decimal(snap["accumulated_guarantee_usd"])
            i = to_decimal(snap["accumulated_interest_usd"])
            a = to_decimal(snap["accumulated_advances_usd"])
            v = to_decimal(snap["accumulated_vacation_provision_usd"])
            p = to_decimal(snap["accumulated_profit_sharing_provision_usd"])
            frappe.db.set_value(
                "Condominium Worker",
                worker.name,
                {
                    "status": snap["prev_status"],
                    "termination_date": snap["prev_termination_date"],
                    "accumulated_guarantee_usd": float(g),
                    "accumulated_interest_usd": float(i),
                    "accumulated_advances_usd": float(a),
                    "accumulated_vacation_provision_usd": float(v),
                    "accumulated_profit_sharing_provision_usd": float(p),
                },
            )
            _adjust_fund_accounting(self.fund, quantize_money(g + i + v + p - a))

        cancel_linked_journal_entry("Labor Liability Movement", self.name, self.erpnext_journal_entry)
