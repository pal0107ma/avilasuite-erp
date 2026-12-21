from __future__ import annotations

import frappe
from frappe.model.document import Document

from condominium_management.services.exchange_rate_sync import validate_bcv_api_url
from condominium_management.services.money import normalize_rif, to_decimal
from condominium_management.services.payroll import LotttParams
from condominium_management.services.validators import normalize_email


def get_lottt_params_from_settings(settings=None) -> LotttParams:
    doc = settings or frappe.get_single("Condominium Settings")
    return LotttParams(
        vacation_base_days=int(doc.get("lottt_vacation_base_days") or 15),
        vacation_extra_days_per_year=int(doc.get("lottt_vacation_extra_days_per_year") or 1),
        vacation_bonus_base_days=int(doc.get("lottt_vacation_bonus_base_days") or 15),
        vacation_bonus_extra_per_year=int(doc.get("lottt_vacation_bonus_extra_per_year") or 1),
        profit_sharing_days=int(doc.get("lottt_profit_sharing_days") or 30),
        guarantee_days_per_quarter=int(doc.get("lottt_guarantee_days_per_quarter") or 15),
        additional_days_per_year=int(doc.get("lottt_additional_days_per_year") or 2),
        retroactive_days_per_year=int(doc.get("lottt_retroactive_days_per_year") or 30),
        max_advance_percent=to_decimal(doc.get("lottt_max_advance_percent") or 75),
    )


class CondominiumSettings(Document):
    def validate(self) -> None:
        if self.rif:
            try:
                self.rif = normalize_rif(self.rif)
            except ValueError as exc:
                frappe.throw(str(exc))

        if self.email_sender:
            try:
                self.email_sender = normalize_email(self.email_sender, required=False)
            except ValueError as exc:
                frappe.throw(str(exc))

        self.base_currency = "USD"
        if not self.secondary_currency:
            self.secondary_currency = "VES"

        reserve_pct = to_decimal(self.reserve_fund_percent, "reserve_fund_percent")
        if reserve_pct < 0 or reserve_pct > 100:
            frappe.throw("El porcentaje de aporte al fondo de reserva debe estar entre 0 y 100.")

        if self.cutoff_day is not None and not (1 <= int(self.cutoff_day) <= 28):
            frappe.throw("El día de corte mensual debe estar entre 1 y 28.")

        if self.due_days is not None and int(self.due_days) < 0:
            frappe.throw("Los días de vencimiento no pueden ser negativos.")

        tolerance = to_decimal(self.aliquot_tolerance, "aliquot_tolerance")
        if tolerance < 0 or tolerance > 1:
            frappe.throw("La tolerancia de suma de alícuotas debe estar entre 0 y 1%.")

        max_adv = to_decimal(self.get("lottt_max_advance_percent") or 75)
        if max_adv <= 0 or max_adv > 100:
            frappe.throw("El % máximo de anticipo de prestaciones debe estar entre 1 y 100.")

        if self.get("bcv_rate_api_url"):
            try:
                self.bcv_rate_api_url = validate_bcv_api_url(self.bcv_rate_api_url)
            except ValueError as exc:
                frappe.throw(str(exc))
