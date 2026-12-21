from __future__ import annotations

import frappe
from frappe.model.document import Document

from condominium_management.services.money import quantize_money


class TreasuryAccount(Document):
    def validate(self) -> None:
        self.account_name = (self.account_name or "").strip()
        if not self.account_name:
            frappe.throw("El nombre de la cuenta de tesorería es obligatorio.")

        dup_name = frappe.db.get_value(
            "Treasury Account",
            {"account_name": self.account_name, "name": ["!=", self.name or ""]},
            "name",
        )
        if dup_name:
            frappe.throw(f"Ya existe una cuenta de tesorería con el nombre '{self.account_name}'.")
        if self.currency not in ("USD", "VES"):
            frappe.throw("La moneda de la cuenta debe ser USD o VES.")
        if not self.is_new():
            prev_currency = frappe.db.get_value("Treasury Account", self.name, "currency")
            if prev_currency and prev_currency != self.currency:
                frappe.throw("No se puede cambiar la moneda de una cuenta de tesorería ya creada.")
        self.current_balance = float(quantize_money(self.current_balance or 0))
