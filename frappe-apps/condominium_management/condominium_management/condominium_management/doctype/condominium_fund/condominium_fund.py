from __future__ import annotations

import frappe
from frappe.model.document import Document

from condominium_management.services.money import quantize_money


class CondominiumFund(Document):
    def validate(self) -> None:
        self.fund_name = (self.fund_name or "").strip()
        if not self.fund_name:
            frappe.throw("El nombre del fondo es obligatorio.")

        dup_name = frappe.db.get_value(
            "Condominium Fund",
            {"fund_name": self.fund_name, "name": ["!=", self.name or ""]},
            "name",
        )
        if dup_name:
            frappe.throw(f"Ya existe un fondo registrado con el nombre '{self.fund_name}'.")

        self.accounting_balance_usd = float(quantize_money(self.accounting_balance_usd or 0))
        self.available_cash_usd = float(quantize_money(self.available_cash_usd or 0))
        self.available_cash_ves = float(quantize_money(self.available_cash_ves or 0))

        if self.is_default_reserve:
            if self.fund_type != "Reserva":
                frappe.throw("Solo un fondo de tipo 'Reserva' puede ser el fondo de reserva por defecto.")
            existing = frappe.db.get_value(
                "Condominium Fund",
                {"is_default_reserve": 1, "name": ["!=", self.name]},
                "name",
            )
            if existing:
                frappe.throw(
                    f"Ya existe un Fondo de Reserva por defecto activo: {existing}. Desactívalo primero."
                )
