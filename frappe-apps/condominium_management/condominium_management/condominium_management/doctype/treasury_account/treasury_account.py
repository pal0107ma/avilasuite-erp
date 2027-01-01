from __future__ import annotations

import re
from typing import Any

import frappe
from frappe.model.document import Document

from condominium_management.services.money import ZERO, quantize_money, to_decimal

PUBLIC_OWNER_PAYMENT_ACCOUNT_TYPES = frozenset({"Banco", "Billetera Digital"})
CUSTODIAN_ELIGIBLE_ACCOUNT_TYPES = frozenset({"Custodia Terceros", "Caja"})


def default_accepts_owner_payments_for_type(account_type: str | None) -> int:
    return 1 if (account_type or "").strip() in PUBLIC_OWNER_PAYMENT_ACCOUNT_TYPES else 0


def check_treasury_account_locks(account_id: str) -> dict[str, Any]:
    """Evalúa restricciones de edición/cierre de una Treasury Account según historial y reportes."""
    if not account_id or not frappe.db.exists("Treasury Account", account_id):
        return {
            "movement_count": 0,
            "pending_reports_count": 0,
            "can_change_fund": True,
            "can_change_custodian": True,
            "can_close": True,
            "close_block_reason": None,
        }

    acc = frappe.db.get_value(
        "Treasury Account",
        account_id,
        ["current_balance", "currency"],
        as_dict=True,
    ) or {}
    bal = quantize_money(to_decimal(acc.get("current_balance") or 0))
    cur = str(acc.get("currency") or "USD")

    src_count = int(
        frappe.db.count("Treasury Movement", {"docstatus": 1, "source_account": account_id}) or 0
    )
    dst_count = int(
        frappe.db.count("Treasury Movement", {"docstatus": 1, "destination_account": account_id}) or 0
    )
    movement_count = src_count + dst_count

    pending_reports_count = int(
        frappe.db.count(
            "Owner Payment Report",
            {"treasury_account": account_id, "status": "Pendiente"},
        )
        or 0
    )

    has_history_or_balance = movement_count > 0 or bal != ZERO
    close_reason: str | None = None
    if bal != ZERO:
        close_reason = f"Deja el saldo en 0.00 {cur} antes de cerrar esta cuenta (saldo actual: {bal:.2f} {cur})."
    elif pending_reports_count > 0:
        close_reason = (
            f"Hay {pending_reports_count} reporte(s) de pago pendientes asociados a esta cuenta; "
            "apruébalos o recházalos antes de cerrarla."
        )

    return {
        "movement_count": movement_count,
        "pending_reports_count": pending_reports_count,
        "can_change_fund": not has_history_or_balance,
        "can_change_custodian": not has_history_or_balance,
        "can_close": close_reason is None,
        "close_block_reason": close_reason,
    }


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

        prev_row: dict[str, Any] = {}
        locks: dict[str, Any] | None = None
        if not self.is_new():
            prev_row = (
                frappe.db.get_value(
                    "Treasury Account",
                    self.name,
                    ["currency", "fund", "custodian_owner", "status", "current_balance"],
                    as_dict=True,
                )
                or {}
            )
            if prev_row.get("currency") and prev_row["currency"] != self.currency:
                frappe.throw("No se puede cambiar la moneda de una cuenta de tesorería ya creada.")

            locks = check_treasury_account_locks(self.name)
            prev_fund = (prev_row.get("fund") or "").strip()
            next_fund = (self.fund or "").strip()
            if prev_fund != next_fund and not locks["can_change_fund"]:
                frappe.throw(
                    "No se puede cambiar el fondo vinculado de una cuenta que ya tiene saldo o movimientos "
                    "para evitar descuadres en el efectivo de los fondos."
                )

            prev_cust = (prev_row.get("custodian_owner") or "").strip()
            next_cust = (self.get("custodian_owner") or "").strip()
            if prev_cust != next_cust and not locks["can_change_custodian"]:
                frappe.throw(
                    "No se puede cambiar el propietario custodio de una cuenta con saldo o movimientos. "
                    "Usa la acción 'Relevo de Custodio' para traspasar el saldo y cerrar esta cuenta conservando la auditoría."
                )

            if self.status == "Inactiva" and prev_row.get("status") != "Inactiva" and not locks["can_close"]:
                frappe.throw(locks["close_block_reason"] or "Esta cuenta no puede inactivarse aún.")

        self.bank_name = (self.bank_name or "").strip()
        raw_bank_code = re.sub(r"\D+", "", str(self.get("bank_code") or ""))
        if raw_bank_code and len(raw_bank_code) != 4:
            frappe.throw("El código de banco debe tener exactamente 4 dígitos (ej. 0134).")
        self.bank_code = raw_bank_code

        self.account_number = (self.account_number or "").strip()
        self.holder_name = (self.holder_name or "").strip()
        self.holder_document = (self.get("holder_document") or "").strip().upper()
        self.pago_movil_phone = (self.get("pago_movil_phone") or "").strip()
        self.payment_instructions = (self.get("payment_instructions") or "").strip()

        raw_custodian = (self.get("custodian_owner") or "").strip()
        if raw_custodian:
            if self.account_type not in CUSTODIAN_ELIGIBLE_ACCOUNT_TYPES:
                frappe.throw(
                    "Solo las cuentas de tipo 'Custodia Terceros' o 'Caja' pueden asignarse a un propietario custodio."
                )
            owner_row = frappe.db.get_value(
                "Condominium Owner",
                raw_custodian,
                ["name", "full_name", "cedula", "status"],
                as_dict=True,
            )
            if not owner_row:
                frappe.throw(f"No se encontró el propietario custodio '{raw_custodian}'.")
            prev_custodian = (prev_row.get("custodian_owner") or "").strip() if not self.is_new() else ""
            if (self.is_new() or prev_custodian != raw_custodian) and owner_row.get("status") != "Activo":
                frappe.throw(
                    f"El propietario '{owner_row.get('full_name') or raw_custodian}' no está activo para ser asignado como custodio."
                )
            self.custodian_owner = owner_row["name"]
            if not self.holder_name:
                self.holder_name = str(owner_row.get("full_name") or "").strip()
            if not self.holder_document:
                self.holder_document = str(owner_row.get("cedula") or "").strip().upper()
            # Regla de privacidad: las cuentas en custodia de un propietario nunca se muestran como cuentas de pago a otros vecinos
            self.accepts_owner_payments = 0
        else:
            self.custodian_owner = None
            raw_accepts = self.get("accepts_owner_payments")
            if raw_accepts is None or raw_accepts == "":
                self.accepts_owner_payments = default_accepts_owner_payments_for_type(self.account_type)
            else:
                self.accepts_owner_payments = 1 if raw_accepts in (1, "1", True, "true", "True") else 0

        self.current_balance = float(quantize_money(self.current_balance or 0))

    def after_insert(self) -> None:
        from condominium_management.services.erpnext_accounting import ensure_treasury_account_gl

        self.erpnext_account = ensure_treasury_account_gl(self.name)
