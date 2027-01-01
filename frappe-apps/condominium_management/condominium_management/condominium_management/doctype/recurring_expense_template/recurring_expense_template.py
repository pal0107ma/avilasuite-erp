from __future__ import annotations

import frappe
from frappe.model.document import Document

from condominium_management.services.money import ZERO, quantize_money, to_decimal

VALID_ALLOCATION_BASES = {
    "Alícuota",
    "Partes Iguales",
    "Por Torre (Alícuota)",
    "Por Torre (Partes Iguales)",
}


class RecurringExpenseTemplate(Document):
    def validate(self) -> None:
        self.template_name = (self.template_name or "").strip()
        if not self.template_name:
            frappe.throw("El nombre de la plantilla es obligatorio.")
        self.supplier_name = (self.supplier_name or "").strip()
        if not self.supplier_name:
            frappe.throw("El proveedor de la plantilla es obligatorio.")
        self.category = (self.category or "").strip() or "Servicios"
        self.description = (self.description or "").strip()
        if not self.description:
            frappe.throw("La descripción de la plantilla es obligatoria.")

        amt = quantize_money(to_decimal(self.default_amount or 0, "default_amount"))
        if amt <= ZERO:
            frappe.throw("El monto referencial debe ser mayor a cero.")
        self.default_amount = float(amt)

        day = int(self.default_day_of_month or 1)
        if day < 1 or day > 28:
            frappe.throw("El día del mes sugerido debe estar entre 1 y 28.")
        self.default_day_of_month = day

        if self.expense_type == "Exclusivo":
            if not self.target_unit:
                frappe.throw("Las plantillas de gasto Exclusivo requieren una unidad destino.")
            self.allocation_basis = "Alícuota"
            self.target_tower = ""
            self.apply_reserve_fund = 0
        else:
            self.target_unit = None
            basis = (self.allocation_basis or "Alícuota").strip()
            if basis not in VALID_ALLOCATION_BASES:
                frappe.throw(f"Criterio de prorrateo no soportado: {basis}")
            self.allocation_basis = basis
            if basis.startswith("Por Torre"):
                self.target_tower = (self.target_tower or "").strip()
                if not self.target_tower:
                    frappe.throw("Debes indicar la Torre / Bloque objetivo para prorrateo Por Torre.")
            else:
                self.target_tower = ""

        if int(self.charge_to_fund or 0):
            if not self.fund:
                frappe.throw("Debes seleccionar un Fondo cuando la plantilla tiene cargo a fondo.")
        else:
            self.exclude_from_settlement = 0

        if self.default_payment_mode == "Pagado" and not self.default_treasury_account:
            frappe.throw("Si la condición sugerida es 'Pagado', selecciona una cuenta de tesorería.")
