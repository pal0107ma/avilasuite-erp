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
        self.assertEqual(normalize_cedula("v-32145380"), "V32145380")
        self.assertEqual(normalize_cedula("v32145380"), "V32145380")
        self.assertEqual(normalize_cedula("  e-81234567 "), "E81234567")
        self.assertEqual(normalize_cedula("E81234567"), "E81234567")
        self.assertEqual(normalize_cedula("V123456"), "V123456")
        self.assertEqual(normalize_cedula("V123456789"), "V123456789")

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
        self.assertEqual(normalize_owner_document("v32145380"), "V32145380")
        self.assertEqual(normalize_owner_document("E81234567"), "E81234567")
        self.assertEqual(normalize_owner_document("j000123456"), "J000123456")
        self.assertEqual(normalize_owner_document("j123456789"), "J123456789")
        self.assertEqual(normalize_owner_document("G000012345"), "G000012345")
        self.assertEqual(normalize_owner_document("G2000123450"), "G2000123450")

        for bad in (
            "",
            "V-32145380",  # con guion no permitido
            "J-00012345-6",  # con guiones no permitido
            "V01234567",  # natural con cero delante
            "E0012345",  # natural con cero delante
            "V12345",  # menos de 6 dígitos
            "J12345678",  # menos de 9 dígitos
            "G12345678901",  # más de 10 dígitos
            "X123456789",  # prefijo inválido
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
