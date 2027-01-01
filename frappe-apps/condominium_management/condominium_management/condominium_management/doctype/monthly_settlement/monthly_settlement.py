from __future__ import annotations

import frappe
from frappe.model.document import Document
from frappe.utils import add_days, nowdate

from condominium_management.condominium_management.doctype.exchange_rate_snapshot.exchange_rate_snapshot import (
    get_latest_exchange_rate,
)
from condominium_management.condominium_management.doctype.unit_ownership.unit_ownership import (
    format_owners_label,
    get_active_owners_map,
)
from condominium_management.services.aliquot import calculate_aliquots_by_area
from condominium_management.services.erpnext_accounting import (
    assert_accounting_period_open,
    cancel_linked_journal_entry,
    post_settlement_journal_entry,
)
from condominium_management.services.money import (
    ZERO,
    quantize_money,
    quantize_rate,
    to_decimal,
    validate_period_key,
)
from condominium_management.services.settlement_engine import (
    SettlementConfigInput,
    SettlementExpenseInput,
    SettlementPreviewResult,
    SettlementUnitInput,
    calculate_monthly_settlement,
)


def _collect_settleable_expense_rows(period_key: str) -> tuple[list[dict], list[dict]]:
    """Recopila gastos directos + cuotas diferidas pendientes del periodo, y gastos excluidos (cargo a fondo)."""
    cleaned_period = period_key.strip()

    # 1. Gastos directos no diferidos y no excluidos del recibo
    direct_rows = frappe.get_all(
        "Condominium Expense",
        filters={
            "period_key": cleaned_period,
            "docstatus": 1,
            "settled_in": ["in", ["", None]],
            "is_deferred": 0,
            "exclude_from_settlement": 0,
        },
        fields=[
            "name",
            "expense_date",
            "description",
            "expense_type",
            "allocation_basis",
            "target_tower",
            "apply_reserve_fund",
            "category",
            "target_unit",
            "original_currency",
            "original_amount",
            "amount_usd",
        ],
        order_by="expense_date asc, name asc",
    )

    combined: list[dict] = []
    for row in direct_rows:
        combined.append(
            {
                "name": row["name"],
                "expense_installment": None,
                "installment_label": "",
                "expense_date": str(row.get("expense_date") or ""),
                "description": row["description"],
                "expense_type": row["expense_type"],
                "allocation_basis": row.get("allocation_basis") or "Alícuota",
                "target_tower": row.get("target_tower") or "",
                "apply_reserve_fund": (
                    int(row["apply_reserve_fund"])
                    if row.get("apply_reserve_fund") is not None
                    else (1 if row["expense_type"] == "Común" else 0)
                ),
                "category": row.get("category") or "",
                "target_unit": row.get("target_unit"),
                "original_currency": row.get("original_currency") or "USD",
                "original_amount": row.get("original_amount"),
                "amount_usd": row["amount_usd"],
            }
        )

    # 2. Cuotas diferidas correspondientes a este periodo
    installment_rows = frappe.get_all(
        "Condominium Expense Installment",
        filters={
            "parenttype": "Condominium Expense",
            "period_key": cleaned_period,
            "settled_in": ["in", ["", None]],
        },
        fields=[
            "name",
            "parent",
            "installment_number",
            "installment_total",
            "period_key",
            "amount_usd",
        ],
        order_by="parent asc, installment_number asc",
    )
    if installment_rows:
        parent_names = sorted({r["parent"] for r in installment_rows if r.get("parent")})
        parents = frappe.get_all(
            "Condominium Expense",
            filters={
                "name": ["in", parent_names],
                "docstatus": 1,
                "is_deferred": 1,
                "exclude_from_settlement": 0,
            },
            fields=[
                "name",
                "expense_date",
                "description",
                "expense_type",
                "allocation_basis",
                "target_tower",
                "apply_reserve_fund",
                "category",
                "target_unit",
            ],
        )
        parent_map = {p["name"]: p for p in parents}
        for inst in installment_rows:
            parent = parent_map.get(inst["parent"])
            if not parent:
                continue
            label = f"Cuota {inst['installment_number']}/{inst['installment_total']}"
            combined.append(
                {
                    "name": parent["name"],
                    "expense_installment": inst["name"],
                    "installment_label": label,
                    "expense_date": str(parent.get("expense_date") or ""),
                    "description": f"{parent['description']} ({label})",
                    "expense_type": parent["expense_type"],
                    "allocation_basis": parent.get("allocation_basis") or "Alícuota",
                    "target_tower": parent.get("target_tower") or "",
                    "apply_reserve_fund": (
                        int(parent["apply_reserve_fund"])
                        if parent.get("apply_reserve_fund") is not None
                        else (1 if parent["expense_type"] == "Común" else 0)
                    ),
                    "category": parent.get("category") or "",
                    "target_unit": parent.get("target_unit"),
                    "original_currency": "USD",
                    "original_amount": inst["amount_usd"],
                    "amount_usd": inst["amount_usd"],
                }
            )

    combined.sort(key=lambda r: (r["expense_date"], r["name"], r["installment_label"]))

    # 3. Gastos del periodo excluidos del recibo por cargo a fondo (informativo)
    excluded_rows = frappe.get_all(
        "Condominium Expense",
        filters={
            "period_key": cleaned_period,
            "docstatus": 1,
            "exclude_from_settlement": 1,
        },
        fields=["name", "description", "supplier_name", "fund", "charge_to_fund", "amount_usd"],
        order_by="expense_date asc, name asc",
    )
    return combined, excluded_rows


def compute_settlement_preview_for_site(
    period_key: str,
    exchange_rate_usd_ves: float | str | None = None,
    reserve_fund_percent: float | str | None = None,
    closing_date: str | None = None,
) -> tuple[SettlementPreviewResult, list[dict], dict]:
    """Recopila unidades activas + gastos pendientes y ejecuta el motor determinista Decimal."""
    validate_period_key(period_key)
    settings = frappe.get_single("Condominium Settings")
    resolved_closing_date = closing_date or nowdate()

    rate_source = "Manual"
    rate_date = resolved_closing_date
    if exchange_rate_usd_ves is None or exchange_rate_usd_ves == "":
        latest = get_latest_exchange_rate(resolved_closing_date)
        if not latest:
            frappe.throw(
                "No se encontró una tasa USD/VES vigente. Registra un Exchange Rate Snapshot o envía exchange_rate_usd_ves."
            )
        exchange_rate_usd_ves = latest["rate"]
        rate_source = latest["source"]
        rate_date = str(latest["rate_date"])

    resolved_reserve_pct = (
        settings.reserve_fund_percent
        if reserve_fund_percent is None or reserve_fund_percent == ""
        else reserve_fund_percent
    )
    tolerance = settings.aliquot_tolerance if settings.aliquot_tolerance is not None else "0.0100"

    unit_rows = frappe.get_all(
        "Condominium Unit",
        filters={"status": "Activa"},
        fields=["name", "unit_code", "tower_block", "area_m2"],
        order_by="unit_code asc",
    )
    expense_rows, excluded_rows = _collect_settleable_expense_rows(period_key)

    unit_code_to_id = {row["unit_code"]: row["name"] for row in unit_rows}
    unit_id_to_code = {row["name"]: row["unit_code"] for row in unit_rows}

    aliquots_by_unit = (
        calculate_aliquots_by_area(
            [(row["unit_code"], to_decimal(row["area_m2"], "area_m2")) for row in unit_rows]
        )
        if unit_rows
        else {}
    )
    owners_by_unit = get_active_owners_map([row["name"] for row in unit_rows])

    units = [
        SettlementUnitInput(
            unit_code=row["unit_code"],
            aliquot_percent=aliquots_by_unit[row["unit_code"]],
            owner_snapshot=format_owners_label(owners_by_unit.get(row["name"])),
            tower_block=str(row.get("tower_block") or "").strip(),
        )
        for row in unit_rows
    ]
    expenses = [
        SettlementExpenseInput(
            expense_id=(
                f"{row['name']} ({row['installment_label']})"
                if row.get("installment_label")
                else row["name"]
            ),
            description=row["description"],
            expense_type=row["expense_type"],
            category=row.get("category") or "",
            target_unit=unit_id_to_code.get(row["target_unit"], row["target_unit"])
            if row.get("target_unit")
            else None,
            original_currency=row.get("original_currency") or "USD",
            original_amount=to_decimal(row.get("original_amount")),
            amount_usd=to_decimal(row["amount_usd"]),
            allocation_basis=row.get("allocation_basis") or "Alícuota",
            target_tower=row.get("target_tower") or None,
            apply_reserve_fund=bool(int(row.get("apply_reserve_fund") or 0)),
            installment_label=row.get("installment_label") or "",
        )
        for row in expense_rows
    ]

    config = SettlementConfigInput(
        period_key=period_key.strip(),
        exchange_rate_usd_ves=to_decimal(exchange_rate_usd_ves),
        reserve_fund_percent=to_decimal(resolved_reserve_pct),
        aliquot_tolerance=to_decimal(tolerance),
    )

    try:
        preview = calculate_monthly_settlement(units=units, expenses=expenses, config=config)
    except ValueError as exc:
        frappe.throw(str(exc))

    excluded_total_usd = quantize_money(
        sum((to_decimal(r.get("amount_usd") or 0) for r in excluded_rows), ZERO)
    )
    deferred_installments_count = sum(1 for r in expense_rows if r.get("expense_installment"))

    meta = {
        "closing_date": resolved_closing_date,
        "due_date": add_days(resolved_closing_date, int(settings.due_days or 10)),
        "exchange_rate_source": rate_source,
        "exchange_rate_date": rate_date,
        "unit_code_to_id": unit_code_to_id,
        "excluded_fund_expense_count": len(excluded_rows),
        "excluded_fund_expense_total_usd": str(excluded_total_usd),
        "deferred_installments_count": deferred_installments_count,
    }
    return preview, expense_rows, meta


class MonthlySettlement(Document):
    def validate(self) -> None:
        try:
            year, month = validate_period_key(self.period_key)
        except ValueError as exc:
            frappe.throw(str(exc))

        self.period_key = self.period_key.strip()
        self.year = year
        self.month = month

        if not self.closing_date:
            self.closing_date = nowdate()

        # Previene duplicidad de cierres no cancelados para el mismo periodo
        existing = frappe.db.get_value(
            "Monthly Settlement",
            {"period_key": self.period_key, "docstatus": ["!=", 2], "name": ["!=", self.name]},
            "name",
        )
        if existing:
            frappe.throw(f"Ya existe un cierre mensual activo para el periodo {self.period_key} ({existing}).")

        if self.docstatus == 0:
            self.populate_preview()

    def populate_preview(self) -> None:
        assert_accounting_period_open(self.closing_date, f"el cierre mensual {self.period_key}")
        preview, expense_rows, meta = compute_settlement_preview_for_site(
            period_key=self.period_key,
            exchange_rate_usd_ves=self.exchange_rate_usd_ves,
            reserve_fund_percent=self.reserve_fund_percent,
            closing_date=self.closing_date,
        )

        if not self.due_date:
            self.due_date = meta["due_date"]
        self.exchange_rate_usd_ves = float(quantize_rate(preview.exchange_rate_usd_ves))
        if not self.exchange_rate_source:
            self.exchange_rate_source = meta["exchange_rate_source"]
        if not self.exchange_rate_date:
            self.exchange_rate_date = meta["exchange_rate_date"]
        self.reserve_fund_percent = float(preview.reserve_fund_percent)
        self.total_aliquot_percent = float(preview.total_aliquot_percent)

        self.common_expenses_usd = float(preview.common_expenses_usd)
        self.reserve_contribution_usd = float(preview.reserve_contribution_usd)
        self.exclusive_expenses_usd = float(preview.exclusive_expenses_usd)
        self.grand_total_usd = float(preview.grand_total_usd)
        self.grand_total_ves = float(preview.grand_total_ves)

        self.set("expenses", [])
        for row in expense_rows:
            self.append(
                "expenses",
                {
                    "expense": row["name"],
                    "expense_installment": row.get("expense_installment") or "",
                    "installment_label": row.get("installment_label") or "",
                    "expense_type": row["expense_type"],
                    "allocation_basis": row.get("allocation_basis") or "Alícuota",
                    "target_tower": row.get("target_tower") or "",
                    "apply_reserve_fund": int(row.get("apply_reserve_fund") or 0),
                    "category": row.get("category") or "",
                    "target_unit": row.get("target_unit"),
                    "description": row["description"],
                    "original_currency": row.get("original_currency") or "USD",
                    "original_amount": float(quantize_money(row.get("original_amount"))),
                    "amount_usd": float(quantize_money(row["amount_usd"])),
                },
            )

        self.set("lines", [])
        unit_code_to_id = meta.get("unit_code_to_id") or {}
        for line in preview.lines:
            self.append(
                "lines",
                {
                    "unit": unit_code_to_id[line.unit_code],
                    "owner_snapshot": line.owner_snapshot,
                    "aliquot_percent": float(line.aliquot_percent),
                    "common_share_usd": float(line.common_share_usd),
                    "reserve_share_usd": float(line.reserve_share_usd),
                    "exclusive_charges_usd": float(line.exclusive_charges_usd),
                    "rounding_adjustment_usd": float(line.rounding_adjustment_usd),
                    "total_usd": float(line.total_usd),
                    "total_ves": float(line.total_ves),
                },
            )

    def on_submit(self) -> None:
        if not self.expenses or not self.lines:
            frappe.throw("No se puede emitir un cierre mensual sin gastos ni cuotas calculadas.")

        # 1. Bloquear gastos (o cuotas diferidas individuales) contra doble liquidación
        for exp_row in self.expenses:
            inst_name = (getattr(exp_row, "expense_installment", None) or "").strip()
            if inst_name:
                already_settled = frappe.db.get_value(
                    "Condominium Expense Installment", inst_name, "settled_in"
                )
                if already_settled and already_settled != self.name:
                    frappe.throw(
                        f"La cuota {exp_row.installment_label or inst_name} del gasto {exp_row.expense} "
                        f"ya fue liquidada en otro cierre ({already_settled})."
                    )
                frappe.db.set_value("Condominium Expense Installment", inst_name, "settled_in", self.name)
            else:
                already_settled = frappe.db.get_value("Condominium Expense", exp_row.expense, "settled_in")
                if already_settled and already_settled != self.name:
                    frappe.throw(
                        f"El gasto {exp_row.expense} ya fue liquidado en otro cierre ({already_settled})."
                    )
                frappe.db.set_value("Condominium Expense", exp_row.expense, "settled_in", self.name)

        # 2. Emitir avisos inmutables por unidad y actualizar saldo ligado a la unidad (LPH)
        for line in self.lines:
            unit_code_snap = frappe.db.get_value("Condominium Unit", line.unit, "unit_code") or ""
            notice = frappe.get_doc(
                {
                    "doctype": "Condominium Notice",
                    "settlement": self.name,
                    "period_key": self.period_key,
                    "unit": line.unit,
                    "unit_code_snapshot": unit_code_snap,
                    "owner_snapshot": line.owner_snapshot,
                    "issue_date": self.closing_date,
                    "due_date": self.due_date,
                    "exchange_rate_usd_ves": self.exchange_rate_usd_ves,
                    "aliquot_percent": line.aliquot_percent,
                    "common_share_usd": line.common_share_usd,
                    "reserve_share_usd": line.reserve_share_usd,
                    "exclusive_charges_usd": line.exclusive_charges_usd,
                    "rounding_adjustment_usd": line.rounding_adjustment_usd,
                    "total_usd": line.total_usd,
                    "total_ves": line.total_ves,
                    "outstanding_usd": line.total_usd,
                    "status": "Emitido",
                }
            )
            notice.insert()
            notice.submit()
            frappe.db.set_value("Monthly Settlement Line", line.name, "notice", notice.name)

            current_usd = to_decimal(
                frappe.db.get_value("Condominium Unit", line.unit, "current_balance_usd")
            )
            current_ves = to_decimal(
                frappe.db.get_value("Condominium Unit", line.unit, "current_balance_ves")
            )
            frappe.db.set_value(
                "Condominium Unit",
                line.unit,
                {
                    "current_balance_usd": float(quantize_money(current_usd + to_decimal(line.total_usd))),
                    "current_balance_ves": float(quantize_money(current_ves + to_decimal(line.total_ves))),
                },
            )

            # 2b. Si la unidad posee saldo a favor (credit_balance_usd > 0), aplicarlo automáticamente al nuevo aviso
            avail_credit = quantize_money(
                to_decimal(frappe.db.get_value("Condominium Unit", line.unit, "credit_balance_usd"))
            )
            notice_total = quantize_money(to_decimal(line.total_usd))
            if avail_credit > 0 and notice_total > 0:
                apply_amt = min(avail_credit, notice_total)
                credit_pay = frappe.get_doc(
                    {
                        "doctype": "Condominium Payment",
                        "unit": line.unit,
                        "payment_date": self.closing_date,
                        "payment_method": "Saldo a Favor",
                        "currency": "USD",
                        "amount_original": float(apply_amt),
                        "exchange_rate": self.exchange_rate_usd_ves,
                        "allocation_mode": "Manual",
                        "allocations": [{"notice": notice.name, "allocated_usd": float(apply_amt)}],
                        "auto_applied_settlement": self.name,
                        "notes": f"Aplicación automática de saldo a favor en cierre {self.period_key}",
                    }
                )
                credit_pay.insert()
                credit_pay.submit()

        # 3. Acreditar provisión contable al Fondo de Reserva por defecto (distinto del efectivo)
        reserve_amount = to_decimal(self.reserve_contribution_usd)
        if reserve_amount > 0:
            default_reserve = frappe.db.get_value(
                "Condominium Fund", {"is_default_reserve": 1, "status": "Activo"}, "name"
            )
            if default_reserve:
                prev_bal = to_decimal(
                    frappe.db.get_value("Condominium Fund", default_reserve, "accounting_balance_usd")
                )
                frappe.db.set_value(
                    "Condominium Fund",
                    default_reserve,
                    "accounting_balance_usd",
                    float(quantize_money(prev_bal + reserve_amount)),
                )

        # 4. Contabilizar cierre mensual en ERPNext (Debe CxC / Haber Cuotas + Fondo Reserva)
        post_settlement_journal_entry(self)

        # 5. Encolar generación de PDFs inmutables en MinIO en segundo plano (sin envío de correos)
        frappe.enqueue(
            "condominium_management.services.notice_pdf.generate_settlement_notice_pdfs",
            settlement_name=self.name,
            queue="long",
            enqueue_after_commit=True,
        )

    def before_cancel(self) -> None:
        assert_accounting_period_open(self.closing_date, f"el cierre mensual {self.name}")
        auto_pay_names = frappe.get_all(
            "Condominium Payment",
            filters={"auto_applied_settlement": self.name, "docstatus": 1},
            pluck="name",
        )
        auto_by_notice: dict[str, object] = {}
        if auto_pay_names:
            alloc_rows = frappe.get_all(
                "Condominium Payment Allocation",
                filters={"parent": ["in", auto_pay_names]},
                fields=["notice", "allocated_usd"],
            )
            for row in alloc_rows:
                prev = to_decimal(auto_by_notice.get(row["notice"], 0))
                auto_by_notice[row["notice"]] = quantize_money(prev + to_decimal(row["allocated_usd"]))

        notices = frappe.get_all(
            "Condominium Notice",
            filters={"settlement": self.name, "docstatus": 1},
            fields=["name", "total_usd", "outstanding_usd"],
        )
        for n in notices:
            paid = quantize_money(to_decimal(n["total_usd"]) - to_decimal(n["outstanding_usd"]))
            auto_amt = quantize_money(to_decimal(auto_by_notice.get(n["name"], 0)))
            if paid > auto_amt:
                frappe.throw(
                    f"No se puede cancelar el cierre {self.name} porque el aviso {n['name']} ya registra pagos."
                )

    def on_cancel(self) -> None:
        # 1. Cancelar primero pagos automáticos de 'Saldo a Favor' creados por este mismo cierre
        auto_credit_payments = frappe.get_all(
            "Condominium Payment",
            filters={"auto_applied_settlement": self.name, "docstatus": 1},
            pluck="name",
        )
        for pay_name in auto_credit_payments:
            frappe.get_doc("Condominium Payment", pay_name).cancel()

        notices = frappe.get_all(
            "Condominium Notice",
            filters={"settlement": self.name, "docstatus": 1},
            fields=["name", "unit", "total_usd", "total_ves", "outstanding_usd", "status"],
        )
        for n in notices:
            if n["status"] in ("Parcial", "Pagado") or quantize_money(n["outstanding_usd"]) != quantize_money(
                n["total_usd"]
            ):
                frappe.throw(
                    f"No se puede cancelar el cierre {self.name} porque el aviso {n['name']} ya registra pagos."
                )

        for n in notices:
            notice_doc = frappe.get_doc("Condominium Notice", n["name"])
            notice_doc.cancel()
            current_usd = to_decimal(frappe.db.get_value("Condominium Unit", n["unit"], "current_balance_usd"))
            current_ves = to_decimal(frappe.db.get_value("Condominium Unit", n["unit"], "current_balance_ves"))
            frappe.db.set_value(
                "Condominium Unit",
                n["unit"],
                {
                    "current_balance_usd": float(quantize_money(current_usd - to_decimal(n["total_usd"]))),
                    "current_balance_ves": float(quantize_money(current_ves - to_decimal(n["total_ves"]))),
                },
            )

        for exp_row in self.expenses:
            inst_name = (getattr(exp_row, "expense_installment", None) or "").strip()
            if inst_name:
                frappe.db.set_value("Condominium Expense Installment", inst_name, "settled_in", None)
            else:
                frappe.db.set_value("Condominium Expense", exp_row.expense, "settled_in", None)

        reserve_amount = to_decimal(self.reserve_contribution_usd)
        if reserve_amount > 0:
            default_reserve = frappe.db.get_value(
                "Condominium Fund", {"is_default_reserve": 1, "status": "Activo"}, "name"
            )
            if default_reserve:
                prev_bal = to_decimal(
                    frappe.db.get_value("Condominium Fund", default_reserve, "accounting_balance_usd")
                )
                frappe.db.set_value(
                    "Condominium Fund",
                    default_reserve,
                    "accounting_balance_usd",
                    float(quantize_money(prev_bal - reserve_amount)),
                )

        cancel_linked_journal_entry("Monthly Settlement", self.name, self.erpnext_journal_entry)
