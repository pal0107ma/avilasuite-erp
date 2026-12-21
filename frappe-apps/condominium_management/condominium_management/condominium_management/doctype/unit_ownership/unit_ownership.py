from __future__ import annotations

from decimal import Decimal
from typing import Any

import frappe
from frappe.model.document import Document
from frappe.utils import getdate, nowdate

from condominium_management.services.money import quantize_money, to_decimal


def get_active_owners_map(unit_codes: list[str] | None = None) -> dict[str, list[dict[str, Any]]]:
    """Devuelve mapa unit_code -> lista ordenada de propietarios activos desde el join Unit Ownership."""
    filters: dict[str, Any] = {"status": "Activo"}
    if unit_codes is not None:
        if not unit_codes:
            return {}
        filters["unit"] = ["in", list(unit_codes)]

    rows = frappe.get_all(
        "Unit Ownership",
        filters=filters,
        fields=[
            "name",
            "unit",
            "condominium_owner",
            "owner_name_snapshot",
            "owner_cedula_snapshot",
            "ownership_percent",
            "is_primary",
            "start_date",
            "notes",
        ],
        order_by="is_primary desc, ownership_percent desc, start_date asc, creation asc",
    )
    if not rows:
        return {}

    owner_ids = sorted({r["condominium_owner"] for r in rows if r.get("condominium_owner")})
    owner_details: dict[str, dict[str, Any]] = {}
    if owner_ids:
        for o in frappe.get_all(
            "Condominium Owner",
            filters={"name": ["in", owner_ids]},
            fields=["name", "full_name", "cedula", "email", "phone", "status"],
        ):
            owner_details[o["name"]] = o

    result: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        od = owner_details.get(r["condominium_owner"], {})
        result.setdefault(r["unit"], []).append(
            {
                "ownership_name": r["name"],
                "owner_id": r["condominium_owner"],
                "full_name": od.get("full_name") or r.get("owner_name_snapshot") or "",
                "cedula": od.get("cedula") or r.get("owner_cedula_snapshot") or "",
                "email": od.get("email") or "",
                "phone": od.get("phone") or "",
                "ownership_percent": float(quantize_money(r.get("ownership_percent") or 0)),
                "is_primary": int(r.get("is_primary") or 0),
                "start_date": str(r["start_date"]) if r.get("start_date") else "",
                "notes": r.get("notes") or "",
            }
        )
    return result


def format_owners_label(owners: list[dict[str, Any]] | None) -> str:
    """Genera una etiqueta legible con los propietarios activos (soporta copropietarios)."""
    if not owners:
        return ""
    names = [o["full_name"].strip() for o in owners if o.get("full_name") and o["full_name"].strip()]
    return ", ".join(names)


class UnitOwnership(Document):
    def validate(self) -> None:
        if not self.unit:
            frappe.throw("La unidad es obligatoria.")
        if not self.condominium_owner:
            frappe.throw("El propietario es obligatorio.")

        if self.status not in ("Activo", "Histórico"):
            frappe.throw("El estado de la titularidad debe ser 'Activo' o 'Histórico'.")

        pct = quantize_money(to_decimal(self.ownership_percent, "ownership_percent"))
        if pct <= Decimal("0") or pct > Decimal("100"):
            frappe.throw("El porcentaje de participación debe ser mayor a 0 y menor o igual a 100.")
        self.ownership_percent = float(pct)

        if not self.start_date:
            self.start_date = nowdate()

        owner_info = frappe.db.get_value(
            "Condominium Owner",
            self.condominium_owner,
            ["full_name", "cedula"],
            as_dict=True,
        )
        if not owner_info:
            frappe.throw(f"El propietario '{self.condominium_owner}' no existe.")
        self.owner_name_snapshot = owner_info["full_name"] or ""
        self.owner_cedula_snapshot = owner_info["cedula"] or ""

        if self.status == "Activo":
            self.end_date = None
            duplicate = frappe.db.get_value(
                "Unit Ownership",
                {
                    "unit": self.unit,
                    "condominium_owner": self.condominium_owner,
                    "status": "Activo",
                    "name": ["!=", self.name or ""],
                },
                "name",
            )
            if duplicate:
                frappe.throw(
                    f"El propietario '{self.owner_name_snapshot}' ya está vinculado activamente a la unidad {self.unit}."
                )

            other_active = frappe.get_all(
                "Unit Ownership",
                filters={
                    "unit": self.unit,
                    "status": "Activo",
                    "name": ["!=", self.name or ""],
                },
                fields=["name", "ownership_percent"],
            )
            total_pct = quantize_money(
                pct + sum((to_decimal(row["ownership_percent"]) for row in other_active), Decimal("0"))
            )
            if total_pct > Decimal("100.00"):
                frappe.throw(
                    f"La suma de participaciones activas de la unidad {self.unit} excede 100% ({total_pct}%)."
                )
        else:
            if not self.end_date:
                self.end_date = nowdate()
            if getdate(self.end_date) < getdate(self.start_date):
                frappe.throw("La fecha de fin no puede ser anterior a la fecha de inicio.")

            if (
                not self.cutoff_balance_usd
                and not self.cutoff_balance_ves
                and not self.cutoff_credit_usd
            ):
                unit_bals = frappe.db.get_value(
                    "Condominium Unit",
                    self.unit,
                    ["current_balance_usd", "current_balance_ves", "credit_balance_usd"],
                    as_dict=True,
                )
                if unit_bals:
                    self.cutoff_balance_usd = float(quantize_money(unit_bals.get("current_balance_usd") or 0))
                    self.cutoff_balance_ves = float(quantize_money(unit_bals.get("current_balance_ves") or 0))
                    self.cutoff_credit_usd = float(quantize_money(unit_bals.get("credit_balance_usd") or 0))
