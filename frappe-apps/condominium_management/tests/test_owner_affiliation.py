from __future__ import annotations

import unittest

from condominium_management.api.owners import evaluate_owner_membership


class TestOwnerAffiliationEligibility(unittest.TestCase):
    def test_approves_active_owner_with_matching_verified_email_and_active_units(self) -> None:
        ok, payload = evaluate_owner_membership(
            {
                "name": "own-1",
                "full_name": "María Pérez",
                "cedula": "V12345678",
                "email": "Maria.Perez@Ejemplo.com",
                "status": "Activo",
            },
            [
                {
                    "unit_id": "unit-1",
                    "unit_code": "A-101",
                    "label": "Apto A-101",
                    "ownership_percent": 100,
                    "is_primary": 1,
                    "status": "Activo",
                }
            ],
            verified_email="maria.perez@ejemplo.com",
        )
        self.assertTrue(ok)
        self.assertTrue(payload["confirmed"])
        self.assertEqual(payload["cedula"], "V12345678")
        self.assertEqual(payload["owner_name"], "María Pérez")
        self.assertEqual(len(payload["units"]), 1)
        self.assertEqual(payload["units"][0]["unit_code"], "A-101")
        self.assertTrue(payload["units"][0]["is_primary"])

    def test_rejects_missing_owner(self) -> None:
        ok, payload = evaluate_owner_membership(None, [], verified_email="a@b.com")
        self.assertFalse(ok)
        self.assertFalse(payload["confirmed"])
        self.assertEqual(payload["code"], "OWNER_NOT_FOUND")

    def test_rejects_inactive_owner(self) -> None:
        ok, payload = evaluate_owner_membership(
            {
                "name": "own-2",
                "full_name": "Pedro Gómez",
                "cedula": "V20456789",
                "email": "pedro@ejemplo.com",
                "status": "Inactivo",
            },
            [
                {
                    "unit_id": "unit-1",
                    "unit_code": "A-101",
                    "label": "Apto A-101",
                    "ownership_percent": 100,
                    "is_primary": 1,
                    "status": "Activo",
                }
            ],
            verified_email="pedro@ejemplo.com",
        )
        self.assertFalse(ok)
        self.assertEqual(payload["code"], "OWNER_INACTIVE")

    def test_rejects_email_mismatch_missing_registered_email_or_unverified_without_leaking_email(self) -> None:
        unit = [
            {
                "unit_id": "unit-1",
                "unit_code": "A-101",
                "label": "Apto A-101",
                "ownership_percent": 100,
                "is_primary": 1,
                "status": "Activo",
            }
        ]
        # Squatter with different email
        ok_mis, payload_mis = evaluate_owner_membership(
            {
                "name": "own-1",
                "full_name": "María Pérez",
                "cedula": "V12345678",
                "email": "real.owner@secret-domain.com",
                "status": "Activo",
            },
            unit,
            verified_email="attacker@evil.com",
        )
        self.assertFalse(ok_mis)
        self.assertEqual(payload_mis["code"], "OWNER_EMAIL_MISMATCH")
        self.assertNotIn("real.owner@secret-domain.com", payload_mis["message"])

        # Owner has no email registered in padrón
        ok_no_reg, payload_no_reg = evaluate_owner_membership(
            {
                "name": "own-1",
                "full_name": "María Pérez",
                "cedula": "V12345678",
                "email": "",
                "status": "Activo",
            },
            unit,
            verified_email="maria@ejemplo.com",
        )
        self.assertFalse(ok_no_reg)
        self.assertEqual(payload_no_reg["code"], "OWNER_EMAIL_NOT_REGISTERED")

        # Missing verified email
        ok_no_ver, payload_no_ver = evaluate_owner_membership(
            {
                "name": "own-1",
                "full_name": "María Pérez",
                "cedula": "V12345678",
                "email": "maria@ejemplo.com",
                "status": "Activo",
            },
            unit,
            verified_email="",
        )
        self.assertFalse(ok_no_ver)
        self.assertEqual(payload_no_ver["code"], "EMAIL_NOT_VERIFIED")

    def test_rejects_owner_without_active_units_or_only_historic(self) -> None:
        ok_empty, payload_empty = evaluate_owner_membership(
            {
                "name": "own-3",
                "full_name": "Ana Torres",
                "cedula": "V18765432",
                "email": "ana@ejemplo.com",
                "status": "Activo",
            },
            [],
            verified_email="ana@ejemplo.com",
        )
        self.assertFalse(ok_empty)
        self.assertEqual(payload_empty["code"], "OWNER_NO_ACTIVE_UNITS")

        ok_hist, payload_hist = evaluate_owner_membership(
            {
                "name": "own-3",
                "full_name": "Ana Torres",
                "cedula": "V18765432",
                "email": "ana@ejemplo.com",
                "status": "Activo",
            },
            [
                {
                    "unit_id": "unit-9",
                    "unit_code": "PH-1",
                    "label": "Penthouse 1",
                    "ownership_percent": 100,
                    "is_primary": 1,
                    "status": "Histórico",
                }
            ],
            verified_email="ana@ejemplo.com",
        )
        self.assertFalse(ok_hist)
        self.assertEqual(payload_hist["code"], "OWNER_NO_ACTIVE_UNITS")


if __name__ == "__main__":
    unittest.main()
