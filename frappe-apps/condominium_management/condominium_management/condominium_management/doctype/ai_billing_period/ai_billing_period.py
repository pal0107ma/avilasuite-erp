from __future__ import annotations

import re

import frappe
from frappe.model.document import Document

PERIOD_KEY_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


class AIBillingPeriod(Document):
    def validate(self) -> None:
        if not PERIOD_KEY_RE.match((self.period_key or "").strip()):
            frappe.throw("El período de facturación IA debe tener formato YYYY-MM.")
        if int(self.base_tokens_limit or 0) < 0:
            frappe.throw("El cupo base de tokens no puede ser negativo.")
        if float(self.extra_budget_cap_usd or 0) < 0:
            frappe.throw("El tope de crédito adicional USD no puede ser negativo.")
