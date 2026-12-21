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
    validate_period_key,
    ves_to_usd,
)


class CondominiumExpense(Document):
    def validate(self) -> None:
        try:
            validate_period_key(self.period_key)
        except ValueError as exc:
            frappe.throw(str(exc))

        self.period_key = self.period_key.strip()
        self.supplier_name = (self.supplier_name or "").strip()
        if not self.supplier_name and self.supplier:
            self.supplier_name = self.supplier
        if not self.supplier_name:
            frappe.throw("El nombre del proveedor es obligatorio.")

        if self.expense_type == "Exclusivo":
            if not self.target_unit:
                frappe.throw("Los gastos de tipo 'Exclusivo' requieren seleccionar una unidad.")
        else:
            self.target_unit = None

        original_amt = to_decimal(self.original_amount, "original_amount")
        if original_amt <= 0:
            frappe.throw("El monto original del gasto debe ser mayor a cero.")
        self.original_amount = float(quantize_money(original_amt))

        if self.original_currency == "USD":
            self.amount_usd = float(quantize_money(original_amt))
            if self.exchange_rate:
                rate = to_decimal(self.exchange_rate, "exchange_rate")
                if rate <= 0:
                    frappe.throw("La tasa de cambio debe ser mayor a cero.")
                self.exchange_rate = float(quantize_rate(rate))
        elif self.original_currency == "VES":
            rate_val = self.exchange_rate
            if not rate_val:
                latest = get_latest_exchange_rate(self.expense_date)
                if latest:
                    rate_val = latest["rate"]
            if not rate_val:
                frappe.throw(
                    "Los gastos en VES requieren una tasa USD/VES (ingresa una o registra un Exchange Rate Snapshot)."
                )
            rate = to_decimal(rate_val, "exchange_rate")
            if rate <= 0:
                frappe.throw("La tasa de cambio USD/VES debe ser mayor a cero.")
            self.exchange_rate = float(quantize_rate(rate))
            self.amount_usd = float(ves_to_usd(original_amt, rate))
        else:
            frappe.throw(f"Moneda original no soportada: {self.original_currency}")

        self._check_duplicate_invoice()

    def _check_duplicate_invoice(self) -> None:
        if not self.invoice_number or not self.invoice_number.strip():
            return
        self.invoice_number = self.invoice_number.strip()
        duplicate = frappe.db.get_value(
            "Condominium Expense",
            {
                "supplier_name": self.supplier_name,
                "invoice_number": self.invoice_number,
                "docstatus": ["!=", 2],
                "name": ["!=", self.name],
            },
            "name",
        )
        if duplicate:
            frappe.throw(
                f"Ya existe un gasto registrado con la factura '{self.invoice_number}' "
                f"para el proveedor '{self.supplier_name}' ({duplicate})."
            )

    def register_disbursement(
        self,
        treasury_account: str | None = None,
        movement_date: str | None = None,
        reference_number: str | None = None,
    ) -> Document:
        """Registra el desembolso efectivo del gasto contra una Treasury Account sin duplicar."""
        if self.docstatus != 1:
            frappe.throw("El gasto debe estar sometido (docstatus=1) antes de registrar su pago.")
        if self.payment_movement:
            existing_status = frappe.db.get_value(
                "Treasury Movement", self.payment_movement, "docstatus"
            )
            if existing_status == 1:
                frappe.throw(
                    f"El gasto {self.name} ya tiene un desembolso registrado ({self.payment_movement})."
                )

        acc_name = treasury_account or self.treasury_account
        if not acc_name:
            frappe.throw("Debe indicar la cuenta de tesorería (treasury_account) para pagar el gasto.")

        acc_currency = frappe.db.get_value("Treasury Account", acc_name, "currency")
        if acc_currency != self.original_currency:
            frappe.throw(
                f"La moneda de la cuenta '{acc_name}' ({acc_currency}) debe coincidir con la moneda "
                f"original del gasto ({self.original_currency})."
            )

        tm = frappe.get_doc(
            {
                "doctype": "Treasury Movement",
                "movement_date": movement_date or self.expense_date,
                "movement_type": "Egreso",
                "source_account": acc_name,
                "source_amount": self.original_amount,
                "exchange_rate": self.exchange_rate or 0,
                "fund": self.fund or None,
                "reference_doctype": "Condominium Expense",
                "reference_name": self.name,
                "reference_number": reference_number or self.invoice_number or "",
                "receipt_s3_key": self.receipt_s3_key or "",
                "notes": f"Pago gasto {self.name}: {self.description}",
            }
        )
        tm.insert()
        tm.submit()
        frappe.db.set_value(
            "Condominium Expense",
            self.name,
            {"treasury_account": acc_name, "payment_movement": tm.name},
        )
        self.treasury_account = acc_name
        self.payment_movement = tm.name
        return tm

    def before_cancel(self) -> None:
        if self.settled_in:
            frappe.throw(
                f"No se puede cancelar un gasto ya liquidado en el cierre mensual {self.settled_in}."
            )
        if self.payment_movement:
            tm_status = frappe.db.get_value("Treasury Movement", self.payment_movement, "docstatus")
            if tm_status == 1:
                frappe.throw(
                    f"Cancela primero el movimiento de tesorería {self.payment_movement} antes de cancelar este gasto."
                )
