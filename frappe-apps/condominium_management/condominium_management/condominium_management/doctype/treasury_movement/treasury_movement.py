from __future__ import annotations

from decimal import Decimal

import frappe
from frappe.model.document import Document

from condominium_management.condominium_management.doctype.exchange_rate_snapshot.exchange_rate_snapshot import (
    get_latest_exchange_rate,
)
from condominium_management.services.erpnext_accounting import (
    assert_accounting_period_open,
    cancel_linked_journal_entry,
    post_treasury_movement_journal_entry,
)
from condominium_management.services.money import ZERO, quantize_money, to_decimal, ves_to_usd
from condominium_management.services.treasury import (
    EXPENSE_MOVEMENT_CATEGORIES,
    INCOME_MOVEMENT_CATEGORIES,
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
        assert_accounting_period_open(self.movement_date, f"el movimiento {self.name or ''}".strip())
        src_cur = None
        dst_cur = None
        dst_acc_fund = None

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
                "Treasury Account", self.destination_account, ["currency", "status", "fund"], as_dict=True
            )
            if not acc:
                frappe.throw(f"La cuenta destino '{self.destination_account}' no existe.")
            if acc["status"] != "Activa":
                frappe.throw(f"La cuenta destino '{self.destination_account}' está inactiva.")
            dst_cur = acc["currency"]
            dst_acc_fund = acc.get("fund")

        rate_val = self.exchange_rate
        if self.movement_type == "Conversión" and not rate_val and not (self.destination_amount and to_decimal(self.destination_amount) > ZERO):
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
                    bank_fee_amount=getattr(self, "bank_fee_amount", 0),
                )
            )
        except ValueError as exc:
            frappe.throw(str(exc))

        self.source_currency = computed.source_currency or ""
        self.source_amount = float(computed.source_amount)
        self.bank_fee_amount = float(computed.bank_fee_amount)
        self.destination_currency = computed.destination_currency or ""
        self.destination_amount = float(computed.destination_amount)
        self.exchange_rate = float(computed.exchange_rate) if computed.exchange_rate is not None else 0

        # Validación de categoría contable en Ingreso / Egreso manual
        cat = str(getattr(self, "movement_category", "") or "").strip()
        if self.movement_type == "Ingreso":
            if cat and cat not in INCOME_MOVEMENT_CATEGORIES:
                frappe.throw(f"Categoría contable no válida para Ingreso: '{cat}'.")
            if cat == "Aporte Directo a Fondo":
                resolved_fund = self.fund or dst_acc_fund
                if not resolved_fund:
                    frappe.throw(
                        "Para registrar un 'Aporte Directo a Fondo' debes seleccionar el Fondo de destino o usar una cuenta vinculada a un fondo."
                    )
                self.fund = resolved_fund
        elif self.movement_type == "Egreso":
            if cat and cat not in EXPENSE_MOVEMENT_CATEGORIES:
                frappe.throw(f"Categoría contable no válida para Egreso: '{cat}'.")
        else:
            self.movement_category = ""

    def _total_source_debit(self) -> Decimal:
        src_amt = quantize_money(to_decimal(self.source_amount or 0))
        fee_amt = quantize_money(to_decimal(getattr(self, "bank_fee_amount", 0) or 0))
        return quantize_money(src_amt + fee_amt)

    def _resolve_direct_fund_contribution_usd(self) -> tuple[str | None, Decimal]:
        if self.movement_type != "Ingreso" or getattr(self, "movement_category", "") != "Aporte Directo a Fondo":
            return None, ZERO
        fund_id = self.fund or frappe.db.get_value("Treasury Account", self.destination_account, "fund")
        if not fund_id:
            return None, ZERO
        dst_amt = quantize_money(to_decimal(self.destination_amount or 0))
        if self.destination_currency == "VES":
            rate_val = self.exchange_rate
            if not rate_val or to_decimal(rate_val) <= ZERO:
                latest = get_latest_exchange_rate(self.movement_date)
                rate_val = latest["rate"] if latest else 0
            if not rate_val or to_decimal(rate_val) <= ZERO:
                frappe.throw("Se requiere una tasa USD/VES vigente para calcular el aporte directo en VES al Fondo.")
            return str(fund_id), ves_to_usd(dst_amt, to_decimal(rate_val))
        return str(fund_id), dst_amt

    def _apply_deltas(self, sign: int) -> None:
        factor = Decimal(sign)
        total_src_debit = self._total_source_debit()

        if self.source_account and total_src_debit > ZERO:
            prev_bal = to_decimal(
                frappe.db.get_value("Treasury Account", self.source_account, "current_balance")
            )
            new_bal = quantize_money(prev_bal - (total_src_debit * factor))
            if sign > 0 and not int(self.allow_overdraft or 0) and new_bal < ZERO:
                frappe.throw(
                    f"Saldo insuficiente en '{self.source_account}' "
                    f"(disponible: {quantize_money(prev_bal)} {self.source_currency}, requerido: {total_src_debit})."
                )
            frappe.db.set_value("Treasury Account", self.source_account, "current_balance", float(new_bal))

            src_fund = frappe.db.get_value("Treasury Account", self.source_account, "fund") or (
                self.fund if self.movement_type == "Egreso" else None
            )
            if src_fund:
                _adjust_fund_cash(src_fund, self.source_currency, -(total_src_debit * factor))

        if self.destination_account and to_decimal(self.destination_amount) > ZERO:
            dst_amt = quantize_money(to_decimal(self.destination_amount))
            prev_bal = to_decimal(
                frappe.db.get_value("Treasury Account", self.destination_account, "current_balance")
            )
            new_bal = quantize_money(prev_bal + (dst_amt * factor))
            if sign < 0 and not int(self.allow_overdraft or 0) and new_bal < ZERO:
                acc_name = (
                    frappe.db.get_value("Treasury Account", self.destination_account, "account_name")
                    or self.destination_account
                )
                frappe.throw(
                    f"No se puede revertir este movimiento porque la cuenta '{acc_name}' quedaría con saldo negativo "
                    f"(saldo actual: {quantize_money(prev_bal)} {self.destination_currency}, a revertir: {dst_amt})."
                )
            frappe.db.set_value(
                "Treasury Account", self.destination_account, "current_balance", float(new_bal)
            )

            dst_fund = frappe.db.get_value("Treasury Account", self.destination_account, "fund") or (
                self.fund if self.movement_type in ("Ingreso", "Saldo Inicial") else None
            )
            if dst_fund:
                _adjust_fund_cash(dst_fund, self.destination_currency, dst_amt * factor)

        fund_id, contrib_usd = self._resolve_direct_fund_contribution_usd()
        if fund_id and contrib_usd > ZERO:
            prev_acc_bal = quantize_money(
                to_decimal(frappe.db.get_value("Condominium Fund", fund_id, "accounting_balance_usd") or 0)
            )
            next_acc_bal = quantize_money(prev_acc_bal + (contrib_usd * factor))
            if sign < 0 and next_acc_bal < ZERO:
                frappe.throw(
                    f"No se puede revertir este aporte directo porque el fondo ya consumió ese saldo contable "
                    f"(disponible: US$ {prev_acc_bal:.2f}, a revertir: US$ {contrib_usd:.2f})."
                )
            frappe.db.set_value("Condominium Fund", fund_id, "accounting_balance_usd", float(next_acc_bal))

    def before_submit(self) -> None:
        total_src_debit = self._total_source_debit()
        if self.source_account and total_src_debit > ZERO and not int(self.allow_overdraft or 0):
            prev_bal = to_decimal(
                frappe.db.get_value("Treasury Account", self.source_account, "current_balance")
            )
            if quantize_money(prev_bal - total_src_debit) < ZERO:
                frappe.throw(
                    f"Saldo insuficiente en '{self.source_account}' "
                    f"(disponible: {quantize_money(prev_bal)} {self.source_currency}, requerido: {total_src_debit})."
                )

    def _sync_linked_expense(self) -> None:
        if self.reference_doctype == "Condominium Expense" and self.reference_name:
            from condominium_management.condominium_management.doctype.condominium_expense.condominium_expense import (
                recalculate_expense_payment_state,
            )

            recalculate_expense_payment_state(self.reference_name)
        elif self.reference_doctype == "Condominium Payroll Run" and self.reference_name:
            from condominium_management.condominium_management.doctype.condominium_payroll_run.condominium_payroll_run import (
                recalculate_payroll_run_payment_state,
            )

            recalculate_payroll_run_payment_state(self.reference_name)

    def on_submit(self) -> None:
        self._apply_deltas(sign=1)
        self._sync_linked_expense()
        post_treasury_movement_journal_entry(self)

    def before_cancel(self) -> None:
        assert_accounting_period_open(self.movement_date, f"el movimiento {self.name}")
        if int(getattr(self, "is_reconciled", 0) or 0):
            frappe.throw(
                "Este movimiento está marcado como conciliado con el banco/arqueo. "
                "Desmarca primero su conciliación antes de revertirlo."
            )
        if self.destination_account and to_decimal(self.destination_amount) > ZERO and not int(self.allow_overdraft or 0):
            dst_amt = quantize_money(to_decimal(self.destination_amount))
            prev_bal = to_decimal(
                frappe.db.get_value("Treasury Account", self.destination_account, "current_balance")
            )
            if quantize_money(prev_bal - dst_amt) < ZERO:
                acc_name = (
                    frappe.db.get_value("Treasury Account", self.destination_account, "account_name")
                    or self.destination_account
                )
                frappe.throw(
                    f"No se puede revertir este movimiento porque la cuenta '{acc_name}' ya utilizó esos fondos "
                    f"(saldo actual: {quantize_money(prev_bal)} {self.destination_currency}, a revertir: {dst_amt})."
                )

    def on_cancel(self) -> None:
        self._apply_deltas(sign=-1)
        self._sync_linked_expense()
        cancel_linked_journal_entry("Treasury Movement", self.name, self.erpnext_journal_entry)
