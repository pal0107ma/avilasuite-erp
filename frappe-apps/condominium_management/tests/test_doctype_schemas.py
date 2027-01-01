from __future__ import annotations

import json
from pathlib import Path
import unittest


DOCTYPES_DIR = (
    Path(__file__).resolve().parent.parent
    / "condominium_management"
    / "condominium_management"
    / "doctype"
)

EXPECTED_DOCTYPES = {
    "Condominium Settings",
    "Condominium Owner",
    "Condominium Unit",
    "Unit Ownership",
    "Ownership History",
    "Condominium Fund",
    "Exchange Rate Snapshot",
    "Condominium Expense",
    "Condominium Expense Installment",
    "Recurring Expense Template",
    "Monthly Settlement Expense",
    "Monthly Settlement Line",
    "Monthly Settlement",
    "Condominium Notice",
    "Treasury Account",
    "Treasury Movement",
    "Condominium Payment Allocation",
    "Condominium Payment",
    "Owner Payment Report",
    "Opening Balance Batch",
    "Payroll Concept",
    "Condominium Worker Concept",
    "Condominium Worker",
    "Worker Salary History",
    "Condominium Payroll Slip Item",
    "Condominium Payroll Slip",
    "Condominium Payroll Run Line",
    "Condominium Payroll Run",
    "Labor Liability Movement",
    "AI Billing Period",
    "AI Usage Event",
}

EXTERNAL_ERPNEXT_DOCTYPES = {
    "Account",
    "Company",
    "Currency",
    "Customer",
    "Employee",
    "Letter Head",
    "Purchase Invoice",
    "Journal Entry",
    "Supplier",
}


class TestDoctypeSchemas(unittest.TestCase):
    def test_all_expected_doctypes_exist_and_are_structurally_valid(self) -> None:
        json_files = sorted(DOCTYPES_DIR.glob("*/*.json"))
        self.assertEqual(len(json_files), len(EXPECTED_DOCTYPES))

        loaded: dict[str, dict] = {}
        for jf in json_files:
            with jf.open("r", encoding="utf-8") as fh:
                schema = json.load(fh)
            name = schema["name"]
            loaded[name] = schema

            # Controller .py must exist alongside .json
            py_file = jf.with_suffix(".py")
            self.assertTrue(py_file.exists(), f"Missing controller {py_file}")
            self.assertEqual(schema.get("doctype"), "DocType")
            self.assertEqual(schema.get("module"), "Condominium Management")

            fields = schema.get("fields", [])
            fieldnames = [f["fieldname"] for f in fields]
            self.assertEqual(len(fieldnames), len(set(fieldnames)), f"Duplicate fieldnames in {name}")
            self.assertEqual(
                schema.get("field_order"),
                fieldnames,
                f"field_order mismatch in {name}",
            )

            if schema.get("istable"):
                self.assertEqual(schema.get("permissions"), [], f"Child table {name} must have [] permissions")
            else:
                self.assertTrue(schema.get("permissions"), f"DocType {name} must define permissions")

            if schema.get("is_submittable"):
                self.assertIn("amended_from", fieldnames, f"Submittable {name} must define amended_from")

        self.assertEqual(set(loaded.keys()), EXPECTED_DOCTYPES)

        # Verify every Link/Table options target is either an internal DocType or a known ERPNext DocType
        allowed_targets = EXPECTED_DOCTYPES | EXTERNAL_ERPNEXT_DOCTYPES
        for name, schema in loaded.items():
            for field in schema["fields"]:
                if field["fieldtype"] in ("Link", "Table"):
                    target = field.get("options")
                    self.assertIn(
                        target,
                        allowed_targets,
                        f"Unknown {field['fieldtype']} target {target!r} in {name}.{field['fieldname']}",
                    )

        # Invariante de dominio: Condominium Unit guarda m², NO alícuota ni propietario embebido
        unit_fields = {f["fieldname"] for f in loaded["Condominium Unit"]["fields"]}
        self.assertIn("area_m2", unit_fields)
        for forbidden in ("aliquot_percent", "aliquot_mode", "owner_name", "owner_cedula", "current_owner"):
            self.assertNotIn(forbidden, unit_fields)

        # Unit Ownership es el join N:M entre Condominium Unit y Condominium Owner
        join_links = {
            f["fieldname"]: f.get("options")
            for f in loaded["Unit Ownership"]["fields"]
            if f["fieldtype"] == "Link"
        }
        self.assertEqual(join_links.get("unit"), "Condominium Unit")
        self.assertEqual(join_links.get("condominium_owner"), "Condominium Owner")

        # Unicidad estricta de cédula/RIF en Propietarios y Trabajadores
        owner_cedula = next(f for f in loaded["Condominium Owner"]["fields"] if f["fieldname"] == "cedula")
        worker_cedula = next(f for f in loaded["Condominium Worker"]["fields"] if f["fieldname"] == "cedula")
        self.assertEqual(owner_cedula.get("unique"), 1)
        self.assertEqual(owner_cedula.get("reqd"), 1)
        self.assertEqual(worker_cedula.get("unique"), 1)
        self.assertEqual(worker_cedula.get("reqd"), 1)

        # Entidades maestras, joins y registros ligados usan UUIDv7 nativo de Frappe v16
        uuid_doctypes = {
            "Condominium Owner",
            "Condominium Unit",
            "Unit Ownership",
            "Ownership History",
            "Condominium Worker",
            "Worker Salary History",
            "Condominium Fund",
            "Treasury Account",
            "Condominium Notice",
            "Owner Payment Report",
            "Exchange Rate Snapshot",
            "AI Usage Event",
        }
        for dt_name in uuid_doctypes:
            self.assertEqual(
                loaded[dt_name].get("autoname"),
                "UUID",
                f"Expected autoname='UUID' on {dt_name}",
            )


if __name__ == "__main__":
    unittest.main()
