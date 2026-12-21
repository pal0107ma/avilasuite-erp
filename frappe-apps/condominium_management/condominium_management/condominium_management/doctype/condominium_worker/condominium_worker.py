from __future__ import annotations

from decimal import Decimal

import frappe
from frappe.model.document import Document

from condominium_management.condominium_management.doctype.exchange_rate_snapshot.exchange_rate_snapshot import (
    get_latest_exchange_rate,
)
from condominium_management.services.money import quantize_money, to_decimal, ves_to_usd
from condominium_management.services.validators import (
    normalize_cedula,
    normalize_email,
    normalize_phone,
)


class CondominiumWorker(Document):
    def validate(self) -> None:
        self.worker_code = (self.worker_code or "").strip().upper()
        if not self.worker_code:
            frappe.throw("El código del trabajador es obligatorio.")

        duplicate_code = frappe.db.get_value(
            "Condominium Worker",
            {"worker_code": self.worker_code, "name": ["!=", self.name or ""]},
            "name",
        )
        if duplicate_code:
            frappe.throw(f"Ya existe un trabajador registrado con el código {self.worker_code}.")
        self.full_name = (self.full_name or "").strip()
        if not self.full_name:
            frappe.throw("El nombre completo del trabajador es obligatorio.")
        try:
            self.cedula = normalize_cedula(self.cedula)
            self.email = normalize_email(self.email, required=False)
            self.phone = normalize_phone(self.phone, required=False)
        except ValueError as exc:
            frappe.throw(str(exc))

        duplicate_cedula = frappe.db.get_value(
            "Condominium Worker",
            {"cedula": self.cedula, "name": ["!=", self.name or ""]},
            "name",
        )
        if duplicate_cedula:
            frappe.throw(
                f"Ya existe un trabajador registrado con la cédula {self.cedula} ({duplicate_cedula})."
            )
        self.position = (self.position or "").strip()

        base = to_decimal(self.base_salary_monthly, "base_salary_monthly")
        if base <= 0:
            frappe.throw("El salario base mensual debe ser mayor a cero.")
        self.base_salary_monthly = float(quantize_money(base))

        ct = to_decimal(self.cestaticket_monthly_usd or 0, "cestaticket_monthly_usd")
        if ct < 0:
            frappe.throw("El cestaticket mensual no puede ser negativo.")
        self.cestaticket_monthly_usd = float(quantize_money(ct))

        if self.profit_sharing_days_override and int(self.profit_sharing_days_override) < 0:
            frappe.throw("Los días de utilidades no pueden ser negativos.")

        if self.termination_date and str(self.termination_date) < str(self.hire_date):
            frappe.throw("La fecha de egreso no puede ser anterior a la fecha de ingreso.")

    def after_insert(self) -> None:
        rate_val = 0
        if self.salary_currency == "VES":
            latest = get_latest_exchange_rate(str(self.hire_date))
            if latest:
                rate_val = latest["rate"]
        frappe.get_doc(
            {
                "doctype": "Worker Salary History",
                "worker": self.name,
                "effective_date": self.hire_date,
                "salary_currency": self.salary_currency,
                "previous_salary_monthly": 0,
                "new_salary_monthly": self.base_salary_monthly,
                "exchange_rate_usd_ves": rate_val,
                "reason": "Salario Inicial",
            }
        ).insert()

    def get_base_monthly_usd(
        self,
        exchange_rate_usd_ves: float | str | Decimal | None = None,
        as_of_date: str | None = None,
    ) -> Decimal:
        base = quantize_money(to_decimal(self.base_salary_monthly))
        if self.salary_currency == "USD":
            return base
        rate_val = exchange_rate_usd_ves
        if not rate_val:
            latest = get_latest_exchange_rate(as_of_date)
            if latest:
                rate_val = latest["rate"]
        if not rate_val or to_decimal(rate_val) <= 0:
            frappe.throw(
                f"Se requiere tasa USD/VES para convertir el salario en VES del trabajador {self.name}."
            )
        return ves_to_usd(base, rate_val)

    def change_salary(
        self,
        new_salary_monthly: float | str,
        effective_date: str,
        salary_currency: str | None = None,
        exchange_rate_usd_ves: float | str | None = None,
        reason: str = "Ajuste Salarial",
        notes: str = "",
    ) -> Document:
        new_sal = to_decimal(new_salary_monthly, "new_salary_monthly")
        if new_sal <= 0:
            frappe.throw("El nuevo salario mensual debe ser mayor a cero.")
        prev_sal = quantize_money(to_decimal(self.base_salary_monthly))
        target_currency = (salary_currency or self.salary_currency).strip().upper()
        if target_currency not in ("USD", "VES"):
            frappe.throw(f"Moneda salarial inválida: {target_currency}")

        hist = frappe.get_doc(
            {
                "doctype": "Worker Salary History",
                "worker": self.name,
                "effective_date": effective_date,
                "salary_currency": target_currency,
                "previous_salary_monthly": float(prev_sal),
                "new_salary_monthly": float(quantize_money(new_sal)),
                "exchange_rate_usd_ves": exchange_rate_usd_ves or 0,
                "reason": reason or "Ajuste Salarial",
                "notes": notes or "",
            }
        )
        hist.insert()

        self.salary_currency = target_currency
        self.base_salary_monthly = float(quantize_money(new_sal))
        self.save()
        return hist
