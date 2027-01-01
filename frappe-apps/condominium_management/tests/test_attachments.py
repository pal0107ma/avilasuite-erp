"""Pruebas unitarias para validación de adjuntos y aislamiento multi-tenant S3."""

from __future__ import annotations

import unittest

from condominium_management.services.attachments import (
    MAX_ATTACHMENT_BYTES,
    build_notice_pdf_object_key,
    build_tenant_object_key,
    detect_and_validate_attachment,
    infer_download_filename,
    validate_owner_scoped_object_key,
    validate_tenant_object_key,
)


class TestAttachments(unittest.TestCase):
    def test_detects_valid_pdf_jpg_png_webp(self) -> None:
        pdf = detect_and_validate_attachment(b"%PDF-1.7\nhello", "factura.pdf")
        self.assertEqual((pdf.content_type, pdf.extension), ("application/pdf", "pdf"))

        jpg = detect_and_validate_attachment(b"\xff\xd8\xff\xe0" + b"0" * 20, "foto.jpeg")
        self.assertEqual((jpg.content_type, jpg.extension), ("image/jpeg", "jpg"))

        png = detect_and_validate_attachment(b"\x89PNG\r\n\x1a\n" + b"0" * 20, "captura.png")
        self.assertEqual((png.content_type, png.extension), ("image/png", "png"))

        webp = detect_and_validate_attachment(b"RIFF\x12\x00\x00\x00WEBP" + b"0" * 20, "recibo.webp")
        self.assertEqual((webp.content_type, webp.extension), ("image/webp", "webp"))

    def test_rejects_empty_oversize_and_disguised_files(self) -> None:
        with self.assertRaises(ValueError):
            detect_and_validate_attachment(b"", "vacio.pdf")
        with self.assertRaises(ValueError):
            detect_and_validate_attachment(b"%PDF-1.4" + b"a" * MAX_ATTACHMENT_BYTES, "enorme.pdf")
        with self.assertRaises(ValueError):
            detect_and_validate_attachment(b"<html><script>alert(1)</script></html>", "falso.pdf")
        with self.assertRaises(ValueError):
            detect_and_validate_attachment(b"plain text disguised as jpeg", "falso.jpg")

    def test_tenant_object_key_isolation_and_anti_traversal(self) -> None:
        key = build_tenant_object_key("condominio1.localhost", "expenses", "pdf", "2026-12-20")
        self.assertTrue(key.startswith("sites/condominio1.localhost/expenses/2026-12/"))
        self.assertTrue(key.endswith(".pdf"))

        self.assertEqual(validate_tenant_object_key("condominio1.localhost", key), key)

        # Rechaza lectura cross-site
        with self.assertRaises(ValueError):
            validate_tenant_object_key("condominio2.localhost", key)

        # Rechaza path traversal y categorías desconocidas
        for bad in (
            "sites/condominio1.localhost/expenses/../payments/x.pdf",
            "sites/condominio1.localhost/unknown/2026-12/x.pdf",
            "sites/condominio1.localhost/expenses\\2026-12\\x.pdf",
            "../etc/passwd",
        ):
            with self.assertRaises(ValueError, msg=f"Expected {bad!r} to fail"):
                validate_tenant_object_key("condominio1.localhost", bad)

        self.assertTrue(infer_download_filename(key).endswith(".pdf"))

    def test_notice_pdf_object_key_is_deterministic_and_isolated(self) -> None:
        key = build_notice_pdf_object_key("condominio1.localhost", "2026-12", "notice-uuid-1")
        self.assertEqual(key, "sites/condominio1.localhost/notices/2026-12/notice-uuid-1.pdf")
        self.assertEqual(validate_tenant_object_key("condominio1.localhost", key), key)
        with self.assertRaises(ValueError):
            validate_tenant_object_key("condominio2.localhost", key)
        with self.assertRaises(ValueError):
            build_notice_pdf_object_key("condominio1.localhost", "bad-period", "notice-1")

    def test_owner_scoped_object_key_blocks_idor(self) -> None:
        key = build_tenant_object_key(
            "condominio1.localhost",
            "payments",
            "jpg",
            "2026-12-28",
            owner_scope="owner-abc",
        )
        self.assertIn("/payments/2026-12/owner-owner-abc/", key)
        self.assertEqual(
            validate_owner_scoped_object_key("condominio1.localhost", key, "owner-abc"),
            key,
        )
        # Otro propietario no puede apropiarse del key
        with self.assertRaises(ValueError):
            validate_owner_scoped_object_key("condominio1.localhost", key, "owner-other")
        # Un key de gastos no pasa validación de pago de propietario
        exp_key = build_tenant_object_key("condominio1.localhost", "expenses", "pdf", "2026-12-28")
        with self.assertRaises(ValueError):
            validate_owner_scoped_object_key("condominio1.localhost", exp_key, "owner-abc")


if __name__ == "__main__":
    unittest.main()
