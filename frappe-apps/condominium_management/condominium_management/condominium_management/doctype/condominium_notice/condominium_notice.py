from __future__ import annotations

import frappe
from frappe.model.document import Document

from condominium_management.services.money import quantize_money


class CondominiumNotice(Document):
    def validate(self) -> None:
        if not int(self.is_opening_balance or 0) and not self.settlement:
            frappe.throw("Todo aviso ordinario debe estar asociado a un Monthly Settlement.")
        self.total_usd = float(quantize_money(self.total_usd or 0))
        self.total_ves = float(quantize_money(self.total_ves or 0))
        self.outstanding_usd = float(quantize_money(self.outstanding_usd or 0))

    def on_cancel(self) -> None:
        frappe.db.set_value("Condominium Notice", self.name, "status", "Anulado")
