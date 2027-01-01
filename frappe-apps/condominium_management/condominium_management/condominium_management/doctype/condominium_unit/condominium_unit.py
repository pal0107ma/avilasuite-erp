from __future__ import annotations

from decimal import Decimal
from typing import Any

import frappe
from frappe.model.document import Document
from frappe.utils import nowdate

from condominium_management.condominium_management.doctype.unit_ownership.unit_ownership import (
    format_owners_label,
    get_active_owners_map,
)
from condominium_management.services.aliquot import calculate_aliquots_by_area
from condominium_management.services.money import ZERO, quantize_money, to_decimal


def compute_dynamic_aliquots_for_active_units() -> tuple[dict[str, Decimal], Decimal]:
    """Calcula alícuotas dinámicas (%) a partir de area_m2 de todas las unidades activas (clave = UUID name)."""
    active_units = frappe.get_all(
        "Condominium Unit",
        filters={"status": "Activa"},
        fields=["name", "unit_code", "area_m2"],
        order_by="unit_code asc",
    )
    if not active_units:
        return {}, ZERO

    code_to_id = {u["unit_code"]: u["name"] for u in active_units}
    pairs = [(u["unit_code"], to_decimal(u["area_m2"], "area_m2")) for u in active_units]
    total_area = quantize_money(sum((area for _, area in pairs), ZERO))
    aliquots_by_code = calculate_aliquots_by_area(pairs)
    aliquots_by_id = {code_to_id[code]: pct for code, pct in aliquots_by_code.items()}
    return aliquots_by_id, total_area


def check_unit_deletable(unit_id: str) -> dict[str, Any]:
    """Determina si una unidad puede eliminarse (sin historial financiero ni de traspasos)."""
    unit_bals = frappe.db.get_value(
        "Condominium Unit",
        unit_id,
        ["current_balance_usd", "credit_balance_usd"],
        as_dict=True,
    )
    active_links_count = int(
        frappe.db.count("Unit Ownership", {"unit": unit_id, "status": "Activo"}) or 0
    )

    if unit_bals:
        if quantize_money(unit_bals.get("current_balance_usd") or 0) != ZERO:
            return {
                "can_delete": False,
                "reason": "No se puede eliminar la unidad porque mantiene saldo pendiente en cuenta.",
                "active_links_count": active_links_count,
            }
        if quantize_money(unit_bals.get("credit_balance_usd") or 0) != ZERO:
            return {
                "can_delete": False,
                "reason": "No se puede eliminar la unidad porque mantiene saldo a favor acumulado.",
                "active_links_count": active_links_count,
            }

    checks = [
        ("Condominium Notice", {"unit": unit_id}, "avisos de cobro emitidos"),
        ("Condominium Payment", {"unit": unit_id}, "pagos registrados"),
        ("Owner Payment Report", {"unit": unit_id}, "reportes de pago de propietarios"),
        ("Monthly Settlement Line", {"unit": unit_id}, "cierres mensuales asociados"),
        ("Condominium Expense", {"target_unit": unit_id}, "gastos exclusivos asociados"),
        ("Ownership History", {"unit": unit_id}, "traspasos registrados en historial LPH"),
        (
            "Unit Ownership",
            {"unit": unit_id, "status": "Histórico"},
            "vínculos históricos de titularidad",
        ),
    ]
    for doctype, filters, label in checks:
        cnt = int(frappe.db.count(doctype, filters) or 0)
        if cnt > 0:
            return {
                "can_delete": False,
                "reason": (
                    f"No se puede eliminar la unidad porque tiene {cnt} {label}. "
                    "Márcala como Inactiva para preservar la trazabilidad contable y LPH."
                ),
                "active_links_count": active_links_count,
            }

    return {
        "can_delete": True,
        "reason": None,
        "active_links_count": active_links_count,
    }


class CondominiumUnit(Document):
    def validate(self) -> None:
        self.unit_code = (self.unit_code or "").strip().upper()
        if not self.unit_code:
            frappe.throw("El código de unidad es obligatorio.")

        duplicate_code = frappe.db.get_value(
            "Condominium Unit",
            {"unit_code": self.unit_code, "name": ["!=", self.name or ""]},
            "name",
        )
        if duplicate_code:
            frappe.throw(f"Ya existe una unidad registrada con el código {self.unit_code}.")

        area = to_decimal(self.area_m2, "area_m2")
        if area <= 0:
            frappe.throw("La superficie (m²) debe ser mayor a cero.")
        self.area_m2 = float(quantize_money(area))

        if self.status not in ("Activa", "Inactiva"):
            frappe.throw("El estado de la unidad debe ser 'Activa' o 'Inactiva'.")

        self.current_balance_usd = float(quantize_money(self.current_balance_usd or 0))
        self.current_balance_ves = float(quantize_money(self.current_balance_ves or 0))
        self.credit_balance_usd = float(quantize_money(self.credit_balance_usd or 0))

    def on_trash(self) -> None:
        check = check_unit_deletable(self.name)
        if not check["can_delete"]:
            frappe.throw(check["reason"])

    def transfer_ownership(
        self,
        new_owners: list[dict[str, Any]],
        transfer_date: str | None = None,
        document_s3_key: str | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        """Traspasa la titularidad cerrando vínculos activos en Unit Ownership y creando los nuevos (LPH)."""
        if not new_owners:
            frappe.throw("Debe indicar al menos un nuevo propietario para el traspaso.")

        # Bloquear traspaso si existen reportes de pago pendientes de validación para esta unidad
        pending_reports = frappe.get_all(
            "Owner Payment Report",
            filters={"status": "Pendiente"},
            fields=["name", "unit", "target_units_json"],
        )
        blocking_reports = [
            r["name"]
            for r in pending_reports
            if r.get("unit") == self.name
            or (self.name and self.name in str(r.get("target_units_json") or ""))
        ]
        if blocking_reports:
            frappe.throw(
                f"No se puede traspasar la unidad {self.unit_code} porque tiene "
                f"{len(blocking_reports)} reporte(s) de pago pendientes de validación "
                f"({', '.join(blocking_reports[:3])}). Apruébalos o recházalos primero."
            )

        resolved_date = transfer_date or nowdate()
        cutoff_usd = float(quantize_money(self.current_balance_usd or 0))
        cutoff_ves = float(quantize_money(self.current_balance_ves or 0))
        cutoff_credit = float(quantize_money(self.credit_balance_usd or 0))

        # Captura propietarios anteriores para auditoría
        prev_owners = get_active_owners_map([self.name]).get(self.name, [])
        prev_label = format_owners_label(prev_owners)

        # 1. Cerrar todos los vínculos activos previos con saldo de corte LPH
        active_links = frappe.get_all(
            "Unit Ownership",
            filters={"unit": self.name, "status": "Activo"},
            pluck="name",
        )
        for link_name in active_links:
            link_doc = frappe.get_doc("Unit Ownership", link_name)
            link_doc.status = "Histórico"
            link_doc.end_date = resolved_date
            link_doc.cutoff_balance_usd = cutoff_usd
            link_doc.cutoff_balance_ves = cutoff_ves
            link_doc.cutoff_credit_usd = cutoff_credit
            if document_s3_key:
                link_doc.document_s3_key = document_s3_key
            if notes:
                link_doc.notes = (f"{link_doc.notes}\n{notes}".strip() if link_doc.notes else notes)
            link_doc.save()

        # 2. Crear nuevos vínculos activos (soporta 1 propietario o múltiples copropietarios)
        created_links: list[dict[str, Any]] = []
        default_pct = quantize_money(Decimal("100") / Decimal(len(new_owners)))
        for idx, item in enumerate(new_owners):
            owner_id = (item.get("owner_id") or item.get("condominium_owner") or "").strip()
            if not owner_id:
                frappe.throw("Cada nuevo propietario debe indicar owner_id.")
            raw_pct = item.get("ownership_percent")
            if raw_pct in (None, ""):
                # Ajuste en el último elemento para no superar 100%
                if idx == len(new_owners) - 1 and len(new_owners) > 1:
                    pct_val = quantize_money(Decimal("100") - default_pct * Decimal(len(new_owners) - 1))
                else:
                    pct_val = default_pct
            else:
                pct_val = quantize_money(to_decimal(raw_pct, "ownership_percent"))

            uo = frappe.get_doc(
                {
                    "doctype": "Unit Ownership",
                    "unit": self.name,
                    "condominium_owner": owner_id,
                    "status": "Activo",
                    "ownership_percent": float(pct_val),
                    "is_primary": int(item.get("is_primary", 1 if idx == 0 else 0)),
                    "start_date": resolved_date,
                    "document_s3_key": document_s3_key or "",
                    "notes": notes or "",
                }
            )
            uo.insert()
            created_links.append(uo.as_dict())

        # 3. Registrar bitácora inmutable en Ownership History
        new_owners_resolved = get_active_owners_map([self.name]).get(self.name, [])
        new_label = format_owners_label(new_owners_resolved) or "Propietario asignado"

        history = frappe.get_doc(
            {
                "doctype": "Ownership History",
                "unit": self.name,
                "previous_owner_name": prev_label,
                "new_owner_name": new_label,
                "transfer_date": resolved_date,
                "cutoff_balance_usd": cutoff_usd,
                "cutoff_balance_ves": cutoff_ves,
                "cutoff_credit_usd": cutoff_credit,
                "debt_responsibility": "Unidad (Ley de Propiedad Horizontal)",
                "document_s3_key": document_s3_key or "",
                "notes": notes or "",
            }
        )
        history.insert()

        self.last_transfer_date = resolved_date
        self.save()

        return {
            "ownership_links": created_links,
            "ownership_history": history.as_dict(),
        }
