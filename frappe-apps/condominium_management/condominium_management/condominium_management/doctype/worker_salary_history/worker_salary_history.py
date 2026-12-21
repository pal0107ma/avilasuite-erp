from __future__ import annotations

import frappe
from frappe.model.document import Document

from condominium_management.condominium_management.doctype.exchange_rate_snapshot.exchange_rate_snapshot import (
    get_latest_exchange_rate,
)
from condominium_management.services.money import (
    quantize_money,
    quantize_rate,
    to_decimal,
    ves_to_usd,
)


class WorkerSalaryHistory(Document):
    def validate(self) -> None:
        new_sal = to_decimal(self.new_salary_monthly, "new_salary_monthly")
        if new_sal <= 0:
            frappe.throw("El nuevo salario mensual debe ser mayor a cero.")
        self.new_salary_monthly = float(quantize_money(new_sal))
        self.previous_salary_monthly = float(quantize_money(self.previous_salary_monthly or 0))

        if self.salary_currency == "USD":
            self.new_salary_usd = self.new_salary_monthly
            if self.exchange_rate_usd_ves:
                self.exchange_rate_usd_ves = float(quantize_rate(self.exchange_rate_usd_ves))
        elif self.salary_currency == "VES":
            rate_val = self.exchange_rate_usd_ves
            if not rate_val:
                latest = get_latest_exchange_rate(self.effective_date)
                if latest:
                    rate_val = latest["rate"]
            if rate_val and to_decimal(rate_val) > 0:
                rate = quantize_rate(to_decimal(rate_val))
                self.exchange_rate_usd_ves = float(rate)
                self.new_salary_usd = float(ves_to_usd(new_sal, rate))
            else:
                self.new_salary_usd = 0
        else:
            frappe.throw(f"Moneda salarial no soportada: {self.salary_currency}")
