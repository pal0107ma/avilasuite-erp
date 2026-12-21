from __future__ import annotations

import unittest

from condominium_management.services.validators import (
    normalize_cedula,
    normalize_email,
    normalize_owner_document,
    normalize_phone,
)


class TestValidators(unittest.TestCase):
    def test_normalize_cedula_valid_and_invalid(self) -> None:
        self.assertEqual(normalize_cedula("v-32145380"), "V-32145380")
        self.assertEqual(normalize_cedula("  e-81234567 "), "E-81234567")
        self.assertEqual(normalize_cedula("V-123456"), "V-123456")
        self.assertEqual(normalize_cedula("V-123456789"), "V-123456789")

        invalid_cases = [
            "",
            "V-01234567",  # cero delante
            "E-00123456",  # ceros delante
            "V-12345",  # menos de 6 dígitos
            "V-1234567890",  # más de 9 dígitos
            "12345678",  # sin prefijo
            "J-12345678-9",  # RIF jurídico no permitido en trabajadores
            "P-12345678",  # letra inválida
            "V-12345A7",  # letras en número
        ]
        for bad in invalid_cases:
            with self.assertRaises(ValueError, msg=f"Should reject cedula {bad!r}"):
                normalize_cedula(bad)

    def test_normalize_owner_document_accepts_cedula_and_juridical_rif(self) -> None:
        self.assertEqual(normalize_owner_document("v-32145380"), "V-32145380")
        self.assertEqual(normalize_owner_document("E-81234567"), "E-81234567")
        self.assertEqual(normalize_owner_document("j-12345678-9"), "J-12345678-9")
        self.assertEqual(normalize_owner_document("G-200012345-0"), "G-200012345-0")

        for bad in (
            "",
            "V-01234567",
            "J-01234567-9",
            "J-12345678",  # falta dígito verificador
            "J-1234567-9",  # menos de 8 dígitos
            "X-12345678-9",
        ):
            with self.assertRaises(ValueError, msg=f"Should reject owner doc {bad!r}"):
                normalize_owner_document(bad)

    def test_normalize_email(self) -> None:
        self.assertEqual(normalize_email("  PalmaLuis0107@Gmail.COM "), "palmaluis0107@gmail.com")
        self.assertEqual(normalize_email(""), "")
        with self.assertRaises(ValueError):
            normalize_email("", required=True)
        for bad in ("correo-sin-arroba", "usuario@", "@dominio.com", "a b@dominio.com", "a@b.c"):
            with self.assertRaises(ValueError, msg=f"Should reject email {bad!r}"):
                normalize_email(bad)

    def test_normalize_phone(self) -> None:
        self.assertEqual(normalize_phone("0412-1234567"), "0412-1234567")
        self.assertEqual(normalize_phone("0414 1234567"), "04141234567")
        self.assertEqual(normalize_phone("0212-5551234"), "0212-5551234")
        self.assertEqual(normalize_phone("+58 412 1234567"), "+584121234567")
        self.assertEqual(normalize_phone(""), "")
        with self.assertRaises(ValueError):
            normalize_phone("", required=True)
        for bad in ("12345", "abc-1234567", "0000-1234567", "+0584121234567"):
            with self.assertRaises(ValueError, msg=f"Should reject phone {bad!r}"):
                normalize_phone(bad)


if __name__ == "__main__":
    unittest.main()
