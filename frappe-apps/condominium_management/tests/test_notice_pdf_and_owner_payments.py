from __future__ import annotations

from decimal import Decimal
import unittest

from condominium_management.services.notice_pdf import (
    NoticeBankAccount,
    NoticeExpenseLine,
    NoticePdfContext,
    build_notice_pdf_html,
)
from condominium_management.services.ai_workflows import evaluate_payment_report_verification
from condominium_management.services.owner_payments import (
    build_unified_payment_history,
    validate_approval_payment_date,
    validate_multiproperty_splits,
    validate_owner_payment_report_input,
    validate_owner_receipt_submission,
)


class TestNoticePdfAndOwnerPayments(unittest.TestCase):
    def test_build_notice_pdf_html_renders_breakdown_accounts_and_escapes_html(self) -> None:
        ctx = NoticePdfContext(
            notice_id="notice-001",
            period_key="2026-12",
            status="Emitido",
            condominium_name="Res. El Ávila <Torre A>",
            condominium_rif="J-12345678-9",
            condominium_address="Av. Francisco de Miranda, Chacao",
            unit_code="A-101",
            owner_name="María Pérez & Familia",
            issue_date="2026-12-26",
            due_date="2027-01-05",
            aliquot_percent=Decimal("10.0000"),
            exchange_rate_usd_ves=Decimal("52.500000"),
            common_expenses_total_usd=Decimal("1000.00"),
            reserve_fund_percent=Decimal("10.00"),
            reserve_contribution_total_usd=Decimal("100.00"),
            exclusive_expenses_total_usd=Decimal("25.00"),
            common_share_usd=Decimal("100.00"),
            reserve_share_usd=Decimal("10.00"),
            exclusive_charges_usd=Decimal("25.00"),
            rounding_adjustment_usd=Decimal("0.00"),
            total_usd=Decimal("135.00"),
            total_ves=Decimal("7087.50"),
            outstanding_usd=Decimal("135.00"),
            expenses=[
                NoticeExpenseLine(
                    category="Mantenimiento",
                    description="Reparación ascensor <script>alert(1)</script>",
                    expense_type="Común",
                    original_currency="USD",
                    original_amount=Decimal("1000.00"),
                    amount_usd=Decimal("1000.00"),
                ),
            ],
            payment_accounts=[
                NoticeBankAccount(
                    account_name="Mercantil VES",
                    account_type="Banco",
                    currency="VES",
                    bank_name="Banco Mercantil",
                    bank_code="0105",
                    account_number="0105-0001-00-1234567890",
                    holder_name="Condominio Res. El Ávila",
                    holder_document="J-12345678-9",
                    pago_movil_phone="0412-1234567",
                    payment_instructions="Indicar apartamento en concepto",
                )
            ],
        )

        rendered = build_notice_pdf_html(ctx)
        self.assertIn("Aviso de Cobro", rendered)
        self.assertIn("2026-12", rendered)
        self.assertIn("US$ 135.00", rendered)
        self.assertIn("Bs. 7,087.50", rendered)
        self.assertIn("0105 · Banco Mercantil", rendered)
        self.assertIn("0105-0001-00-1234567890", rendered)
        self.assertIn("0412-1234567", rendered)
        self.assertIn("J-12345678-9", rendered)
        self.assertIn("Indicar apartamento en concepto", rendered)
        self.assertNotIn("<script>alert(1)</script>", rendered)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", rendered)

    def test_validate_owner_payment_report_enforces_receipt_on_electronic_and_allows_cash(self) -> None:
        # Electronic method without receipt -> rejected
        with self.assertRaises(ValueError):
            validate_owner_payment_report_input(
                payment_type="Pago Total",
                payment_date="2026-12-26",
                payment_method="Pago Móvil",
                currency="VES",
                account_currency="VES",
                amount_original="5250.00",
                exchange_rate="52.50",
                reference_number="123456",
                receipt_s3_key="",
            )

        # Electronic VES with receipt -> computes exact Decimal USD
        ok_ves = validate_owner_payment_report_input(
            payment_type="Abono",
            payment_date="2026-12-26",
            payment_method="Pago Móvil",
            currency="VES",
            account_currency="VES",
            amount_original="2625.00",
            exchange_rate="52.50",
            reference_number="998877",
            receipt_s3_key="sites/condominio1.localhost/payments/2026-12/abc.jpg",
        )
        self.assertEqual(ok_ves.amount_usd_estimated, Decimal("50.00"))
        self.assertEqual(ok_ves.payment_type, "Abono")

        # Cash without receipt -> allowed
        ok_cash = validate_owner_payment_report_input(
            payment_type="Abono",
            payment_date="2026-12-26",
            payment_method="Efectivo",
            currency="USD",
            account_currency="USD",
            amount_original="40.00",
            reference_number="",
            receipt_s3_key="",
        )
        self.assertEqual(ok_cash.amount_usd_estimated, Decimal("40.00"))

        # Currency mismatch -> rejected
        with self.assertRaises(ValueError):
            validate_owner_payment_report_input(
                payment_type="Pago Total",
                payment_date="2026-12-26",
                payment_method="Zelle",
                currency="USD",
                account_currency="VES",
                amount_original="100.00",
                reference_number="ZEL-1",
                receipt_s3_key="sites/condominio1.localhost/payments/2026-12/z.pdf",
            )

    def test_build_unified_payment_history_merges_reports_and_confirmed_payments(self) -> None:
        reports = [
            {
                "name": "rep-pending",
                "status": "Pendiente",
                "unit": "u-1",
                "payment_type": "Abono",
                "payment_date": "2026-12-26",
                "submitted_at": "2026-12-26 10:00:00",
                "payment_method": "Zelle",
                "treasury_account": "acc-usd",
                "currency": "USD",
                "amount_original": 50,
                "amount_usd_estimated": 50,
                "reference_number": "Z-100",
                "receipt_s3_key": "sites/c1/payments/2026-12/r1.jpg",
            },
            {
                "name": "rep-rejected",
                "status": "Rechazado",
                "unit": "u-1",
                "payment_type": "Pago Total",
                "payment_date": "2026-12-24",
                "submitted_at": "2026-12-24 09:00:00",
                "payment_method": "Pago Móvil",
                "treasury_account": "acc-ves",
                "currency": "VES",
                "amount_original": 1000,
                "amount_usd_estimated": 19.05,
                "reference_number": "PM-BAD",
                "rejection_reason": "Referencia no encontrada en estado de cuenta.",
            },
            {
                "name": "rep-approved",
                "status": "Aprobado",
                "unit": "u-1",
                "payment_type": "Pago Total",
                "payment_date": "2026-12-20",
                "approved_payment": "PAY-2026-00001",
                "receipt_s3_key": "sites/c1/payments/2026-12/r2.pdf",
            },
        ]
        payments = [
            {
                "name": "PAY-2026-00001",
                "unit": "u-1",
                "payment_date": "2026-12-20",
                "creation": "2026-12-20 12:00:00",
                "payment_method": "Zelle",
                "treasury_account": "acc-usd",
                "currency": "USD",
                "amount_original": 135,
                "amount_usd": 135,
                "allocated_total_usd": 135,
                "excess_credit_usd": 0,
                "reference_number": "Z-050",
            },
            {
                "name": "PAY-2026-00002",
                "unit": "u-1",
                "payment_date": "2026-12-15",
                "creation": "2026-12-15 11:00:00",
                "payment_method": "Efectivo",
                "treasury_account": "acc-usd",
                "currency": "USD",
                "amount_original": 20,
                "amount_usd": 20,
                "allocated_total_usd": 20,
                "excess_credit_usd": 0,
            },
        ]

        history = build_unified_payment_history(
            reports=reports,
            confirmed_payments=payments,
            allocations_by_payment={
                "PAY-2026-00001": [{"notice": "n-1", "period_key": "2026-12", "allocated_usd": 135}],
            },
            unit_code_map={"u-1": "A-101"},
            account_name_map={"acc-usd": "Zelle USD", "acc-ves": "Mercantil VES"},
        )

        # Approved report is deduplicated into PAY-2026-00001, so 4 entries total
        self.assertEqual(len(history), 4)
        self.assertEqual(history[0]["status"], "Pendiente")
        self.assertEqual(history[1]["status"], "Rechazado")
        self.assertEqual(history[1]["rejection_reason"], "Referencia no encontrada en estado de cuenta.")
        self.assertEqual(history[2]["payment_id"], "PAY-2026-00001")
        self.assertEqual(history[2]["origin"], "Reporte Propietario")
        self.assertEqual(history[2]["allocations"][0]["period_key"], "2026-12")
        self.assertEqual(history[3]["payment_id"], "PAY-2026-00002")
        self.assertEqual(history[3]["origin"], "Administradora")

    def test_validate_owner_receipt_submission_and_approval_date(self) -> None:
        ok = validate_owner_receipt_submission(
            unit_ids=["u-1", "u-2", "u-1"],
            receipt_s3_key="sites/condo1/payments/2026-12/owner-o1/abc.jpg",
            notes="Pago dos apartamentos",
        )
        self.assertEqual(ok.unit_ids, ("u-1", "u-2"))

        with self.assertRaises(ValueError):
            validate_owner_receipt_submission(unit_ids=[], receipt_s3_key="sites/c1/payments/2026-12/owner-o1/a.jpg")
        with self.assertRaises(ValueError):
            validate_owner_receipt_submission(unit_ids=["u-1"], receipt_s3_key="")

        self.assertEqual(validate_approval_payment_date("2026-12-28", "2026-12-28"), "2026-12-28")
        with self.assertRaises(ValueError):
            validate_approval_payment_date("2026-12-29", "2026-12-28")

    def test_validate_multiproperty_splits_enforces_exact_total_and_uniqueness(self) -> None:
        splits = validate_multiproperty_splits(
            total_amount_original="150.00",
            splits=[
                {"unit_id": "u-1", "amount_original": "100.00", "allocation_mode": "FIFO"},
                {"unit_id": "u-2", "amount_original": "50.00", "allocation_mode": "FIFO"},
            ],
            allowed_unit_ids={"u-1", "u-2"},
        )
        self.assertEqual(len(splits), 2)
        self.assertEqual(splits[0].amount_original + splits[1].amount_original, Decimal("150.00"))

        with self.assertRaises(ValueError):
            validate_multiproperty_splits(
                total_amount_original="150.00",
                splits=[
                    {"unit_id": "u-1", "amount_original": "100.00"},
                    {"unit_id": "u-2", "amount_original": "49.00"},
                ],
                allowed_unit_ids={"u-1", "u-2"},
            )
        with self.assertRaises(ValueError):
            validate_multiproperty_splits(
                total_amount_original="100.00",
                splits=[
                    {"unit_id": "u-1", "amount_original": "50.00"},
                    {"unit_id": "u-1", "amount_original": "50.00"},
                ],
                allowed_unit_ids={"u-1", "u-2"},
            )

    def test_history_handles_receipt_only_reversed_and_coowner_attribution(self) -> None:
        reports = [
            {
                "name": "rep-only",
                "status": "Pendiente",
                "unit": "u-1",
                "target_units_json": '[{"unit_id":"u-1","unit_code":"A-101"},{"unit_id":"u-2","unit_code":"E-12"}]',
                "owner_name_snapshot": "Ana Gómez",
                "submitted_by_cedula": "V12345678",
                "payment_type": "Comprobante",
                "submitted_at": "2026-12-28 09:00:00",
                "amount_original": 0,
                "receipt_s3_key": "sites/c1/payments/2026-12/owner-1/img.jpg",
            },
            {
                "name": "rep-reversed",
                "status": "Aprobado",
                "unit": "u-1",
                "approved_payment": "PAY-CANCELLED",
                "payment_date": "2026-12-27",
                "payment_method": "Zelle",
                "currency": "USD",
                "amount_original": 80,
                "amount_usd_estimated": 80,
                "reversal_reason": "Pago PAY-CANCELLED revertido.",
            },
        ]
        history = build_unified_payment_history(
            reports=reports,
            confirmed_payments=[],
            allocations_by_payment={},
            unit_code_map={"u-1": "A-101", "u-2": "E-12"},
            current_owner_cedula="V12345678",
        )
        self.assertEqual(len(history), 2)
        self.assertTrue(history[0]["is_receipt_only"])
        self.assertTrue(history[0]["is_own_report"])
        self.assertEqual(history[0]["unit_code"], "A-101, E-12")
        self.assertEqual(history[1]["status"], "Revertido")
        self.assertIn("revertido", history[1]["reversal_reason"])

    def test_ai_evaluation_supports_receipt_only_extraction_mode(self) -> None:
        res = evaluate_payment_report_verification(
            extracted={
                "currency": "VES",
                "amount_original": 5250.0,
                "reference_number": "99887766",
                "payment_date": "2026-12-28",
                "payment_method": "Pago Móvil",
                "confidence": 0.92,
            },
            reported={"amount_original": 0, "payment_method": ""},
            duplicate_payment_names=[],
            duplicate_report_names=[],
        )
        self.assertEqual(res["mode"], "extraction")
        self.assertEqual(res["ai_match_status"], "Coincide")
        self.assertEqual(res["discrepancies"], [])

    def test_history_skips_borrador_and_surfaces_partial_multiproperty_reversals(self) -> None:
        reports = [
            {
                "name": "rep-draft-hidden",
                "status": "Borrador",
                "unit": "u-1",
                "payment_type": "Comprobante",
                "submitted_at": "2026-12-29 10:00:00",
                "amount_original": 0,
            },
            {
                "name": "rep-multi",
                "status": "Aprobado",
                "unit": "u-1",
                "approved_payment": "PAY-U1",
                "approved_payments_json": (
                    '[{"payment_name":"PAY-U1","unit_id":"u-1","unit_code":"A-101","amount_original":100,"amount_usd":100},'
                    '{"payment_name":"PAY-U2","unit_id":"u-2","unit_code":"A-102","amount_original":50,"amount_usd":50}]'
                ),
                "payment_date": "2026-12-28",
                "payment_method": "Zelle",
                "currency": "USD",
                "amount_original": 150,
                "amount_usd_estimated": 150,
                "reversal_reason": "Pago PAY-U2 revertido por error de distribución.",
            },
        ]
        confirmed = [
            {
                "name": "PAY-U1",
                "unit": "u-1",
                "payment_date": "2026-12-28",
                "creation": "2026-12-28 11:00:00",
                "payment_method": "Zelle",
                "currency": "USD",
                "amount_original": 100,
                "amount_usd": 100,
                "allocated_total_usd": 100,
                "excess_credit_usd": 0,
            }
        ]

        # All units view: Borrador hidden, PAY-U1 Confirmado, PAY-U2 Revertido
        history_all = build_unified_payment_history(
            reports=reports,
            confirmed_payments=confirmed,
            allocations_by_payment={},
            unit_code_map={"u-1": "A-101", "u-2": "A-102"},
            target_unit_ids={"u-1", "u-2"},
        )
        self.assertEqual(len(history_all), 2)
        by_status = {entry["status"]: entry for entry in history_all}
        self.assertIn("Confirmado", by_status)
        self.assertIn("Revertido", by_status)
        self.assertEqual(by_status["Confirmado"]["unit_code"], "A-101")
        self.assertEqual(by_status["Revertido"]["unit_code"], "A-102")
        self.assertEqual(by_status["Revertido"]["amount_usd"], 50.0)
        self.assertIn("PAY-U2", by_status["Revertido"]["reversal_reason"])

        # Single unit filter (u-1 only): must NOT fabricate Revertido for u-2
        history_u1 = build_unified_payment_history(
            reports=reports,
            confirmed_payments=confirmed,
            allocations_by_payment={},
            unit_code_map={"u-1": "A-101", "u-2": "A-102"},
            target_unit_ids={"u-1"},
        )
        self.assertEqual(len(history_u1), 1)
        self.assertEqual(history_u1[0]["status"], "Confirmado")
        self.assertEqual(history_u1[0]["unit_code"], "A-101")


if __name__ == "__main__":
    unittest.main()
