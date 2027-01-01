from __future__ import annotations

from typing import Any

import frappe
from frappe.model.document import Document

from condominium_management.services.validators import (
    normalize_email,
    normalize_owner_document,
    normalize_phone,
)


def check_owner_deletable(owner_id: str) -> dict[str, Any]:
    """Determina si un propietario puede eliminarse (0 vínculos activos e históricos)."""
    active_count = int(
        frappe.db.count("Unit Ownership", {"condominium_owner": owner_id, "status": "Activo"}) or 0
    )
    historic_count = int(
        frappe.db.count("Unit Ownership", {"condominium_owner": owner_id, "status": "Histórico"}) or 0
    )
    custody_count = int(
        frappe.db.count("Treasury Account", {"custodian_owner": owner_id}) or 0
    )
    reports_count = int(
        frappe.db.count(
            "Owner Payment Report",
            {"condominium_owner": owner_id, "status": ["!=", "Borrador"]},
        )
        or 0
    )

    if active_count > 0:
        return {
            "can_delete": False,
            "reason": (
                f"No se puede eliminar porque está vinculado activamente a {active_count} unidad(es). "
                "Desvincúlalo primero desde el detalle de la unidad o márcalo como Inactivo."
            ),
            "active_links_count": active_count,
            "historic_links_count": historic_count,
        }
    if historic_count > 0:
        return {
            "can_delete": False,
            "reason": (
                f"No se puede eliminar porque posee {historic_count} registro(s) en el historial de titularidad (LPH). "
                "Márcalo como Inactivo para conservar la auditoría."
            ),
            "active_links_count": active_count,
            "historic_links_count": historic_count,
        }
    if custody_count > 0:
        return {
            "can_delete": False,
            "reason": (
                f"No se puede eliminar porque figura como custodio de {custody_count} cuenta(s) de tesorería. "
                "Reasigna o desvincula la custodia primero."
            ),
            "active_links_count": active_count,
            "historic_links_count": historic_count,
        }
    if reports_count > 0:
        return {
            "can_delete": False,
            "reason": (
                f"No se puede eliminar porque posee {reports_count} reporte(s) de pago registrados. "
                "Márcalo como Inactivo para conservar la auditoría."
            ),
            "active_links_count": active_count,
            "historic_links_count": historic_count,
        }
    return {
        "can_delete": True,
        "reason": None,
        "active_links_count": 0,
        "historic_links_count": 0,
    }


class CondominiumOwner(Document):
    def validate(self) -> None:
        self.full_name = (self.full_name or "").strip()
        if not self.full_name:
            frappe.throw("El nombre completo del propietario es obligatorio.")

        try:
            self.cedula = normalize_owner_document(self.cedula)
            self.email = normalize_email(self.email, required=False)
            self.phone = normalize_phone(self.phone, required=False)
        except ValueError as exc:
            frappe.throw(str(exc))

        duplicate = frappe.db.get_value(
            "Condominium Owner",
            {"cedula": self.cedula, "name": ["!=", self.name or ""]},
            "name",
        )
        if duplicate:
            frappe.throw(
                f"Ya existe un propietario registrado con la cédula/RIF {self.cedula} ({duplicate})."
            )

        if self.status not in ("Activo", "Inactivo"):
            frappe.throw("El estado del propietario debe ser 'Activo' o 'Inactivo'.")

    def on_update(self) -> None:
        """Sincroniza snapshots de nombre/cédula en los vínculos activos Unit Ownership."""
        active_links = frappe.get_all(
            "Unit Ownership",
            filters={"condominium_owner": self.name, "status": "Activo"},
            pluck="name",
        )
        for link_name in active_links:
            frappe.db.set_value(
                "Unit Ownership",
                link_name,
                {
                    "owner_name_snapshot": self.full_name,
                    "owner_cedula_snapshot": self.cedula or "",
                },
                update_modified=False,
            )

    def on_trash(self) -> None:
        check = check_owner_deletable(self.name)
        if not check["can_delete"]:
            frappe.throw(check["reason"])
