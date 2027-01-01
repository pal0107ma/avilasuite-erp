from __future__ import annotations

import frappe
from frappe.model.document import Document

from condominium_management.condominium_management.doctype.exchange_rate_snapshot.exchange_rate_snapshot import (
    get_latest_exchange_rate,
)
from condominium_management.condominium_management.doctype.unit_ownership.unit_ownership import (
    format_owners_label,
    get_active_owners_map,
)
from condominium_management.services.erpnext_accounting import (
    assert_accounting_period_open,
    cancel_linked_journal_entry,
    post_expense_journal_entry,
)
from condominium_management.services.expense_payments import (
    build_deferred_installment_schedule,
    compute_disbursement_usd,
    compute_expense_payment_summary,
    validate_deferred_installments,
)
from condominium_management.services.money import (
    ZERO,
    quantize_money,
    quantize_rate,
    to_decimal,
    validate_period_key,
    ves_to_usd,
)

VALID_ALLOCATION_BASES = {
    "Alícuota",
    "Partes Iguales",
    "Por Torre (Alícuota)",
    "Por Torre (Partes Iguales)",
}
VALID_REIMBURSEMENT_MODES = {"Tesorería", "Saldo a Favor"}


def _movement_usd_value(row: dict) -> float:
    amt_usd = to_decimal(row.get("amount_usd") or 0)
    if amt_usd > ZERO:
        return float(quantize_money(amt_usd))
    src_amt = to_decimal(row.get("source_amount") or 0)
    if src_amt <= ZERO:
        return 0.0
    if (row.get("source_currency") or "USD") == "USD":
        return float(quantize_money(src_amt))
    rate = to_decimal(row.get("exchange_rate") or 0)
    if rate > ZERO:
        return float(ves_to_usd(src_amt, rate))
    return 0.0


def recalculate_expense_payment_state(expense_name: str) -> dict:
    """Recalcula paid_usd, outstanding_usd, payment_status y último movimiento activo de un gasto."""
    exp_row = frappe.db.get_value(
        "Condominium Expense",
        expense_name,
        ["name", "amount_usd", "is_reimbursement", "reimbursement_mode", "docstatus"],
        as_dict=True,
    )
    if not exp_row:
        return {}

    total_u = float(quantize_money(exp_row["amount_usd"] or 0))
    if (
        int(exp_row.get("is_reimbursement") or 0)
        and exp_row.get("reimbursement_mode") == "Saldo a Favor"
        and int(exp_row.get("docstatus") or 0) == 1
    ):
        updates = {
            "paid_usd": total_u,
            "outstanding_usd": 0.0,
            "payment_status": "Pagado",
            "payment_movement": None,
            "treasury_account": None,
        }
        frappe.db.set_value("Condominium Expense", expense_name, updates)
        return {"name": expense_name, "amount_usd": total_u, **updates}

    active_movements = frappe.get_all(
        "Treasury Movement",
        filters={
            "reference_doctype": "Condominium Expense",
            "reference_name": expense_name,
            "docstatus": 1,
        },
        fields=["name", "source_account", "source_currency", "source_amount", "exchange_rate", "amount_usd"],
        order_by="movement_date desc, creation desc",
    )

    # Si el gasto fue generado por una corrida de nómina, sincronizar también desembolsos registrados desde Nómina/Parafiscales
    linked_payroll_run = frappe.db.get_value(
        "Condominium Payroll Run",
        {"generated_expense": expense_name, "docstatus": 1},
        "name",
    )
    if linked_payroll_run:
        payroll_movements = frappe.get_all(
            "Treasury Movement",
            filters={
                "reference_doctype": "Condominium Payroll Run",
                "reference_name": linked_payroll_run,
                "docstatus": 1,
            },
            fields=["name", "source_account", "source_currency", "source_amount", "exchange_rate", "amount_usd"],
            order_by="movement_date desc, creation desc",
        )
        active_movements = list(active_movements) + list(payroll_movements)

    summary = compute_expense_payment_summary(
        exp_row["amount_usd"],
        [_movement_usd_value(m) for m in active_movements],
    )
    latest_tm = active_movements[0]["name"] if active_movements else None
    latest_acc = active_movements[0]["source_account"] if active_movements else None

    updates = {
        "paid_usd": float(summary.paid_usd),
        "outstanding_usd": float(summary.outstanding_usd),
        "payment_status": summary.payment_status,
        "payment_movement": latest_tm,
        "treasury_account": latest_acc,
    }
    frappe.db.set_value("Condominium Expense", expense_name, updates)
    return {
        "name": expense_name,
        "amount_usd": float(summary.total_usd),
        **updates,
    }


class CondominiumExpense(Document):
    def validate(self) -> None:
        assert_accounting_period_open(self.expense_date, f"el gasto {self.name or ''}".strip())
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

        self._validate_classification_and_allocation()
        self._validate_amounts()
        self._validate_fund_execution()
        self._validate_reimbursement()
        self._validate_deferred_schedule()
        self._check_duplicate_invoice()

        if self.docstatus == 0:
            self.paid_usd = 0.0
            self.outstanding_usd = float(quantize_money(self.amount_usd or 0))
            self.payment_status = "Por Pagar"

    def _validate_classification_and_allocation(self) -> None:
        if self.expense_type == "Exclusivo":
            if not self.target_unit:
                frappe.throw("Los gastos de tipo 'Exclusivo' requieren seleccionar una unidad.")
            self.allocation_basis = "Alícuota"
            self.target_tower = ""
            self.apply_reserve_fund = 0
            return

        self.target_unit = None
        basis = (self.allocation_basis or "Alícuota").strip()
        if basis not in VALID_ALLOCATION_BASES:
            frappe.throw(f"Criterio de prorrateo no soportado: '{basis}'.")
        self.allocation_basis = basis

        if basis.startswith("Por Torre"):
            tower = (self.target_tower or "").strip()
            if not tower:
                frappe.throw("Los gastos con prorrateo 'Por Torre' requieren especificar la Torre / Bloque objetivo.")
            active_towers = frappe.get_all(
                "Condominium Unit",
                filters={"status": "Activa"},
                pluck="tower_block",
            )
            canonical = next(
                (str(t).strip() for t in active_towers if str(t or "").strip().lower() == tower.lower()),
                None,
            )
            if not canonical:
                frappe.throw(
                    f"No existen unidades activas registradas en la Torre / Bloque '{tower}'."
                )
            self.target_tower = canonical
        else:
            self.target_tower = ""

        # Por defecto: Común -> aplica reserva (1), Extraordinario -> no aplica reserva (0) si viene sin especificar
        if self.apply_reserve_fund is None or self.apply_reserve_fund == "":
            self.apply_reserve_fund = 1 if self.expense_type == "Común" else 0
        else:
            self.apply_reserve_fund = 1 if int(self.apply_reserve_fund) else 0

    def _validate_amounts(self) -> None:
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

    def _validate_fund_execution(self) -> None:
        self.charge_to_fund = 1 if int(self.charge_to_fund or 0) else 0
        self.exclude_from_settlement = 1 if int(self.exclude_from_settlement or 0) else 0

        if self.charge_to_fund:
            if not self.fund:
                frappe.throw("Debes seleccionar un Fondo del Condominio cuando el gasto es con cargo a fondo.")
            fund_row = frappe.db.get_value(
                "Condominium Fund",
                self.fund,
                ["fund_name", "status", "accounting_balance_usd"],
                as_dict=True,
            )
            if not fund_row:
                frappe.throw(f"El fondo '{self.fund}' no existe.")
            if fund_row["status"] != "Activo":
                frappe.throw(f"El fondo '{fund_row['fund_name']}' no está activo.")
            if self.exclude_from_settlement and self.docstatus == 0:
                avail = quantize_money(to_decimal(fund_row.get("accounting_balance_usd") or 0))
                req = quantize_money(to_decimal(self.amount_usd or 0))
                if avail < req:
                    frappe.throw(
                        f"Saldo contable insuficiente en el fondo '{fund_row['fund_name']}' "
                        f"(disponible: US$ {avail:.2f}, requerido: US$ {req:.2f})."
                    )

    def _validate_reimbursement(self) -> None:
        self.is_reimbursement = 1 if int(self.is_reimbursement or 0) else 0
        if not self.is_reimbursement:
            self.reimbursement_unit = None
            self.reimbursement_person_name = ""
            self.reimbursement_mode = ""
            return

        if not self.reimbursement_unit:
            frappe.throw("Debes seleccionar la unidad del propietario para un gasto de reembolso.")
        if not frappe.db.exists("Condominium Unit", self.reimbursement_unit):
            frappe.throw(f"La unidad de reembolso '{self.reimbursement_unit}' no existe.")

        mode = (self.reimbursement_mode or "").strip()
        if mode not in VALID_REIMBURSEMENT_MODES:
            frappe.throw("El modo de reembolso debe ser 'Tesorería' o 'Saldo a Favor'.")
        self.reimbursement_mode = mode

        if not (self.reimbursement_person_name or "").strip():
            owners = get_active_owners_map([self.reimbursement_unit]).get(self.reimbursement_unit, [])
            unit_code = frappe.db.get_value("Condominium Unit", self.reimbursement_unit, "unit_code") or self.reimbursement_unit
            owner_label = format_owners_label(owners)
            self.reimbursement_person_name = f"{owner_label} ({unit_code})" if owner_label else f"Propietario {unit_code}"
        else:
            self.reimbursement_person_name = self.reimbursement_person_name.strip()

    def _validate_deferred_schedule(self) -> None:
        self.is_deferred = 1 if int(self.is_deferred or 0) else 0
        if not self.is_deferred:
            self.installment_count = 1
            self.set("installments", [])
            return

        if self.exclude_from_settlement:
            frappe.throw(
                "Un gasto excluido del recibo mensual (cargo a fondo) no puede diferirse en cuotas de cierre mensual."
            )

        existing_rows = list(self.get("installments") or [])
        if existing_rows:
            try:
                validated = validate_deferred_installments(
                    total_usd=self.amount_usd,
                    rows=[
                        {
                            "period_key": r.period_key,
                            "amount_usd": r.amount_usd,
                        }
                        for r in existing_rows
                    ],
                )
            except ValueError as exc:
                frappe.throw(str(exc))
            self.installment_count = len(validated)
            self.set("installments", [])
            for item in validated:
                self.append(
                    "installments",
                    {
                        "installment_number": item.installment_number,
                        "installment_total": item.installment_total,
                        "period_key": item.period_key,
                        "amount_usd": float(item.amount_usd),
                        "settled_in": None,
                    },
                )
        else:
            count = int(self.installment_count or 0)
            try:
                generated = build_deferred_installment_schedule(
                    total_usd=self.amount_usd,
                    start_period_key=self.period_key,
                    installment_count=count,
                )
            except ValueError as exc:
                frappe.throw(str(exc))
            self.installment_count = len(generated)
            self.set("installments", [])
            for item in generated:
                self.append(
                    "installments",
                    {
                        "installment_number": item.installment_number,
                        "installment_total": item.installment_total,
                        "period_key": item.period_key,
                        "amount_usd": float(item.amount_usd),
                        "settled_in": None,
                    },
                )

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
        amount: float | str | None = None,
        movement_date: str | None = None,
        exchange_rate: float | str | None = None,
        reference_number: str | None = None,
        receipt_s3_key: str | None = None,
        notes: str | None = None,
        settle_in_ves_full: bool = False,
    ) -> Document:
        """Registra un abono parcial o pago total (en USD o VES) del gasto contra una Treasury Account."""
        if self.docstatus != 1:
            frappe.throw("El gasto debe estar sometido (docstatus=1) antes de registrar pagos o abonos.")
        if int(self.is_reimbursement or 0) and self.reimbursement_mode == "Saldo a Favor":
            frappe.throw(
                "Este gasto ya fue liquidado acreditando Saldo a Favor a la unidad del propietario; no admite egresos de tesorería."
            )
        linked_payroll_run = frappe.db.get_value(
            "Condominium Payroll Run",
            {"generated_expense": self.name, "docstatus": 1},
            "name",
        )
        if linked_payroll_run:
            frappe.throw(
                f"Este gasto fue generado por la corrida de nómina {linked_payroll_run}. "
                "Registra el pago neto a trabajadores y los aportes parafiscales (IVSS/RPE/FAOV) desde el módulo de Nómina para evitar pagos duplicados."
            )

        acc_name = treasury_account or self.treasury_account
        if not acc_name:
            frappe.throw("Debe indicar la cuenta de tesorería (treasury_account) para pagar el gasto.")

        acc = frappe.db.get_value(
            "Treasury Account",
            acc_name,
            ["account_name", "currency", "status"],
            as_dict=True,
        )
        if not acc:
            frappe.throw(f"La cuenta de tesorería '{acc_name}' no existe.")
        if acc["status"] != "Activa":
            frappe.throw(f"La cuenta de tesorería '{acc['account_name']}' está inactiva.")

        current_state = recalculate_expense_payment_state(self.name)
        outstanding_usd = to_decimal(current_state.get("outstanding_usd", self.amount_usd))

        resolved_date = movement_date or self.expense_date
        rate_val = exchange_rate
        if acc["currency"] == "VES" and (not rate_val or to_decimal(rate_val) <= ZERO):
            latest = get_latest_exchange_rate(resolved_date)
            if latest:
                rate_val = latest["rate"]

        use_ves_fx_settlement = bool(settle_in_ves_full)
        if use_ves_fx_settlement:
            if (self.original_currency or "USD").upper() != "VES":
                frappe.throw("Solo las facturas registradas originalmente en VES admiten liquidación con diferencial cambiario.")
            if acc["currency"] != "VES":
                frappe.throw("Para liquidar una factura VES con diferencial cambiario debes pagar desde una cuenta en VES.")

        try:
            calc = compute_disbursement_usd(
                amount=amount,
                account_currency=acc["currency"],
                exchange_rate=rate_val,
                outstanding_usd=outstanding_usd,
                settle_in_ves_full=use_ves_fx_settlement,
            )
        except ValueError as exc:
            frappe.throw(str(exc))

        note_text = (notes or "").strip()
        if not note_text:
            prefix = "Pago total" if calc.applied_usd == quantize_money(outstanding_usd) else "Abono parcial"
            if int(self.is_reimbursement or 0):
                note_text = f"Reembolso ({prefix.lower()}) a {self.reimbursement_person_name or self.reimbursement_unit} · {self.name}: {self.description}"
            else:
                note_text = f"{prefix} gasto {self.name}: {self.description}"

        tm = frappe.get_doc(
            {
                "doctype": "Treasury Movement",
                "movement_date": resolved_date,
                "movement_type": "Egreso",
                "source_account": acc_name,
                "source_amount": float(calc.source_amount),
                "exchange_rate": float(calc.exchange_rate) if calc.exchange_rate is not None else 0,
                "amount_usd": float(calc.applied_usd),
                "fx_gain_loss_usd": float(calc.fx_gain_loss_usd),
                "fund": self.fund or None,
                "reference_doctype": "Condominium Expense",
                "reference_name": self.name,
                "reference_number": reference_number or self.invoice_number or "",
                "receipt_s3_key": receipt_s3_key or self.receipt_s3_key or "",
                "notes": note_text,
            }
        )
        tm.insert()
        tm.submit()

        refreshed = recalculate_expense_payment_state(self.name)
        self.paid_usd = refreshed["paid_usd"]
        self.outstanding_usd = refreshed["outstanding_usd"]
        self.payment_status = refreshed["payment_status"]
        self.treasury_account = refreshed["treasury_account"]
        self.payment_movement = refreshed["payment_movement"]
        return tm

    def on_submit(self) -> None:
        amt = quantize_money(to_decimal(self.amount_usd or 0))

        # 1. Cargo efectivo contra Fondo del Condominio (cuando no se vuelve a prorratear)
        if int(self.charge_to_fund or 0) and int(self.exclude_from_settlement or 0) and self.fund:
            fund_row = frappe.db.get_value(
                "Condominium Fund",
                self.fund,
                ["fund_name", "accounting_balance_usd"],
                as_dict=True,
            )
            avail = quantize_money(to_decimal((fund_row or {}).get("accounting_balance_usd") or 0))
            if avail < amt:
                frappe.throw(
                    f"Saldo contable insuficiente en el fondo '{(fund_row or {}).get('fund_name') or self.fund}' "
                    f"(disponible: US$ {avail:.2f}, requerido: US$ {amt:.2f})."
                )
            frappe.db.set_value(
                "Condominium Fund",
                self.fund,
                "accounting_balance_usd",
                float(quantize_money(avail - amt)),
            )

        # 2. Reembolso acreditado como Saldo a Favor en la unidad del propietario
        if int(self.is_reimbursement or 0) and self.reimbursement_mode == "Saldo a Favor":
            prev_credit = quantize_money(
                to_decimal(frappe.db.get_value("Condominium Unit", self.reimbursement_unit, "credit_balance_usd") or 0)
            )
            frappe.db.set_value(
                "Condominium Unit",
                self.reimbursement_unit,
                "credit_balance_usd",
                float(quantize_money(prev_credit + amt)),
            )
            frappe.db.set_value(
                "Condominium Expense",
                self.name,
                {
                    "paid_usd": float(amt),
                    "outstanding_usd": 0.0,
                    "payment_status": "Pagado",
                },
            )
            self.paid_usd = float(amt)
            self.outstanding_usd = 0.0
            self.payment_status = "Pagado"

        # 3. Contabilización ERPNext (partida doble)
        post_expense_journal_entry(self)

    def before_cancel(self) -> None:
        assert_accounting_period_open(self.expense_date, f"el gasto {self.name}")
        if self.settled_in:
            frappe.throw(
                f"No se puede cancelar un gasto ya liquidado en el cierre mensual {self.settled_in}."
            )
        if int(self.is_deferred or 0):
            settled_rows = [
                f"Cuota {r.installment_number}/{r.installment_total} ({r.period_key} → {r.settled_in})"
                for r in (self.get("installments") or [])
                if r.settled_in
            ]
            if settled_rows:
                frappe.throw(
                    f"No se puede cancelar este gasto diferido porque ya tiene cuotas liquidadas: {', '.join(settled_rows)}."
                )

        active_tms = frappe.get_all(
            "Treasury Movement",
            filters={
                "reference_doctype": "Condominium Expense",
                "reference_name": self.name,
                "docstatus": 1,
            },
            pluck="name",
        )
        if active_tms:
            frappe.throw(
                f"Revierta primero los {len(active_tms)} abono(s) de tesorería activos ({', '.join(active_tms)}) "
                "antes de cancelar este gasto."
            )

        if int(self.is_reimbursement or 0) and self.reimbursement_mode == "Saldo a Favor":
            amt = quantize_money(to_decimal(self.amount_usd or 0))
            curr_credit = quantize_money(
                to_decimal(frappe.db.get_value("Condominium Unit", self.reimbursement_unit, "credit_balance_usd") or 0)
            )
            if curr_credit < amt:
                unit_code = frappe.db.get_value("Condominium Unit", self.reimbursement_unit, "unit_code") or self.reimbursement_unit
                frappe.throw(
                    f"No se puede cancelar este reembolso porque el saldo a favor de la unidad {unit_code} "
                    f"ya fue consumido (disponible: US$ {curr_credit:.2f}, requerido: US$ {amt:.2f})."
                )

    def on_cancel(self) -> None:
        amt = quantize_money(to_decimal(self.amount_usd or 0))

        if int(self.charge_to_fund or 0) and int(self.exclude_from_settlement or 0) and self.fund:
            prev_bal = quantize_money(
                to_decimal(frappe.db.get_value("Condominium Fund", self.fund, "accounting_balance_usd") or 0)
            )
            frappe.db.set_value(
                "Condominium Fund",
                self.fund,
                "accounting_balance_usd",
                float(quantize_money(prev_bal + amt)),
            )

        if int(self.is_reimbursement or 0) and self.reimbursement_mode == "Saldo a Favor":
            curr_credit = quantize_money(
                to_decimal(frappe.db.get_value("Condominium Unit", self.reimbursement_unit, "credit_balance_usd") or 0)
            )
            frappe.db.set_value(
                "Condominium Unit",
                self.reimbursement_unit,
                "credit_balance_usd",
                float(quantize_money(max(ZERO, curr_credit - amt))),
            )

        cancel_linked_journal_entry("Condominium Expense", self.name, self.erpnext_journal_entry)
