"""Helpers para resolver referencias por UUID (name) o código/nombre único de negocio."""

from __future__ import annotations

from typing import Iterable

import frappe


def resolve_unit_id(ref: str | None, *, required: bool = True) -> str:
    """Resuelve una Condominium Unit aceptando UUID (name) o unit_code."""
    cleaned = (ref or "").strip()
    if not cleaned:
        if required:
            frappe.throw("Debe indicar la unidad.", frappe.DoesNotExistError)
        return ""
    if frappe.db.exists("Condominium Unit", cleaned):
        return cleaned
    by_code = frappe.db.get_value("Condominium Unit", {"unit_code": cleaned.upper()}, "name")
    if by_code:
        return str(by_code)
    if required:
        frappe.throw(f"No se encontró la unidad '{cleaned}'.", frappe.DoesNotExistError)
    return ""


def resolve_worker_id(ref: str | None, *, required: bool = True) -> str:
    """Resuelve un Condominium Worker aceptando UUID (name) o worker_code."""
    cleaned = (ref or "").strip()
    if not cleaned:
        if required:
            frappe.throw("Debe indicar el trabajador.", frappe.DoesNotExistError)
        return ""
    if frappe.db.exists("Condominium Worker", cleaned):
        return cleaned
    by_code = frappe.db.get_value("Condominium Worker", {"worker_code": cleaned.upper()}, "name")
    if by_code:
        return str(by_code)
    if required:
        frappe.throw(f"No se encontró el trabajador '{cleaned}'.", frappe.DoesNotExistError)
    return ""


def resolve_fund_id(ref: str | None, *, required: bool = False) -> str | None:
    """Resuelve un Condominium Fund aceptando UUID (name) o fund_name."""
    cleaned = (ref or "").strip()
    if not cleaned:
        if required:
            frappe.throw("Debe indicar el fondo.", frappe.DoesNotExistError)
        return None
    if frappe.db.exists("Condominium Fund", cleaned):
        return cleaned
    by_name = frappe.db.get_value("Condominium Fund", {"fund_name": cleaned}, "name")
    if by_name:
        return str(by_name)
    if required:
        frappe.throw(f"No se encontró el fondo '{cleaned}'.", frappe.DoesNotExistError)
    return None


def resolve_account_id(ref: str | None, *, required: bool = False) -> str | None:
    """Resuelve una Treasury Account aceptando UUID (name) o account_name."""
    cleaned = (ref or "").strip()
    if not cleaned:
        if required:
            frappe.throw("Debe indicar la cuenta de tesorería.", frappe.DoesNotExistError)
        return None
    if frappe.db.exists("Treasury Account", cleaned):
        return cleaned
    by_name = frappe.db.get_value("Treasury Account", {"account_name": cleaned}, "name")
    if by_name:
        return str(by_name)
    if required:
        frappe.throw(f"No se encontró la cuenta de tesorería '{cleaned}'.", frappe.DoesNotExistError)
    return None


def get_unit_code_map(unit_ids: Iterable[str | None]) -> dict[str, str]:
    ids = sorted({u for u in unit_ids if u})
    if not ids:
        return {}
    rows = frappe.get_all(
        "Condominium Unit",
        filters={"name": ["in", ids]},
        fields=["name", "unit_code"],
    )
    return {r["name"]: r["unit_code"] for r in rows}


def get_worker_code_map(worker_ids: Iterable[str | None]) -> dict[str, dict[str, str]]:
    ids = sorted({w for w in worker_ids if w})
    if not ids:
        return {}
    rows = frappe.get_all(
        "Condominium Worker",
        filters={"name": ["in", ids]},
        fields=["name", "worker_code", "full_name"],
    )
    return {r["name"]: {"worker_code": r["worker_code"], "full_name": r["full_name"]} for r in rows}


def get_account_name_map(account_ids: Iterable[str | None]) -> dict[str, str]:
    ids = sorted({a for a in account_ids if a})
    if not ids:
        return {}
    rows = frappe.get_all(
        "Treasury Account",
        filters={"name": ["in", ids]},
        fields=["name", "account_name"],
    )
    return {r["name"]: r["account_name"] for r in rows}


def get_fund_name_map(fund_ids: Iterable[str | None]) -> dict[str, str]:
    ids = sorted({f for f in fund_ids if f})
    if not ids:
        return {}
    rows = frappe.get_all(
        "Condominium Fund",
        filters={"name": ["in", ids]},
        fields=["name", "fund_name"],
    )
    return {r["name"]: r["fund_name"] for r in rows}
