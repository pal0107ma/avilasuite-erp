from __future__ import annotations

from decimal import Decimal

import frappe
from frappe.model.document import Document

from condominium_management.condominium_management.doctype.exchange_rate_snapshot.exchange_rate_snapshot import (
    get_latest_exchange_rate,
)
from condominium_management.services.money import quantize_money, to_decimal
from condominium_management.services.treasury import (
    TreasuryMovementInput,
    validate_and_compute_movement,
)


def _adjust_fund_cash(fund_name: str, currency: str, delta: Decimal) -> None:
    if not fund_name or delta == 0:
        return
    field = "available_cash_usd" if currency == "USD" else "available_cash_ves"
    prev = to_decimal(frappe.db.get_value("Condominium Fund", fund_name, field))
    frappe.db.set_value("Condominium Fund", fund_name, field, float(quantize_money(prev + delta)))


class TreasuryMovement(Document):
    def validate(self) -> None:
        src_cur = None
        dst_cur = None

        if self.source_account:
            acc = frappe.db.get_value(
                "Treasury Account", self.source_account, ["currency", "status"], as_dict=True
            )
            if not acc:
                frappe.throw(f"La cuenta origen '{self.source_account}' no existe.")
            if acc["status"] != "Activa":
                frappe.throw(f"La cuenta origen '{self.source_account}' está inactiva.")
            src_cur = acc["currency"]

        if self.destination_account:
            acc = frappe.db.get_value(
                "Treasury Account", self.destination_account, ["currency", "status"], as_dict=True
            )
            if not acc:
                frappe.throw(f"La cuenta destino '{self.destination_account}' no existe.")
            if acc["status"] != "Activa":
                frappe.throw(f"La cuenta destino '{self.destination_account}' está inactiva.")
            dst_cur = acc["currency"]

        rate_val = self.exchange_rate
        if self.movement_type == "Conversión" and not rate_val:
            latest = get_latest_exchange_rate(self.movement_date)
            if latest:
                rate_val = latest["rate"]

        try:
            computed = validate_and_compute_movement(
                TreasuryMovementInput(
                    movement_type=self.movement_type,
                    source_account=self.source_account,
                    source_currency=src_cur,
                    source_amount=self.source_amount,
                    destination_account=self.destination_account,
                    destination_currency=dst_cur,
                    destination_amount=self.destination_amount,
                    exchange_rate=rate_val,
                )
            )
        except ValueError as exc:
            frappe.throw(str(exc))

        self.source_currency = computed.source_currency or ""
        self.source_amount = float(computed.source_amount)
        self.destination_currency = computed.destination_currency or ""
        self.destination_amount = float(computed.destination_amount)
        self.exchange_rate = float(computed.exchange_rate) if computed.exchange_rate is not None else 0

    def _apply_deltas(self, sign: int) -> None:
        factor = Decimal(sign)

        if self.source_account and to_decimal(self.source_amount) > 0:
            src_amt = quantize_money(to_decimal(self.source_amount))
            prev_bal = to_decimal(
                frappe.db.get_value("Treasury Account", self.source_account, "current_balance")
            )
            new_bal = quantize_money(prev_bal - (src_amt * factor))
            if sign > 0 and not int(self.allow_overdraft or 0) and new_bal < 0:
                frappe.throw(
                    f"Saldo insuficiente en '{self.source_account}' "
                    f"(disponible: {quantize_money(prev_bal)} {self.source_currency}, requerido: {src_amt})."
                )
            frappe.db.set_value("Treasury Account", self.source_account, "current_balance", float(new_bal))

            src_fund = frappe.db.get_value("Treasury Account", self.source_account, "fund") or (
                self.fund if self.movement_type == "Egreso" else None
            )
            if src_fund:
                _adjust_fund_cash(src_fund, self.source_currency, -(src_amt * factor))

        if self.destination_account and to_decimal(self.destination_amount) > 0:
            dst_amt = quantize_money(to_decimal(self.destination_amount))
            prev_bal = to_decimal(
                frappe.db.get_value("Treasury Account", self.destination_account, "current_balance")
            )
            new_bal = quantize_money(prev_bal + (dst_amt * factor))
            frappe.db.set_value(
                "Treasury Account", self.destination_account, "current_balance", float(new_bal)
            )

            dst_fund = frappe.db.get_value("Treasury Account", self.destination_account, "fund") or (
                self.fund if self.movement_type in ("Ingreso", "Saldo Inicial") else None
            )
            if dst_fund:
                _adjust_fund_cash(dst_fund, self.destination_currency, dst_amt * factor)

    def before_submit(self) -> None:
        if self.source_account and to_decimal(self.source_amount) > 0 and not int(self.allow_overdraft or 0):
            src_amt = quantize_money(to_decimal(self.source_amount))
            prev_bal = to_decimal(
                frappe.db.get_value("Treasury Account", self.source_account, "current_balance")
            )
            if quantize_money(prev_bal - src_amt) < 0:
                frappe.throw(
                    f"Saldo insuficiente en '{self.source_account}' "
                    f"(disponible: {quantize_money(prev_bal)} {self.source_currency}, requerido: {src_amt})."
                )

    def on_submit(self) -> None:
        self._apply_deltas(sign=1)

    def on_cancel(self) -> None:
        self._apply_deltas(sign=-1)
