from __future__ import annotations

import frappe
from frappe.model.document import Document

from condominium_management.services.money import ZERO, quantize_money, to_decimal


def check_fund_accounting_editable(fund_id: str) -> dict[str, object]:
    """Determina si el saldo contable inicial del fondo aún puede editarse (sin historial operativo)."""
    if not fund_id or not frappe.db.exists("Condominium Fund", fund_id):
        return {"editable": False, "reason": "El fondo no existe."}

    fund_row = frappe.db.get_value(
        "Condominium Fund",
        fund_id,
        ["is_default_reserve", "available_cash_usd", "available_cash_ves"],
        as_dict=True,
    )
    if not fund_row:
        return {"editable": False, "reason": "El fondo no existe."}

    if to_decimal(fund_row.get("available_cash_usd") or 0) != ZERO or to_decimal(
        fund_row.get("available_cash_ves") or 0
    ) != ZERO:
        return {
            "editable": False,
            "reason": "El fondo ya registra efectivo disponible en cuentas vinculadas.",
        }

    linked_accounts = frappe.get_all("Treasury Account", filters={"fund": fund_id}, pluck="name")
    if linked_accounts:
        tm_acc_count = frappe.db.count(
            "Treasury Movement",
            {"docstatus": 1, "source_account": ["in", linked_accounts]},
        ) + frappe.db.count(
            "Treasury Movement",
            {"docstatus": 1, "destination_account": ["in", linked_accounts]},
        )
        if tm_acc_count > 0:
            return {
                "editable": False,
                "reason": "El fondo ya posee movimientos de tesorería en cuentas vinculadas.",
            }

    if frappe.db.count("Treasury Movement", {"fund": fund_id, "docstatus": 1}) > 0:
        return {
            "editable": False,
            "reason": "El fondo ya posee movimientos de tesorería registrados.",
        }

    if frappe.db.count("Condominium Expense", {"fund": fund_id, "docstatus": 1}) > 0:
        return {
            "editable": False,
            "reason": "El fondo ya posee gastos asociados.",
        }

    if frappe.db.count("Labor Liability Movement", {"fund": fund_id, "docstatus": 1}) > 0:
        return {
            "editable": False,
            "reason": "El fondo ya posee movimientos de pasivo laboral LOTTT.",
        }

    if int(fund_row.get("is_default_reserve") or 0) and frappe.db.count(
        "Monthly Settlement", {"docstatus": 1}
    ) > 0:
        return {
            "editable": False,
            "reason": "El fondo de reserva ya recibió aportes de cierres mensuales emitidos.",
        }

    return {"editable": True, "reason": None}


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

        acc_bal = quantize_money(self.accounting_balance_usd or 0)
        if acc_bal < ZERO:
            frappe.throw("La obligación contable del fondo (USD) no puede ser negativa.")
        self.accounting_balance_usd = float(acc_bal)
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

    def after_insert(self) -> None:
        from condominium_management.services.erpnext_accounting import ensure_fund_gl_account

        self.erpnext_account = ensure_fund_gl_account(self.name)
