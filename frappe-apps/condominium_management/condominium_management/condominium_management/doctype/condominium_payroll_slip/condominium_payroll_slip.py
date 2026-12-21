from __future__ import annotations

import frappe
from frappe.model.document import Document

from condominium_management.services.money import quantize_money


class CondominiumPayrollSlip(Document):
    def validate(self) -> None:
        self.gross_earnings_usd = float(quantize_money(self.gross_earnings_usd or 0))
        self.total_deductions_usd = float(quantize_money(self.total_deductions_usd or 0))
        self.net_pay_usd = float(quantize_money(self.net_pay_usd or 0))
        self.net_pay_ves = float(quantize_money(self.net_pay_ves or 0))
        self.paid_usd = float(quantize_money(self.paid_usd or 0))
        self.outstanding_usd = float(quantize_money(self.outstanding_usd if self.outstanding_usd is not None else self.net_pay_usd))

    def on_cancel(self) -> None:
        frappe.db.set_value("Condominium Payroll Slip", self.name, "payment_status", "Anulado")
