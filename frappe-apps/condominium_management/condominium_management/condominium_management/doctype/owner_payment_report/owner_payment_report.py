from __future__ import annotations

import json
from typing import Any

import frappe
from frappe.model.document import Document
from frappe.utils import now_datetime, nowdate

from condominium_management.condominium_management.doctype.exchange_rate_snapshot.exchange_rate_snapshot import (
    get_latest_exchange_rate,
)
from condominium_management.services.money import ZERO, to_decimal
from condominium_management.services.owner_payments import (
    parse_target_units_json,
    validate_approval_payment_date,
    validate_owner_payment_report_input,
)


class OwnerPaymentReport(Document):
    def _resolve_target_units(self) -> list[dict[str, str]]:
        parsed = parse_target_units_json(self.target_units_json)
        if not parsed and self.unit:
            code = (
                self.unit_code_snapshot
                or frappe.db.get_value("Condominium Unit", self.unit, "unit_code")
                or self.unit
            )
            parsed = [{"unit_id": str(self.unit), "unit_code": str(code)}]
        if parsed and not self.target_units_json:
            self.target_units_json = json.dumps(parsed, ensure_ascii=False)
        return parsed

    def has_financial_details(self) -> bool:
        return bool(
            (self.treasury_account or "").strip()
            or to_decimal(self.amount_original or 0) > ZERO
            or (self.payment_method or "").strip()
        )

    def validate(self) -> None:
        if not self.unit:
            frappe.throw("La unidad es obligatoria.")
        if not self.condominium_owner:
            frappe.throw("El propietario es obligatorio.")
        if not (self.submitted_by_cedula or "").strip():
            frappe.throw("La cédula del reportante es obligatoria.")

        if self.status not in ("Borrador", "Pendiente", "Aprobado", "Rechazado", "Anulado", "Revertido"):
            frappe.throw(f"Estado de reporte inválido: {self.status!r}.")

        if not self.submitted_at:
            self.submitted_at = now_datetime()

        target_units = self._resolve_target_units()
        allowed_unit_ids = {u["unit_id"] for u in target_units if u.get("unit_id")}
        allowed_unit_ids.add(str(self.unit))

        for item in target_units:
            uid = item.get("unit_id")
            if not uid or not frappe.db.exists("Condominium Unit", uid):
                frappe.throw(f"La unidad '{uid}' indicada en el reporte no existe.")

        if self.target_notice:
            notice_row = frappe.db.get_value(
                "Condominium Notice",
                self.target_notice,
                ["unit", "docstatus"],
                as_dict=True,
            )
            if not notice_row or notice_row["docstatus"] != 1 or notice_row["unit"] not in allowed_unit_ids:
                frappe.throw("El aviso sugerido no corresponde a ninguna de las unidades seleccionadas.")

        # Estados terminales sin contabilización no requieren revalidación financiera estricta
        if self.status in ("Rechazado", "Anulado", "Revertido"):
            return

        # Modo "Solo Comprobante" en estado Borrador/Pendiente: solo requiere comprobante adjunto
        if self.status in ("Borrador", "Pendiente") and not self.has_financial_details():
            if not (self.receipt_s3_key or "").strip():
                frappe.throw("Debes adjuntar el comprobante de pago (imagen o PDF).")
            self.payment_type = (self.payment_type or "Comprobante").strip() or "Comprobante"
            self.amount_original = 0
            self.amount_usd_estimated = 0
            self.exchange_rate = 0
            self.reference_number = (self.reference_number or "").strip()
            return

        # Modo con datos financieros (al aprobar o en reportes con datos completos)
        if not self.treasury_account:
            frappe.throw("Debe seleccionar una cuenta de tesorería destino.")

        acc = frappe.db.get_value(
            "Treasury Account",
            self.treasury_account,
            ["currency", "status"],
            as_dict=True,
        )
        if not acc:
            frappe.throw(f"La cuenta de tesorería '{self.treasury_account}' no existe.")
        if acc["status"] != "Activa":
            frappe.throw(f"La cuenta de tesorería '{self.treasury_account}' está inactiva.")

        resolved_date = str(self.payment_date or "").strip()
        try:
            validate_approval_payment_date(resolved_date, str(nowdate()))
        except ValueError as exc:
            frappe.throw(str(exc))

        from condominium_management.services.erpnext_accounting import assert_accounting_period_open

        assert_accounting_period_open(resolved_date, f"el reporte de pago {self.name or ''}".strip())

        resolved_rate = self.exchange_rate
        if (self.currency or "").strip().upper() == "VES" and not resolved_rate:
            latest = get_latest_exchange_rate(resolved_date)
            if latest:
                resolved_rate = latest["rate"]

        try:
            validated = validate_owner_payment_report_input(
                payment_type=self.payment_type if self.payment_type in ("Pago Total", "Abono") else "Pago Total",
                payment_date=resolved_date,
                payment_method=self.payment_method,
                currency=self.currency,
                account_currency=acc["currency"],
                amount_original=self.amount_original,
                exchange_rate=resolved_rate,
                reference_number=self.reference_number,
                receipt_s3_key=self.receipt_s3_key,
            )
        except ValueError as exc:
            frappe.throw(str(exc))

        self.payment_type = validated.payment_type
        self.payment_method = validated.payment_method
        self.currency = validated.currency
        self.amount_original = float(validated.amount_original)
        self.exchange_rate = float(validated.exchange_rate) if validated.exchange_rate else 0
        self.amount_usd_estimated = float(validated.amount_usd_estimated)
        self.reference_number = validated.reference_number
        self.receipt_s3_key = validated.receipt_s3_key

        if self.status == "Pendiente" and self.reference_number:
            dup_payment = frappe.db.get_value(
                "Condominium Payment",
                {
                    "treasury_account": self.treasury_account,
                    "reference_number": self.reference_number,
                    "docstatus": ["!=", 2],
                },
                "name",
            )
            if dup_payment:
                frappe.throw(
                    f"Ya existe un pago contabilizado con la referencia '{self.reference_number}' "
                    f"en esta cuenta ({dup_payment})."
                )
            dup_report = frappe.db.get_value(
                "Owner Payment Report",
                {
                    "treasury_account": self.treasury_account,
                    "reference_number": self.reference_number,
                    "status": "Pendiente",
                    "name": ["!=", self.name or ""],
                },
                "name",
            )
            if dup_report:
                frappe.throw(
                    f"Ya existe un reporte pendiente de validación con la referencia '{self.reference_number}'."
                )
