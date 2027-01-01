from __future__ import annotations

import frappe
from frappe.model.document import Document

from condominium_management.services.money import quantize_rate, to_decimal


class ExchangeRateSnapshot(Document):
    def validate(self) -> None:
        self.from_currency = "USD"
        self.to_currency = "VES"
        rate_dec = to_decimal(self.rate, "rate")
        if rate_dec <= 0:
            frappe.throw("La tasa de cambio USD/VES debe ser mayor a cero.")
        self.rate = float(quantize_rate(rate_dec))

    def after_insert(self) -> None:
        from condominium_management.services.erpnext_accounting import sync_currency_exchange_to_erpnext

        sync_currency_exchange_to_erpnext(self.rate_date, self.rate)


def get_latest_exchange_rate(as_of_date: str | None = None) -> dict | None:
    """Devuelve la tasa USD->VES más reciente registrada hasta as_of_date."""
    filters: dict = {"from_currency": "USD", "to_currency": "VES"}
    if as_of_date:
        filters["rate_date"] = ["<=", as_of_date]

    rows = frappe.get_all(
        "Exchange Rate Snapshot",
        filters=filters,
        fields=["name", "rate_date", "rate", "source"],
        order_by="rate_date desc, creation desc",
        limit=1,
    )
    return rows[0] if rows else None
