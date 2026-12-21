"""Hooks de instalación de condominium_management."""

from __future__ import annotations

import frappe


def ensure_currencies() -> None:
    """Asegura que USD y VES existan y estén habilitadas en el DocType Currency."""
    currencies = [
        {
            "currency_name": "USD",
            "symbol": "$",
            "symbol_on_right": 0,
            "fraction": "Cent",
            "fraction_units": 100,
            "smallest_currency_fraction_value": 0.01,
            "number_format": "#,###.##",
            "enabled": 1,
        },
        {
            "currency_name": "VES",
            "symbol": "Bs.",
            "symbol_on_right": 0,
            "fraction": "Céntimo",
            "fraction_units": 100,
            "smallest_currency_fraction_value": 0.01,
            "number_format": "#.###,##",
            "enabled": 1,
        },
    ]

    for spec in currencies:
        name = spec["currency_name"]
        if frappe.db.exists("Currency", name):
            if not frappe.db.get_value("Currency", name, "enabled"):
                frappe.db.set_value("Currency", name, "enabled", 1)
        else:
            doc = frappe.get_doc({"doctype": "Currency", **spec})
            doc.insert(ignore_permissions=True)


def ensure_venezuela_timezone() -> None:
    """Configura America/Caracas por defecto en sitios recién creados si aún están en UTC o vacíos."""
    current_tz = frappe.db.get_single_value("System Settings", "time_zone")
    if not current_tz or current_tz in {"UTC", "Etc/UTC"}:
        frappe.db.set_single_value("System Settings", "time_zone", "America/Caracas")


def before_install() -> None:
    ensure_currencies()
    ensure_venezuela_timezone()
