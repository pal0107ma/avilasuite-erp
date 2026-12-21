from __future__ import annotations

from decimal import Decimal

import frappe
from frappe.model.document import Document
from frappe.utils import nowdate

from condominium_management.condominium_management.doctype.condominium_settings.condominium_settings import (
    get_lottt_params_from_settings,
)
from condominium_management.condominium_management.doctype.exchange_rate_snapshot.exchange_rate_snapshot import (
    get_latest_exchange_rate,
)
from condominium_management.services.money import (
    ZERO,
    quantize_money,
    quantize_rate,
    to_decimal,
    validate_period_key,
    ves_to_usd,
)
from condominium_management.services.payroll import (
    PayrollConceptInput,
    PayrollRunResult,
    WorkerPayrollInput,
    calculate_payroll_run,
)
from condominium_management.services.refs import resolve_worker_id


def resolve_payroll_fund(settings=None) -> str | None:
    doc = settings or frappe.get_single("Condominium Settings")
    if doc.get("default_payroll_fund"):
        status = frappe.db.get_value("Condominium Fund", doc.default_payroll_fund, "status")
        if status == "Activo":
            return doc.default_payroll_fund
    return frappe.db.get_value(
        "Condominium Fund", {"fund_type": "Prestaciones", "status": "Activo"}, "name"
    )


def build_worker_payroll_inputs(worker_codes: list[str] | None = None) -> list[WorkerPayrollInput]:
    filters: dict = {"status": "Activo"}
    if worker_codes:
        resolved_ids = [resolve_worker_id(c) for c in worker_codes if c]
        filters["name"] = ["in", resolved_ids]

    worker_names = frappe.get_all(
        "Condominium Worker", filters=filters, pluck="name", order_by="worker_code asc"
    )
    if not worker_names:
        return []

    catalog_rows = frappe.get_all(
        "Payroll Concept",
        filters={"is_active": 1},
        fields=[
            "name",
            "concept_code",
            "concept_name",
            "concept_type",
            "calc_mode",
            "default_currency",
            "default_rate_or_amount",
            "affects_integral_salary",
        ],
    )
    catalog = {r["name"]: r for r in catalog_rows}

    inputs: list[WorkerPayrollInput] = []
    for w_name in worker_names:
        w = frappe.get_doc("Condominium Worker", w_name)
        assigned: list[PayrollConceptInput] = []
        for row in w.concepts or []:
            if not int(row.is_active or 0):
                continue
            cat = catalog.get(row.concept)
            if not cat:
                continue
            override_val = to_decimal(row.rate_or_amount or 0)
            eff_val = override_val if override_val > ZERO else to_decimal(cat["default_rate_or_amount"] or 0)
            assigned.append(
                PayrollConceptInput(
                    concept_code=cat["concept_code"],
                    concept_name=cat["concept_name"],
                    concept_type=cat["concept_type"],
                    calc_mode=cat["calc_mode"],
                    currency=(row.currency or cat["default_currency"] or "USD"),
                    rate_or_amount=eff_val,
                    affects_integral_salary=bool(cat["affects_integral_salary"]),
                    prorate_by_frequency=bool(int(row.prorate_by_frequency if row.prorate_by_frequency is not None else 1)),
                )
            )
        inputs.append(
            WorkerPayrollInput(
                worker_code=w.worker_code,
                full_name=w.full_name,
                position=w.position,
                hire_date=str(w.hire_date),
                salary_currency=w.salary_currency,
                base_salary_monthly=to_decimal(w.base_salary_monthly),
                cestaticket_monthly_usd=to_decimal(w.cestaticket_monthly_usd or 0),
                profit_sharing_days_override=int(w.profit_sharing_days_override or 0),
                concepts=tuple(assigned),
            )
        )
    return inputs


def compute_payroll_run_preview_for_site(
    period_key: str,
    pay_frequency: str = "Quincenal",
    as_of_date: str | None = None,
    exchange_rate_usd_ves: float | str | None = None,
    worker_codes: list[str] | None = None,
    include_employer_contributions_in_expense: bool = True,
    include_provisions_in_expense: bool = False,
) -> tuple[PayrollRunResult, dict]:
    validate_period_key(period_key)
    resolved_date = as_of_date or nowdate()

    rate_source = "Manual"
    if exchange_rate_usd_ves is None or exchange_rate_usd_ves == "" or to_decimal(exchange_rate_usd_ves) <= ZERO:
        latest = get_latest_exchange_rate(resolved_date)
        if not latest:
            frappe.throw(
                "No se encontró una tasa USD/VES vigente para calcular la nómina. "
                "Registra un Exchange Rate Snapshot o envía exchange_rate_usd_ves."
            )
        exchange_rate_usd_ves = latest["rate"]
        rate_source = latest["source"]

    settings = frappe.get_single("Condominium Settings")
    params = get_lottt_params_from_settings(settings)
    workers = build_worker_payroll_inputs(worker_codes=worker_codes)
    if not workers:
        frappe.throw("No existen trabajadores activos para calcular la corrida de nómina.")

    try:
        result = calculate_payroll_run(
            period_key=period_key.strip(),
            pay_frequency=pay_frequency,
            as_of_date=resolved_date,
            exchange_rate_usd_ves=exchange_rate_usd_ves,
            workers=workers,
            params=params,
            include_employer_contributions_in_expense=bool(include_employer_contributions_in_expense),
            include_provisions_in_expense=bool(include_provisions_in_expense),
        )
    except ValueError as exc:
        frappe.throw(str(exc))

    return result, {"as_of_date": resolved_date, "exchange_rate_source": rate_source}


class CondominiumPayrollRun(Document):
    def validate(self) -> None:
        try:
            validate_period_key(self.period_key)
        except ValueError as exc:
            frappe.throw(str(exc))

        self.period_key = self.period_key.strip()
        if str(self.end_date) < str(self.start_date):
            frappe.throw("La fecha fin no puede ser anterior a la fecha inicio.")

        dup = frappe.db.get_value(
            "Condominium Payroll Run",
            {
                "period_key": self.period_key,
                "period_sequence": self.period_sequence,
                "docstatus": ["!=", 2],
                "name": ["!=", self.name],
            },
            "name",
        )
        if dup:
            frappe.throw(
                f"Ya existe una corrida de nómina activa para {self.period_key} ({self.period_sequence}): {dup}."
            )

        if self.docstatus == 0:
            self._populate_preview()

    def _populate_preview(self) -> None:
        selected_codes = [row.worker for row in (self.lines or []) if row.worker] or None
        result, meta = compute_payroll_run_preview_for_site(
            period_key=self.period_key,
            pay_frequency=self.pay_frequency,
            as_of_date=str(self.end_date or self.payment_date or nowdate()),
            exchange_rate_usd_ves=self.exchange_rate_usd_ves or None,
            worker_codes=selected_codes,
            include_employer_contributions_in_expense=bool(
                int(self.include_employer_contributions_in_expense if self.include_employer_contributions_in_expense is not None else 1)
            ),
            include_provisions_in_expense=bool(int(self.include_provisions_in_expense or 0)),
        )
        self.exchange_rate_usd_ves = float(quantize_rate(result.exchange_rate_usd_ves))
        self.exchange_rate_source = meta["exchange_rate_source"]

        self.total_earnings_usd = float(result.total_earnings_usd)
        self.total_deductions_usd = float(result.total_deductions_usd)
        self.total_net_pay_usd = float(result.total_net_pay_usd)
        self.total_net_pay_ves = float(result.total_net_pay_ves)
        self.total_employer_contributions_usd = float(result.total_employer_contributions_usd)
        self.total_provisions_usd = float(result.total_provisions_usd)
        self.total_condominium_cost_usd = float(result.total_condominium_cost_usd)
        self.paid_usd = 0.0
        self.outstanding_pay_usd = float(result.total_net_pay_usd)
        self.payment_status = "Pendiente"

        self.set("lines", [])
        worker_rows = frappe.get_all(
            "Condominium Worker",
            filters={"worker_code": ["in", [s.worker_code for s in result.slips]]},
            fields=["name", "worker_code"],
        )
        code_to_id = {r["worker_code"]: r["name"] for r in worker_rows}
        for slip in result.slips:
            self.append(
                "lines",
                {
                    "worker": code_to_id[slip.worker_code],
                    "worker_name": slip.full_name,
                    "position_snapshot": slip.position,
                    "gross_earnings_usd": float(slip.gross_earnings_usd),
                    "total_deductions_usd": float(slip.total_deductions_usd),
                    "net_pay_usd": float(slip.net_pay_usd),
                    "net_pay_ves": float(slip.net_pay_ves),
                    "employer_contributions_usd": float(slip.employer_contributions_usd),
                    "provisions_usd": float(slip.total_provisions_usd),
                },
            )

    def on_submit(self) -> None:
        if not self.lines:
            frappe.throw("No se puede aprobar una corrida de nómina sin trabajadores.")

        worker_ids = [row.worker for row in self.lines]
        result, _ = compute_payroll_run_preview_for_site(
            period_key=self.period_key,
            pay_frequency=self.pay_frequency,
            as_of_date=str(self.end_date or self.payment_date or nowdate()),
            exchange_rate_usd_ves=self.exchange_rate_usd_ves,
            worker_codes=worker_ids,
            include_employer_contributions_in_expense=bool(int(self.include_employer_contributions_in_expense or 0)),
            include_provisions_in_expense=bool(int(self.include_provisions_in_expense or 0)),
        )
        slip_by_worker_code = {s.worker_code: s for s in result.slips}
        id_to_code = {
            r["name"]: r["worker_code"]
            for r in frappe.get_all(
                "Condominium Worker", filters={"name": ["in", worker_ids]}, fields=["name", "worker_code"]
            )
        }

        # 1. Emitir y someter recibos individuales + acreditar provisiones por trabajador
        for line in self.lines:
            calc = slip_by_worker_code[id_to_code[line.worker]]
            slip_doc = frappe.get_doc(
                {
                    "doctype": "Condominium Payroll Slip",
                    "payroll_run": self.name,
                    "period_key": self.period_key,
                    "pay_frequency": self.pay_frequency,
                    "worker": line.worker,
                    "worker_name": calc.full_name,
                    "position_snapshot": calc.position,
                    "start_date": self.start_date,
                    "end_date": self.end_date,
                    "payment_date": self.payment_date,
                    "exchange_rate_usd_ves": float(result.exchange_rate_usd_ves),
                    "daily_base_salary_usd": float(calc.daily_base_salary_usd),
                    "daily_integral_salary_usd": float(calc.daily_integral_salary_usd),
                    "gross_earnings_usd": float(calc.gross_earnings_usd),
                    "total_deductions_usd": float(calc.total_deductions_usd),
                    "net_pay_usd": float(calc.net_pay_usd),
                    "net_pay_ves": float(calc.net_pay_ves),
                    "employer_contributions_usd": float(calc.employer_contributions_usd),
                    "vacation_provision_usd": float(calc.vacation_provision_usd),
                    "profit_sharing_provision_usd": float(calc.profit_sharing_provision_usd),
                    "paid_usd": 0.0,
                    "outstanding_usd": float(calc.net_pay_usd),
                    "payment_status": "Pendiente",
                    "items": [
                        {
                            "concept": it.concept_code,
                            "concept_name": it.concept_name,
                            "concept_type": it.concept_type,
                            "currency": it.currency,
                            "amount_original": float(it.amount_original),
                            "amount_usd": float(it.amount_usd),
                            "amount_ves": float(it.amount_ves),
                            "affects_integral_salary": 1 if it.affects_integral_salary else 0,
                        }
                        for it in calc.items
                    ],
                }
            )
            slip_doc.insert()
            slip_doc.submit()
            frappe.db.set_value("Condominium Payroll Run Line", line.name, "slip", slip_doc.name)

            w_vals = frappe.db.get_value(
                "Condominium Worker",
                line.worker,
                ["accumulated_vacation_provision_usd", "accumulated_profit_sharing_provision_usd"],
                as_dict=True,
            )
            new_vac = quantize_money(
                to_decimal(w_vals["accumulated_vacation_provision_usd"]) + calc.vacation_provision_usd
            )
            new_ps = quantize_money(
                to_decimal(w_vals["accumulated_profit_sharing_provision_usd"]) + calc.profit_sharing_provision_usd
            )
            frappe.db.set_value(
                "Condominium Worker",
                line.worker,
                {
                    "accumulated_vacation_provision_usd": float(new_vac),
                    "accumulated_profit_sharing_provision_usd": float(new_ps),
                },
            )

        # 2. Acreditar provisión contable en el Fondo de Prestaciones si existe
        payroll_fund = resolve_payroll_fund()
        if payroll_fund and result.total_provisions_usd > ZERO:
            prev_acc = to_decimal(
                frappe.db.get_value("Condominium Fund", payroll_fund, "accounting_balance_usd")
            )
            frappe.db.set_value(
                "Condominium Fund",
                payroll_fund,
                "accounting_balance_usd",
                float(quantize_money(prev_acc + result.total_provisions_usd)),
            )

        # 3. Generar y someter automáticamente el Condominium Expense del período para Monthly Settlement
        if result.total_condominium_cost_usd > ZERO:
            exp = frappe.get_doc(
                {
                    "doctype": "Condominium Expense",
                    "period_key": self.period_key,
                    "expense_date": self.payment_date or self.end_date,
                    "expense_type": "Común",
                    "category": (self.expense_category or "Nómina").strip() or "Nómina",
                    "description": f"Nómina {self.period_key} ({self.period_sequence}) · {self.name}",
                    "supplier_name": "Nómina Personal Condominio",
                    "invoice_number": self.name,
                    "original_currency": "USD",
                    "original_amount": float(result.total_condominium_cost_usd),
                    "exchange_rate": float(result.exchange_rate_usd_ves),
                    "notes": f"Generado automáticamente desde {self.name}. Desembolso gestionado vía pay_payroll_run.",
                }
            )
            exp.insert()
            exp.submit()
            frappe.db.set_value("Condominium Payroll Run", self.name, "generated_expense", exp.name)
            self.generated_expense = exp.name

    def register_disbursement(
        self,
        treasury_account: str,
        amount_original: float | str | None = None,
        movement_date: str | None = None,
        reference_number: str | None = None,
        worker_code: str | None = None,
        exchange_rate: float | str | None = None,
    ) -> Document:
        """Registra desembolso separado (total o parcial, USD o VES) contra Treasury Account."""
        if self.docstatus != 1:
            frappe.throw("La corrida de nómina debe estar aprobada (docstatus=1) antes de desembolsar.")
        if not treasury_account:
            frappe.throw("Debe indicar la cuenta de tesorería (treasury_account).")

        acc = frappe.db.get_value(
            "Treasury Account", treasury_account, ["currency", "status"], as_dict=True
        )
        if not acc:
            frappe.throw(f"La cuenta de tesorería '{treasury_account}' no existe.")
        if acc["status"] != "Activa":
            frappe.throw(f"La cuenta de tesorería '{treasury_account}' está inactiva.")

        rate = to_decimal(exchange_rate or self.exchange_rate_usd_ves)
        if rate <= ZERO:
            latest = get_latest_exchange_rate(movement_date or str(self.payment_date))
            if latest:
                rate = to_decimal(latest["rate"])

        run_outstanding = quantize_money(
            to_decimal(frappe.db.get_value("Condominium Payroll Run", self.name, "outstanding_pay_usd"))
        )
        if run_outstanding <= ZERO:
            frappe.throw(f"La corrida de nómina {self.name} ya fue desembolsada en su totalidad.")

        target_slip = None
        max_usd = run_outstanding
        if worker_code:
            w_id = resolve_worker_id(worker_code)
            slip_name = frappe.db.get_value(
                "Condominium Payroll Slip",
                {"payroll_run": self.name, "worker": w_id, "docstatus": 1},
                "name",
            )
            if not slip_name:
                frappe.throw(f"No existe recibo aprobado para el trabajador {worker_code} en {self.name}.")
            target_slip = frappe.get_doc("Condominium Payroll Slip", slip_name)
            max_usd = quantize_money(to_decimal(target_slip.outstanding_usd))
            if max_usd <= ZERO:
                frappe.throw(f"El recibo {target_slip.name} ({w_code}) ya está pagado.")

        if amount_original is None or amount_original == "":
            if acc["currency"] == "USD":
                amt_orig = max_usd
                paid_usd_delta = max_usd
            else:
                if rate <= ZERO:
                    frappe.throw("Se requiere tasa USD/VES para desembolsar nómina en VES.")
                amt_orig = quantize_money(max_usd * rate)
                paid_usd_delta = max_usd
        else:
            amt_orig = quantize_money(to_decimal(amount_original, "amount_original"))
            if amt_orig <= ZERO:
                frappe.throw("El monto a desembolsar debe ser mayor a cero.")
            if acc["currency"] == "USD":
                paid_usd_delta = amt_orig
            else:
                if rate <= ZERO:
                    frappe.throw("Se requiere tasa USD/VES para desembolsar nómina en VES.")
                paid_usd_delta = ves_to_usd(amt_orig, rate)

        if paid_usd_delta > quantize_money(max_usd + Decimal("0.01")):
            frappe.throw(
                f"El desembolso ({paid_usd_delta} USD) excede el saldo pendiente ({max_usd} USD)."
            )
        # Ajustar diferencia de redondeo de 1 centavo al liquidar exacto
        if paid_usd_delta > max_usd:
            paid_usd_delta = max_usd

        tm = frappe.get_doc(
            {
                "doctype": "Treasury Movement",
                "movement_date": movement_date or self.payment_date or nowdate(),
                "movement_type": "Egreso",
                "source_account": treasury_account,
                "source_amount": float(amt_orig),
                "exchange_rate": float(quantize_rate(rate)) if rate > ZERO else 0,
                "reference_doctype": "Condominium Payroll Run",
                "reference_name": self.name,
                "reference_number": reference_number or "",
                "notes": (
                    f"Pago nómina {self.name} - trabajador {target_slip.worker}"
                    if target_slip
                    else f"Pago nómina {self.name} ({self.period_key} {self.period_sequence})"
                ),
            }
        )
        tm.insert()
        tm.submit()

        if target_slip:
            new_s_paid = quantize_money(to_decimal(target_slip.paid_usd) + paid_usd_delta)
            new_s_out = quantize_money(max(ZERO, to_decimal(target_slip.net_pay_usd) - new_s_paid))
            new_s_status = "Pagado" if new_s_out == ZERO else "Parcial"
            frappe.db.set_value(
                "Condominium Payroll Slip",
                target_slip.name,
                {
                    "paid_usd": float(new_s_paid),
                    "outstanding_usd": float(new_s_out),
                    "payment_status": new_s_status,
                },
            )

        prev_run_paid = to_decimal(frappe.db.get_value("Condominium Payroll Run", self.name, "paid_usd"))
        new_run_paid = quantize_money(prev_run_paid + paid_usd_delta)
        new_run_out = quantize_money(max(ZERO, to_decimal(self.total_net_pay_usd) - new_run_paid))
        new_run_status = "Pagado" if new_run_out == ZERO else "Parcial"
        frappe.db.set_value(
            "Condominium Payroll Run",
            self.name,
            {
                "paid_usd": float(new_run_paid),
                "outstanding_pay_usd": float(new_run_out),
                "payment_status": new_run_status,
            },
        )

        # Si el pago global cubrió el 100% de la corrida, marcar todos los recibos abiertos como Pagados
        if not target_slip and new_run_out == ZERO:
            open_slips = frappe.get_all(
                "Condominium Payroll Slip",
                filters={"payroll_run": self.name, "docstatus": 1, "outstanding_usd": [">", 0]},
                fields=["name", "net_pay_usd"],
            )
            for s in open_slips:
                frappe.db.set_value(
                    "Condominium Payroll Slip",
                    s["name"],
                    {
                        "paid_usd": float(quantize_money(s["net_pay_usd"])),
                        "outstanding_usd": 0.0,
                        "payment_status": "Pagado",
                    },
                )

        return tm

    def before_cancel(self) -> None:
        if self.generated_expense:
            settled_in = frappe.db.get_value("Condominium Expense", self.generated_expense, "settled_in")
            if settled_in:
                frappe.throw(
                    f"No se puede cancelar la nómina {self.name}: su gasto ({self.generated_expense}) "
                    f"ya fue liquidado en el cierre mensual {settled_in}."
                )

        active_tms = frappe.get_all(
            "Treasury Movement",
            filters={
                "reference_doctype": "Condominium Payroll Run",
                "reference_name": self.name,
                "docstatus": 1,
            },
            pluck="name",
        )
        if active_tms:
            frappe.throw(
                f"No se puede cancelar la nómina {self.name} porque tiene desembolsos activos "
                f"en tesorería ({', '.join(active_tms)}). Cancélalos primero."
            )

    def on_cancel(self) -> None:
        # 1. Cancelar gasto generado si sigue sometido
        if self.generated_expense:
            exp_status = frappe.db.get_value("Condominium Expense", self.generated_expense, "docstatus")
            if exp_status == 1:
                frappe.get_doc("Condominium Expense", self.generated_expense).cancel()

        # 2. Cancelar recibos y revertir provisiones de trabajadores
        slips = frappe.get_all(
            "Condominium Payroll Slip",
            filters={"payroll_run": self.name, "docstatus": 1},
            fields=["name", "worker", "vacation_provision_usd", "profit_sharing_provision_usd"],
        )
        total_prov_revert = ZERO
        for s in slips:
            frappe.get_doc("Condominium Payroll Slip", s["name"]).cancel()
            vac = quantize_money(to_decimal(s["vacation_provision_usd"]))
            ps = quantize_money(to_decimal(s["profit_sharing_provision_usd"]))
            total_prov_revert = quantize_money(total_prov_revert + vac + ps)

            w_vals = frappe.db.get_value(
                "Condominium Worker",
                s["worker"],
                ["accumulated_vacation_provision_usd", "accumulated_profit_sharing_provision_usd"],
                as_dict=True,
            )
            frappe.db.set_value(
                "Condominium Worker",
                s["worker"],
                {
                    "accumulated_vacation_provision_usd": float(
                        quantize_money(max(ZERO, to_decimal(w_vals["accumulated_vacation_provision_usd"]) - vac))
                    ),
                    "accumulated_profit_sharing_provision_usd": float(
                        quantize_money(max(ZERO, to_decimal(w_vals["accumulated_profit_sharing_provision_usd"]) - ps))
                    ),
                },
            )

        payroll_fund = resolve_payroll_fund()
        if payroll_fund and total_prov_revert > ZERO:
            prev_acc = to_decimal(
                frappe.db.get_value("Condominium Fund", payroll_fund, "accounting_balance_usd")
            )
            frappe.db.set_value(
                "Condominium Fund",
                payroll_fund,
                "accounting_balance_usd",
                float(quantize_money(prev_acc - total_prov_revert)),
            )

        frappe.db.set_value("Condominium Payroll Run", self.name, "payment_status", "Anulado")
