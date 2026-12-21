from __future__ import annotations

import frappe
from frappe.model.document import Document

from condominium_management.services.money import quantize_money


class OwnershipHistory(Document):
    def validate(self) -> None:
        if not self.is_new():
            frappe.throw("Los registros de Ownership History son inmutables tras su creación.")
        self.cutoff_balance_usd = float(quantize_money(self.cutoff_balance_usd or 0))
        self.cutoff_balance_ves = float(quantize_money(self.cutoff_balance_ves or 0))
        self.cutoff_credit_usd = float(quantize_money(self.cutoff_credit_usd or 0))
        if not self.debt_responsibility:
            self.debt_responsibility = "Unidad (Ley de Propiedad Horizontal)"
