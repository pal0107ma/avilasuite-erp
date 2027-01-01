from __future__ import annotations

from decimal import Decimal
import unittest

from condominium_management.services.ai_provider import AiServiceError
from condominium_management.services.ai_workflows import (
    compute_settlement_deterministic_signals,
    evaluate_payment_report_verification,
    normalize_and_validate_ai_journal_draft,
    normalize_expense_extraction,
    normalize_payment_receipt_extraction,
    references_match,
)


class TestAiWorkflows(unittest.TestCase):
    def test_references_match_handles_leading_zeros_and_last_digits(self) -> None:
        self.assertTrue(references_match("000123456", "123456"))
        self.assertTrue(references_match("99887766", "7766"))
        self.assertFalse(references_match("123456", "999999"))
        self.assertFalse(references_match("123", "999123"))

    def test_payment_verification_matches_clean_receipt(self) -> None:
        extracted = normalize_payment_receipt_extraction(
            {
                "payment_date": "2026-12-20",
                "payment_method": "Pago Móvil",
                "currency": "VES",
                "amount_original": "4500,50",
                "reference_number": "000987654",
                "bank_name": "Banesco",
                "confidence": 0.94,
            },
            active_accounts=[
                {"name": "ACC-USD", "account_name": "Zelle USD", "currency": "USD", "status": "Activa"},
                {"name": "ACC-VES", "account_name": "Banesco Bs", "bank_name": "Banesco", "currency": "VES", "status": "Activa"},
            ],
        )
        self.assertEqual(extracted["suggested_treasury_account"], "ACC-VES")
        self.assertEqual(extracted["amount_original"], 4500.5)

        verif = evaluate_payment_report_verification(
            extracted=extracted,
            reported={
                "currency": "VES",
                "amount_original": 4500.50,
                "reference_number": "987654",
                "payment_date": "2026-12-20",
            },
        )
        self.assertEqual(verif["ai_match_status"], "Coincide")
        self.assertEqual(verif["discrepancies"], [])

    def test_payment_verification_flags_mismatch_and_duplicates(self) -> None:
        verif = evaluate_payment_report_verification(
            extracted={
                "currency": "USD",
                "amount_original": 100.0,
                "reference_number": "ABC9988",
                "payment_date": "2026-12-20",
                "confidence": 0.9,
            },
            reported={
                "currency": "USD",
                "amount_original": 120.0,
                "reference_number": "ABC9988",
                "payment_date": "2026-12-20",
            },
            duplicate_payment_names=["PAY-0001"],
        )
        self.assertEqual(verif["ai_match_status"], "Revisar")
        self.assertTrue(any("Monto no coincide" in d for d in verif["discrepancies"]))
        self.assertTrue(any("PAY-0001" in d for d in verif["discrepancies"]))

    def test_expense_normalization_flags_duplicate_invoice(self) -> None:
        norm = normalize_expense_extraction(
            {
                "supplier_name": "Ascensores Ávila C.A.",
                "supplier_rif": "j-12345678-9",
                "invoice_number": "FAC-0045",
                "expense_date": "20/12/2026",
                "original_currency": "Bs.",
                "original_amount": "12.500,00",
                "description": "Mantenimiento mensual ascensor",
                "suggested_category": "Mantenimiento",
                "confidence": 0.91,
            },
            duplicate_expense_name="EXP-0010",
        )
        self.assertEqual(norm["expense_date"], "2026-12-20")
        self.assertEqual(norm["original_currency"], "VES")
        self.assertEqual(norm["original_amount"], 12500.0)
        self.assertTrue(any("EXP-0010" in w for w in norm["warnings"]))

    def test_journal_draft_validates_real_leaf_accounts_and_balance(self) -> None:
        coa = [
            {"name": "5.1 - Gastos - C", "account_number": "5.1", "account_name": "Gastos", "is_group": 1, "account_currency": "USD"},
            {"name": "5.1.06 - Otros Gastos - C", "account_number": "5.1.06", "account_name": "Otros Gastos", "is_group": 0, "account_currency": "USD"},
            {"name": "1.1.01.01 - Banesco USD - C", "account_number": "1.1.01.01", "account_name": "Banesco USD", "is_group": 0, "account_currency": "USD"},
        ]
        draft = normalize_and_validate_ai_journal_draft(
            {
                "posting_date": "2026-12-20",
                "user_remark": "Comisión bancaria diciembre",
                "lines": [
                    {"account_number": "5.1.06", "debit": 35.0, "credit": 0, "user_remark": "Comisión"},
                    {"account_number": "1.1.01.01", "debit": 0, "credit": 35.0, "user_remark": "Banesco USD"},
                ],
                "explanation": "Se debita gasto financiero y se acredita banco USD.",
                "operational_module_hint": None,
            },
            leaf_accounts=coa,
            default_posting_date="2026-12-26",
        )
        self.assertEqual(draft["total_debit"], 35.0)
        self.assertEqual(draft["total_credit"], 35.0)
        self.assertEqual(draft["lines"][0]["account"], "5.1.06 - Otros Gastos - C")

        # Rechazar cuenta grupo
        with self.assertRaises(AiServiceError):
            normalize_and_validate_ai_journal_draft(
                {
                    "lines": [
                        {"account_number": "5.1", "debit": 10, "credit": 0},
                        {"account_number": "1.1.01.01", "debit": 0, "credit": 10},
                    ]
                },
                leaf_accounts=coa,
                default_posting_date="2026-12-26",
            )

        # Rechazar asiento descuadrado
        with self.assertRaises(AiServiceError):
            normalize_and_validate_ai_journal_draft(
                {
                    "lines": [
                        {"account_number": "5.1.06", "debit": 50, "credit": 0},
                        {"account_number": "1.1.01.01", "debit": 0, "credit": 40},
                    ]
                },
                leaf_accounts=coa,
                default_posting_date="2026-12-26",
            )

    def test_settlement_deterministic_signals_detect_variation_and_missing_receipts(self) -> None:
        signals = compute_settlement_deterministic_signals(
            preview={
                "period_key": "2026-12",
                "common_expenses_usd": 1200.0,
                "grand_total_usd": 1320.0,
                "lines": [
                    {"unit_code": "A-01", "owner_snapshot": "Ana Pérez", "total_usd": 660.0},
                    {"unit_code": "A-02", "owner_snapshot": "", "total_usd": 660.0},
                ],
            },
            expenses=[
                {"name": "EXP-1", "category": "Mantenimiento", "supplier_name": "Prov 1", "amount_usd": 1200.0, "receipt_s3_key": "", "payment_status": "Por Pagar"}
            ],
            previous_settlements=[{"period_key": "2026-11", "grand_total_usd": 900.0}],
        )
        self.assertGreater(signals["variation_percent"], 40.0)
        self.assertEqual(signals["missing_receipts_count"], 1)
        titles = [a["title"] for a in signals["deterministic_anomalies"]]
        self.assertTrue(any("Variación" in t for t in titles))
        self.assertTrue(any("sin factura" in t for t in titles))
        self.assertTrue(any("sin propietario" in t for t in titles))

    def test_delinquency_treasury_account_fields_exist_in_doctype_schema(self) -> None:
        import json
        from pathlib import Path

        from condominium_management.services.ai_workflows import DELINQUENCY_TREASURY_ACCOUNT_FIELDS

        schema_path = (
            Path(__file__).resolve().parents[1]
            / "condominium_management"
            / "condominium_management"
            / "doctype"
            / "treasury_account"
            / "treasury_account.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        valid_fields = {f["fieldname"] for f in schema.get("fields", []) if f.get("fieldname")}
        for field in DELINQUENCY_TREASURY_ACCOUNT_FIELDS:
            self.assertIn(
                field,
                valid_fields,
                f"DELINQUENCY_TREASURY_ACCOUNT_FIELDS references non-existent column '{field}'",
            )


if __name__ == "__main__":
    unittest.main()
