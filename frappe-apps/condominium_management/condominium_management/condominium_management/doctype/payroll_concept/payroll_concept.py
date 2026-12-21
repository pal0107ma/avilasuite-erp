from __future__ import annotations

import frappe
from frappe.model.document import Document

from condominium_management.services.money import to_decimal
from condominium_management.services.payroll import DEFAULT_VEN_CONCEPTS


class PayrollConcept(Document):
    def validate(self) -> None:
        self.concept_code = (self.concept_code or "").strip().upper()
        if not self.concept_code:
            frappe.throw("El código de concepto es obligatorio.")
        self.concept_name = (self.concept_name or "").strip()
        if not self.concept_name:
            frappe.throw("El nombre del concepto es obligatorio.")
        val = to_decimal(self.default_rate_or_amount or 0, "default_rate_or_amount")
        if val < 0:
            frappe.throw("El valor por defecto del concepto no puede ser negativo.")
        if self.concept_type != "Asignación":
            self.affects_integral_salary = 0


def seed_default_venezuelan_concepts() -> dict[str, list[str]]:
    """Crea de forma idempotente el catálogo base venezolano (LOTTT/IVSS/RPE/FAOV)."""
    created: list[str] = []
    existing: list[str] = []
    for item in DEFAULT_VEN_CONCEPTS:
        code = item["concept_code"]
        if frappe.db.exists("Payroll Concept", code):
            existing.append(code)
            continue
        doc = frappe.get_doc({"doctype": "Payroll Concept", **item, "is_active": 1})
        doc.insert()
        created.append(code)
    return {"created": created, "existing": existing}
