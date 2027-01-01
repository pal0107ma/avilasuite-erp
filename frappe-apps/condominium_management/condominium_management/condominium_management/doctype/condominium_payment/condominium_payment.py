from __future__ import annotations

from decimal import Decimal
import json

import frappe
from frappe.model.document import Document
from frappe.utils import nowdate

from condominium_management.condominium_management.doctype.exchange_rate_snapshot.exchange_rate_snapshot import (
    get_latest_exchange_rate,
)
from condominium_management.services.collections import (
    ManualAllocationInput,
    OpenNoticeInput,
    allocate_payment_to_notices,
)
from condominium_management.services.money import (
    ZERO,
    quantize_money,
    quantize_rate,
    to_decimal,
    usd_to_ves,
    ves_to_usd,
)


def _fetch_open_notices(unit: str) -> list[OpenNoticeInput]:
    rows = frappe.get_all(
        "Condominium Notice",
        filters={
            "unit": unit,
            "docstatus": 1,
            "status": ["in", ["Emitido", "Parcial"]],
            "outstanding_usd": [">", 0],
        },
        fields=["name", "period_key", "due_date", "outstanding_usd"],
        order_by="due_date asc, period_key asc, name asc",
    )
    return [
        OpenNoticeInput(
            notice_id=r["name"],
            period_key=r["period_key"],
            due_date=str(r["due_date"] or ""),
            outstanding_usd=to_decimal(r["outstanding_usd"]),
        )
        for r in rows
    ]


class CondominiumPayment(Document):
    ignore_linked_doctypes = ("Owner Payment Report",)

    def validate(self) -> None:
        if not self.unit:
            frappe.throw("La unidad es obligatoria.")

        amt_orig = to_decimal(self.amount_original, "amount_original")
        if amt_orig <= 0:
            frappe.throw("El monto recibido debe ser mayor a cero.")
        self.amount_original = float(quantize_money(amt_orig))

        from condominium_management.services.owner_payments import validate_approval_payment_date

        try:
            validate_approval_payment_date(str(self.payment_date or ""), str(nowdate()))
        except ValueError as exc:
            frappe.throw(str(exc))

        from condominium_management.services.erpnext_accounting import assert_accounting_period_open

        assert_accounting_period_open(self.payment_date, f"el pago {self.name or ''}".strip())

        if self.payment_method == "Saldo a Favor":
            self.treasury_account = None
            self.currency = "USD"
            self.amount_usd = float(quantize_money(amt_orig))
            avail_credit = quantize_money(
                to_decimal(frappe.db.get_value("Condominium Unit", self.unit, "credit_balance_usd"))
            )
            if quantize_money(amt_orig) > avail_credit:
                frappe.throw(
                    f"Saldo a favor insuficiente en {self.unit} "
                    f"(disponible: {avail_credit} USD, solicitado: {quantize_money(amt_orig)} USD)."
                )
        else:
            if not self.treasury_account:
                frappe.throw("Debe seleccionar una cuenta de tesorería destino.")
            acc = frappe.db.get_value(
                "Treasury Account", self.treasury_account, ["currency", "status"], as_dict=True
            )
            if not acc:
                frappe.throw(f"La cuenta de tesorería '{self.treasury_account}' no existe.")
            if acc["status"] != "Activa":
                frappe.throw(f"La cuenta de tesorería '{self.treasury_account}' está inactiva.")
            if acc["currency"] != self.currency:
                frappe.throw(
                    f"La moneda del pago ({self.currency}) no coincide con la moneda de la cuenta "
                    f"'{self.treasury_account}' ({acc['currency']})."
                )

            if self.currency == "USD":
                self.amount_usd = float(quantize_money(amt_orig))
                if self.exchange_rate:
                    rate = to_decimal(self.exchange_rate, "exchange_rate")
                    if rate <= 0:
                        frappe.throw("La tasa de cambio USD/VES debe ser mayor a cero.")
                    self.exchange_rate = float(quantize_rate(rate))
            elif self.currency == "VES":
                rate_val = self.exchange_rate
                if not rate_val:
                    latest = get_latest_exchange_rate(self.payment_date)
                    if latest:
                        rate_val = latest["rate"]
                if not rate_val:
                    frappe.throw(
                        "Los pagos en VES requieren una tasa USD/VES (ingresa una o registra un Exchange Rate Snapshot)."
                    )
                rate = to_decimal(rate_val, "exchange_rate")
                if rate <= 0:
                    frappe.throw("La tasa de cambio USD/VES debe ser mayor a cero.")
                self.exchange_rate = float(quantize_rate(rate))
                self.amount_usd = float(ves_to_usd(amt_orig, rate))
            else:
                frappe.throw(f"Moneda no soportada: {self.currency}")

            self._check_duplicate_reference()

        if self.docstatus == 0:
            self._compute_allocations()

    def _check_duplicate_reference(self) -> None:
        if not self.reference_number or not self.reference_number.strip():
            return
        self.reference_number = self.reference_number.strip()
        matches = frappe.get_all(
            "Condominium Payment",
            filters={
                "treasury_account": self.treasury_account,
                "reference_number": self.reference_number,
                "docstatus": ["!=", 2],
                "name": ["!=", self.name or ""],
            },
            fields=["name", "source_payment_report"],
            limit=20,
        )
        own_report = (getattr(self, "source_payment_report", None) or "").strip()
        for row in matches:
            other_report = (row.get("source_payment_report") or "").strip()
            # Multipropiedad: permite misma referencia solo si ambos pagos provienen del mismo reporte
            if own_report and other_report and own_report == other_report:
                continue
            frappe.throw(
                f"Ya existe un pago registrado con la referencia '{self.reference_number}' "
                f"en la cuenta '{self.treasury_account}' ({row['name']})."
            )

    def _compute_allocations(self) -> None:
        open_notices = _fetch_open_notices(self.unit)
        manual: list[ManualAllocationInput] | None = None
        if self.allocation_mode == "Manual":
            if not self.allocations:
                frappe.throw("En modo 'Manual' debes especificar al menos un aviso a imputar.")
            manual = [
                ManualAllocationInput(
                    notice_id=row.notice,
                    allocated_usd=to_decimal(row.allocated_usd),
                )
                for row in self.allocations
            ]

        try:
            result = allocate_payment_to_notices(
                payment_amount_usd=self.amount_usd,
                open_notices=open_notices,
                manual_allocations=manual,
            )
        except ValueError as exc:
            frappe.throw(str(exc))

        if self.payment_method == "Saldo a Favor" and result.excess_credit_usd > ZERO:
            frappe.throw(
                "Una aplicación de 'Saldo a Favor' no puede exceder el saldo pendiente imputado a avisos."
            )

        self.set("allocations", [])
        for line in result.allocations:
            self.append(
                "allocations",
                {
                    "notice": line.notice_id,
                    "period_key": line.period_key,
                    "allocated_usd": float(line.allocated_usd),
                    "outstanding_before_usd": float(line.outstanding_before_usd),
                    "outstanding_after_usd": float(line.outstanding_after_usd),
                },
            )
        self.allocated_total_usd = float(result.allocated_total_usd)
        self.excess_credit_usd = float(result.excess_credit_usd)

    def _refresh_unit_ves(self, new_usd: Decimal) -> Decimal:
        rate_val = self.exchange_rate
        if not rate_val:
            latest = get_latest_exchange_rate(self.payment_date)
            if latest:
                rate_val = latest["rate"]
        if rate_val and to_decimal(rate_val) > 0:
            return usd_to_ves(new_usd, rate_val)
        return quantize_money(
            to_decimal(frappe.db.get_value("Condominium Unit", self.unit, "current_balance_ves"))
        )

    def on_submit(self) -> None:
        # 1. Aplicar imputaciones a cada aviso (re-verificando outstanding real)
        for row in self.allocations:
            notice = frappe.db.get_value(
                "Condominium Notice",
                row.notice,
                ["unit", "docstatus", "total_usd", "outstanding_usd", "status"],
                as_dict=True,
            )
            if not notice or notice["docstatus"] != 1 or notice["unit"] != self.unit:
                frappe.throw(f"El aviso {row.notice} no es válido para la unidad {self.unit}.")
            current_out = quantize_money(to_decimal(notice["outstanding_usd"]))
            alloc = quantize_money(to_decimal(row.allocated_usd))
            if alloc > current_out:
                frappe.throw(
                    f"El aviso {row.notice} cambió su saldo pendiente ({current_out} USD < {alloc} USD)."
                )
            new_out = quantize_money(current_out - alloc)
            new_status = "Pagado" if new_out == ZERO else "Parcial"
            frappe.db.set_value(
                "Condominium Notice",
                row.notice,
                {"outstanding_usd": float(new_out), "status": new_status},
            )

        # 2. Actualizar saldos de la Unidad (deuda + saldo a favor)
        unit_vals = frappe.db.get_value(
            "Condominium Unit",
            self.unit,
            ["current_balance_usd", "credit_balance_usd"],
            as_dict=True,
        )
        prev_debt = quantize_money(to_decimal(unit_vals["current_balance_usd"]))
        prev_credit = quantize_money(to_decimal(unit_vals["credit_balance_usd"]))

        allocated = quantize_money(to_decimal(self.allocated_total_usd))
        excess = quantize_money(to_decimal(self.excess_credit_usd))
        new_debt = quantize_money(max(ZERO, prev_debt - allocated))

        if self.payment_method == "Saldo a Favor":
            consumed = quantize_money(to_decimal(self.amount_usd))
            if consumed > prev_credit:
                frappe.throw(f"Saldo a favor insuficiente al confirmar en {self.unit}.")
            new_credit = quantize_money(prev_credit - consumed)
        else:
            new_credit = quantize_money(prev_credit + excess)

        new_ves = self._refresh_unit_ves(new_debt)
        frappe.db.set_value(
            "Condominium Unit",
            self.unit,
            {
                "current_balance_usd": float(new_debt),
                "current_balance_ves": float(new_ves),
                "credit_balance_usd": float(new_credit),
            },
        )

        # 3. Registrar ingreso en tesorería (excepto aplicación de saldo a favor ya ingresado antes)
        if self.payment_method != "Saldo a Favor":
            tm = frappe.get_doc(
                {
                    "doctype": "Treasury Movement",
                    "movement_date": self.payment_date,
                    "movement_type": "Ingreso",
                    "destination_account": self.treasury_account,
                    "destination_amount": self.amount_original,
                    "exchange_rate": self.exchange_rate or 0,
                    "reference_doctype": "Condominium Payment",
                    "reference_name": self.name,
                    "reference_number": self.reference_number or "",
                    "receipt_s3_key": self.receipt_s3_key or "",
                    "notes": f"Cobranza unidad {self.unit} vía {self.payment_method}",
                }
            )
            tm.insert()
            tm.submit()
            frappe.db.set_value("Condominium Payment", self.name, "treasury_movement", tm.name)

        # 4. Contabilizar cobro en Libro Mayor de ERPNext (USD o multi-moneda VES)
        from condominium_management.services.erpnext_accounting import post_payment_journal_entry

        post_payment_journal_entry(self)

    def before_cancel(self) -> None:
        from condominium_management.services.erpnext_accounting import assert_accounting_period_open

        assert_accounting_period_open(self.payment_date, f"el pago {self.name}")
        if self.payment_method != "Saldo a Favor":
            prev_credit = quantize_money(
                to_decimal(frappe.db.get_value("Condominium Unit", self.unit, "credit_balance_usd"))
            )
            excess = quantize_money(to_decimal(self.excess_credit_usd))
            if excess > prev_credit:
                frappe.throw(
                    f"No se puede revertir el pago {self.name}: el excedente generado ({excess} USD) "
                    f"ya fue consumido parcial o totalmente (crédito actual: {prev_credit} USD)."
                )

    def on_cancel(self) -> None:
        unit_vals = frappe.db.get_value(
            "Condominium Unit",
            self.unit,
            ["current_balance_usd", "credit_balance_usd"],
            as_dict=True,
        )
        prev_debt = quantize_money(to_decimal(unit_vals["current_balance_usd"]))
        prev_credit = quantize_money(to_decimal(unit_vals["credit_balance_usd"]))
        allocated = quantize_money(to_decimal(self.allocated_total_usd))
        excess = quantize_money(to_decimal(self.excess_credit_usd))

        # 1. Cancelar movimiento de tesorería asociado
        if self.treasury_movement:
            tm_docstatus = frappe.db.get_value("Treasury Movement", self.treasury_movement, "docstatus")
            if tm_docstatus == 1:
                tm = frappe.get_doc("Treasury Movement", self.treasury_movement)
                tm.cancel()

        # 2. Restaurar avisos afectados
        for row in self.allocations:
            notice = frappe.db.get_value(
                "Condominium Notice",
                row.notice,
                ["total_usd", "outstanding_usd", "docstatus"],
                as_dict=True,
            )
            if not notice or notice["docstatus"] != 1:
                continue
            restored_out = quantize_money(
                to_decimal(notice["outstanding_usd"]) + to_decimal(row.allocated_usd)
            )
            total_usd = quantize_money(to_decimal(notice["total_usd"]))
            if restored_out > total_usd:
                restored_out = total_usd
            restored_status = "Emitido" if restored_out == total_usd else "Parcial"
            frappe.db.set_value(
                "Condominium Notice",
                row.notice,
                {"outstanding_usd": float(restored_out), "status": restored_status},
            )

        # 3. Restaurar saldos de la unidad
        restored_debt = quantize_money(prev_debt + allocated)
        if self.payment_method == "Saldo a Favor":
            restored_credit = quantize_money(prev_credit + to_decimal(self.amount_usd))
        else:
            restored_credit = quantize_money(prev_credit - excess)

        restored_ves = self._refresh_unit_ves(restored_debt)
        frappe.db.set_value(
            "Condominium Unit",
            self.unit,
            {
                "current_balance_usd": float(restored_debt),
                "current_balance_ves": float(restored_ves),
                "credit_balance_usd": float(restored_credit),
            },
        )

        from condominium_management.services.erpnext_accounting import cancel_linked_journal_entry

        cancel_linked_journal_entry("Condominium Payment", self.name, self.erpnext_journal_entry)
        self._sync_linked_owner_payment_report_on_cancel()

    def _sync_linked_owner_payment_report_on_cancel(self) -> None:
        report_names: set[str] = set()
        if getattr(self, "source_payment_report", None):
            report_names.add(str(self.source_payment_report))
        for rname in frappe.get_all(
            "Owner Payment Report",
            filters={"approved_payment": self.name},
            pluck="name",
        ):
            report_names.add(str(rname))

        for report_name in report_names:
            if not frappe.db.exists("Owner Payment Report", report_name):
                continue
            rep = frappe.db.get_value(
                "Owner Payment Report",
                report_name,
                ["name", "status", "approved_payment", "approved_payments_json", "reversal_reason"],
                as_dict=True,
            )
            if not rep:
                continue

            linked_pay_ids: set[str] = set()
            if rep.get("approved_payment"):
                linked_pay_ids.add(str(rep["approved_payment"]))
            if rep.get("approved_payments_json"):
                try:
                    parsed = json.loads(rep["approved_payments_json"])
                    if isinstance(parsed, list):
                        for item in parsed:
                            if isinstance(item, dict) and item.get("payment_name"):
                                linked_pay_ids.add(str(item["payment_name"]))
                except Exception:
                    pass
            for p_name in frappe.get_all(
                "Condominium Payment",
                filters={"source_payment_report": report_name},
                pluck="name",
            ):
                linked_pay_ids.add(str(p_name))

            other_active = 0
            other_ids = [pid for pid in linked_pay_ids if pid != self.name]
            if other_ids:
                other_active = int(
                    frappe.db.count(
                        "Condominium Payment",
                        {"name": ["in", other_ids], "docstatus": 1},
                    )
                    or 0
                )

            note_line = f"Pago {self.name} revertido por la administradora el {nowdate()}."
            prev_reason = (rep.get("reversal_reason") or "").strip()
            new_reason = f"{prev_reason}\n{note_line}".strip() if prev_reason else note_line

            updates: dict[str, object] = {"reversal_reason": new_reason}
            if other_active == 0:
                updates["status"] = "Revertido"
            frappe.db.set_value("Owner Payment Report", report_name, updates, update_modified=True)
