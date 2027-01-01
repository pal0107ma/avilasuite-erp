from __future__ import annotations

import json

import frappe
from frappe.model.document import Document

from condominium_management.services.erpnext_accounting import (
    assert_accounting_period_open,
    cancel_linked_journal_entry,
    post_opening_balance_batch_journal_entry,
)
from condominium_management.services.money import (
    ZERO,
    quantize_money,
    quantize_rate,
    to_decimal,
    usd_to_ves,
)
from condominium_management.services.opening_import import validate_opening_payload


class OpeningBalanceBatch(Document):
    def validate(self) -> None:
        self.batch_key = (self.batch_key or "").strip().upper()
        if not self.batch_key:
            frappe.throw("batch_key es obligatorio.")
        assert_accounting_period_open(self.cutoff_date, f"el lote de apertura {self.batch_key}")

        rate = to_decimal(self.exchange_rate_usd_ves, "exchange_rate_usd_ves")
        if rate <= 0:
            frappe.throw("La tasa USD/VES de corte debe ser mayor a cero.")
        self.exchange_rate_usd_ves = float(quantize_rate(rate))

        try:
            raw = json.loads(self.payload_json or "{}")
        except json.JSONDecodeError as exc:
            frappe.throw(f"payload_json no es un JSON válido: {exc}")

        settings = frappe.get_single("Condominium Settings")
        tolerance = settings.aliquot_tolerance if settings.aliquot_tolerance is not None else "0.0100"

        validation = validate_opening_payload(
            units=raw.get("units"),
            accounts=raw.get("accounts"),
            funds=raw.get("funds"),
            aliquot_tolerance=tolerance,
            auto_calculate_aliquots=bool(self.auto_calculate_aliquots),
        )
        if not validation.valid:
            frappe.throw("\n".join(validation.errors))

        self.total_units_receivable_usd = float(validation.total_units_receivable_usd)
        self.total_units_credit_usd = float(validation.total_units_credit_usd)
        self.total_treasury_usd = float(validation.total_treasury_usd)
        self.total_treasury_ves = float(validation.total_treasury_ves)

        self.payload_json = json.dumps(
            {
                "units": list(validation.units),
                "accounts": list(validation.accounts),
                "funds": list(validation.funds),
            },
            ensure_ascii=False,
        )

    def on_submit(self) -> None:
        payload = json.loads(self.payload_json)
        rate = to_decimal(self.exchange_rate_usd_ves)

        # 1. Crear/actualizar fondos (clave UUIDv7, búsqueda por fund_name único)
        fund_name_to_id: dict[str, str] = {}
        for f in payload.get("funds", []):
            fund_id = frappe.db.get_value("Condominium Fund", {"fund_name": f["fund_name"]}, "name")
            if not fund_id:
                fdoc = frappe.get_doc(
                    {
                        "doctype": "Condominium Fund",
                        "fund_name": f["fund_name"],
                        "fund_type": f["fund_type"],
                        "is_default_reserve": f["is_default_reserve"],
                        "accounting_balance_usd": float(to_decimal(f["accounting_balance_usd"])),
                        "available_cash_usd": float(to_decimal(f["available_cash_usd"])),
                        "available_cash_ves": float(to_decimal(f["available_cash_ves"])),
                        "status": "Activo",
                    }
                )
                fdoc.insert()
                fund_id = fdoc.name
            fund_name_to_id[f["fund_name"]] = str(fund_id)

        # 2. Crear cuentas de tesorería y movimientos 'Saldo Inicial'
        for a in payload.get("accounts", []):
            acc_id = frappe.db.get_value("Treasury Account", {"account_name": a["account_name"]}, "name")
            if not acc_id:
                linked_fund_id = None
                if a.get("fund"):
                    linked_fund_id = fund_name_to_id.get(a["fund"]) or frappe.db.get_value(
                        "Condominium Fund", {"fund_name": a["fund"]}, "name"
                    )
                adoc = frappe.get_doc(
                    {
                        "doctype": "Treasury Account",
                        "account_name": a["account_name"],
                        "account_type": a["account_type"],
                        "currency": a["currency"],
                        "bank_name": a["bank_name"],
                        "account_number": a["account_number"],
                        "holder_name": a["holder_name"],
                        "fund": linked_fund_id,
                        "status": "Activa",
                    }
                )
                adoc.insert()
                acc_id = adoc.name

            opening_bal = quantize_money(to_decimal(a["opening_balance"]))
            if opening_bal > ZERO:
                tm = frappe.get_doc(
                    {
                        "doctype": "Treasury Movement",
                        "movement_date": self.cutoff_date,
                        "movement_type": "Saldo Inicial",
                        "destination_account": acc_id,
                        "destination_amount": float(opening_bal),
                        "exchange_rate": float(rate),
                        "reference_doctype": "Opening Balance Batch",
                        "reference_name": self.name,
                        "notes": f"Saldo inicial lote {self.name}",
                    }
                )
                tm.insert()
                tm.submit()

        # 3. Crear unidades, propietarios + vínculo join, avisos de saldo de corte y créditos iniciales
        for u in payload.get("units", []):
            code = u["unit_code"]
            unit_id = frappe.db.get_value("Condominium Unit", {"unit_code": code}, "name")
            if not unit_id:
                udoc = frappe.get_doc(
                    {
                        "doctype": "Condominium Unit",
                        "unit_code": code,
                        "tower_block": u["tower_block"],
                        "floor": u["floor"],
                        "area_m2": float(to_decimal(u["area_m2"])),
                        "status": "Activa",
                    }
                )
                udoc.insert()
                unit_id = udoc.name

            owner_name = (u.get("owner_name") or "").strip()
            owner_cedula = (u.get("owner_cedula") or "").strip().upper()
            if owner_name and owner_cedula:
                owner_id = frappe.db.get_value("Condominium Owner", {"cedula": owner_cedula}, "name")
                if not owner_id:
                    owner_doc = frappe.get_doc(
                        {
                            "doctype": "Condominium Owner",
                            "full_name": owner_name,
                            "cedula": owner_cedula,
                            "email": u.get("owner_email") or "",
                            "phone": u.get("owner_phone") or "",
                            "status": "Activo",
                        }
                    )
                    owner_doc.insert()
                    owner_id = owner_doc.name

                if not frappe.db.exists(
                    "Unit Ownership",
                    {"unit": unit_id, "condominium_owner": owner_id, "status": "Activo"},
                ):
                    frappe.get_doc(
                        {
                            "doctype": "Unit Ownership",
                            "unit": unit_id,
                            "condominium_owner": owner_id,
                            "status": "Activo",
                            "ownership_percent": 100,
                            "is_primary": 1,
                            "start_date": self.cutoff_date,
                        }
                    ).insert()

            debt_usd = quantize_money(to_decimal(u["opening_debt_usd"]))
            credit_usd = quantize_money(to_decimal(u["opening_credit_usd"]))

            if debt_usd > ZERO:
                debt_ves = usd_to_ves(debt_usd, rate)
                notice = frappe.get_doc(
                    {
                        "doctype": "Condominium Notice",
                        "is_opening_balance": 1,
                        "opening_batch": self.name,
                        "period_key": f"OPENING-{self.cutoff_date}",
                        "unit": unit_id,
                        "unit_code_snapshot": code,
                        "owner_snapshot": u["owner_name"],
                        "issue_date": self.cutoff_date,
                        "due_date": self.cutoff_date,
                        "exchange_rate_usd_ves": float(rate),
                        "aliquot_percent": float(to_decimal(u["aliquot_percent"])),
                        "common_share_usd": float(debt_usd),
                        "reserve_share_usd": 0,
                        "exclusive_charges_usd": 0,
                        "rounding_adjustment_usd": 0,
                        "total_usd": float(debt_usd),
                        "total_ves": float(debt_ves),
                        "outstanding_usd": float(debt_usd),
                        "status": "Emitido",
                    }
                )
                notice.insert()
                notice.submit()

                prev_usd = to_decimal(
                    frappe.db.get_value("Condominium Unit", unit_id, "current_balance_usd")
                )
                prev_ves = to_decimal(
                    frappe.db.get_value("Condominium Unit", unit_id, "current_balance_ves")
                )
                frappe.db.set_value(
                    "Condominium Unit",
                    unit_id,
                    {
                        "current_balance_usd": float(quantize_money(prev_usd + debt_usd)),
                        "current_balance_ves": float(quantize_money(prev_ves + debt_ves)),
                    },
                )

            if credit_usd > ZERO:
                prev_credit = to_decimal(
                    frappe.db.get_value("Condominium Unit", unit_id, "credit_balance_usd")
                )
                frappe.db.set_value(
                    "Condominium Unit",
                    unit_id,
                    "credit_balance_usd",
                    float(quantize_money(prev_credit + credit_usd)),
                )

        # 4. Contabilizar CxC iniciales, Saldos a Favor y Fondos en ERPNext contra 3.1.02
        post_opening_balance_batch_journal_entry(self, fund_name_to_id=fund_name_to_id)

    def before_cancel(self) -> None:
        assert_accounting_period_open(self.cutoff_date, f"el lote de apertura {self.name}")
        payload = json.loads(self.payload_json)

        # 1. Verificar que ningún aviso de apertura haya recibido pagos
        notices = frappe.get_all(
            "Condominium Notice",
            filters={"opening_batch": self.name, "docstatus": 1},
            fields=["name", "total_usd", "outstanding_usd", "status"],
        )
        for n in notices:
            if n["status"] in ("Parcial", "Pagado") or quantize_money(n["outstanding_usd"]) != quantize_money(
                n["total_usd"]
            ):
                frappe.throw(
                    f"No se puede cancelar el lote {self.name} porque el saldo inicial {n['name']} ya registra pagos."
                )

        # 2. Verificar saldos a favor no consumidos
        for u in payload.get("units", []):
            credit_usd = quantize_money(to_decimal(u["opening_credit_usd"]))
            if credit_usd > ZERO:
                unit_id = frappe.db.get_value("Condominium Unit", {"unit_code": u["unit_code"]}, "name")
                if not unit_id:
                    continue
                curr_credit = quantize_money(
                    to_decimal(frappe.db.get_value("Condominium Unit", unit_id, "credit_balance_usd"))
                )
                if curr_credit < credit_usd:
                    frappe.throw(
                        f"No se puede cancelar {self.name}: el saldo a favor inicial de {u['unit_code']} ya fue consumido."
                    )

    def on_cancel(self) -> None:
        payload = json.loads(self.payload_json)
        notices = frappe.get_all(
            "Condominium Notice",
            filters={"opening_batch": self.name, "docstatus": 1},
            fields=["name", "unit", "total_usd", "total_ves"],
        )

        # 1. Revertir avisos de apertura y saldos de unidades
        for n in notices:
            frappe.get_doc("Condominium Notice", n["name"]).cancel()
            prev_usd = to_decimal(frappe.db.get_value("Condominium Unit", n["unit"], "current_balance_usd"))
            prev_ves = to_decimal(frappe.db.get_value("Condominium Unit", n["unit"], "current_balance_ves"))
            frappe.db.set_value(
                "Condominium Unit",
                n["unit"],
                {
                    "current_balance_usd": float(quantize_money(prev_usd - to_decimal(n["total_usd"]))),
                    "current_balance_ves": float(quantize_money(prev_ves - to_decimal(n["total_ves"]))),
                },
            )

        for u in payload.get("units", []):
            credit_usd = quantize_money(to_decimal(u["opening_credit_usd"]))
            if credit_usd > ZERO:
                unit_id = frappe.db.get_value("Condominium Unit", {"unit_code": u["unit_code"]}, "name")
                if not unit_id:
                    continue
                curr_credit = to_decimal(
                    frappe.db.get_value("Condominium Unit", unit_id, "credit_balance_usd")
                )
                frappe.db.set_value(
                    "Condominium Unit",
                    unit_id,
                    "credit_balance_usd",
                    float(quantize_money(curr_credit - credit_usd)),
                )

        # 4. Revertir movimientos de tesorería de apertura
        tms = frappe.get_all(
            "Treasury Movement",
            filters={
                "reference_doctype": "Opening Balance Batch",
                "reference_name": self.name,
                "docstatus": 1,
            },
            pluck="name",
        )
        for tm_name in tms:
            frappe.get_doc("Treasury Movement", tm_name).cancel()

        # 5. Cancelar asiento contable de apertura (CxC / Saldos a Favor / Fondos)
        cancel_linked_journal_entry(
            "Opening Balance Batch",
            self.name,
            getattr(self, "erpnext_journal_entry", None),
        )
