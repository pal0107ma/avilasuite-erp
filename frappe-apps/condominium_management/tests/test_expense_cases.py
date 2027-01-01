from __future__ import annotations

from decimal import Decimal
import unittest

from condominium_management.services.ai_copilot import validate_and_normalize_action_card
from condominium_management.services.expense_payments import (
    advance_period_key,
    build_deferred_installment_schedule,
    validate_deferred_installments,
)
from condominium_management.services.notice_pdf import (
    NoticeExpenseLine,
    NoticeFundExpenseLine,
    NoticePdfContext,
    build_notice_pdf_html,
)
from condominium_management.services.settlement_engine import (
    ALLOCATION_ALIQUOT,
    ALLOCATION_EQUAL,
    ALLOCATION_TOWER_ALIQUOT,
    ALLOCATION_TOWER_EQUAL,
    SettlementConfigInput,
    SettlementExpenseInput,
    SettlementUnitInput,
    calculate_monthly_settlement,
)


class TestDeferredInstallments(unittest.TestCase):
    def test_advance_period_key_crosses_year_boundary(self) -> None:
        self.assertEqual(advance_period_key("2026-11", 0), "2026-11")
        self.assertEqual(advance_period_key("2026-11", 1), "2026-12")
        self.assertEqual(advance_period_key("2026-11", 2), "2027-01")
        self.assertEqual(advance_period_key("2026-12", 14), "2028-02")

    def test_build_deferred_schedule_exact_hamilton_cents(self) -> None:
        schedule = build_deferred_installment_schedule(
            total_usd="1000.00",
            start_period_key="2026-12",
            installment_count=3,
        )
        self.assertEqual(len(schedule), 3)
        self.assertEqual([s.period_key for s in schedule], ["2026-12", "2027-01", "2027-02"])
        self.assertEqual([s.amount_usd for s in schedule], [Decimal("333.34"), Decimal("333.33"), Decimal("333.33")])
        self.assertEqual(sum((s.amount_usd for s in schedule), Decimal("0.00")), Decimal("1000.00"))

    def test_validate_custom_deferred_schedule(self) -> None:
        rows = [
            {"period_key": "2026-12", "amount_usd": "1200.00"},
            {"period_key": "2027-01", "amount_usd": "900.00"},
            {"period_key": "2027-02", "amount_usd": "900.00"},
        ]
        res = validate_deferred_installments(total_usd="3000.00", rows=rows)
        self.assertEqual(len(res), 3)
        self.assertEqual(res[0].amount_usd, Decimal("1200.00"))

        with self.assertRaises(ValueError):
            validate_deferred_installments(total_usd="2999.00", rows=rows)

        with self.assertRaises(ValueError):
            validate_deferred_installments(
                total_usd="2000.00",
                rows=[
                    {"period_key": "2026-12", "amount_usd": "1000.00"},
                    {"period_key": "2026-12", "amount_usd": "1000.00"},
                ],
            )


class TestSpecialAllocationAndExtraordinarySettlement(unittest.TestCase):
    def setUp(self) -> None:
        self.units = [
            SettlementUnitInput(unit_code="A-01", aliquot_percent=Decimal("20.0000"), tower_block="A"),
            SettlementUnitInput(unit_code="A-02", aliquot_percent=Decimal("30.0000"), tower_block="A"),
            SettlementUnitInput(unit_code="B-01", aliquot_percent=Decimal("25.0000"), tower_block="B"),
            SettlementUnitInput(unit_code="B-02", aliquot_percent=Decimal("25.0000"), tower_block="B"),
        ]
        self.config = SettlementConfigInput(
            period_key="2026-12",
            exchange_rate_usd_ves=Decimal("50.0000"),
            reserve_fund_percent=Decimal("10.00"),
        )

    def test_equal_split_and_extraordinary_without_reserve(self) -> None:
        expenses = [
            SettlementExpenseInput(
                expense_id="EXP-1",
                description="Vigilancia común",
                expense_type="Común",
                amount_usd=Decimal("1000.00"),
                allocation_basis=ALLOCATION_ALIQUOT,
                apply_reserve_fund=True,
            ),
            SettlementExpenseInput(
                expense_id="EXP-2",
                description="Internet vigilancia partes iguales",
                expense_type="Común",
                amount_usd=Decimal("100.00"),
                allocation_basis=ALLOCATION_EQUAL,
                apply_reserve_fund=False,
            ),
            SettlementExpenseInput(
                expense_id="EXP-3",
                description="Pintura fachada extraordinaria",
                expense_type="Extraordinario",
                amount_usd=Decimal("400.00"),
                allocation_basis=ALLOCATION_ALIQUOT,
                apply_reserve_fund=None,  # Default False para Extraordinario
            ),
        ]
        res = calculate_monthly_settlement(self.units, expenses, self.config)
        # Solo EXP-1 ($1000) genera reserva 10% = $100
        self.assertEqual(res.common_expenses_usd, Decimal("1500.00"))
        self.assertEqual(res.extraordinary_expenses_usd, Decimal("400.00"))
        self.assertEqual(res.reserve_eligible_base_usd, Decimal("1000.00"))
        self.assertEqual(res.reserve_contribution_usd, Decimal("100.00"))
        self.assertEqual(res.grand_total_usd, Decimal("1600.00"))

        by_code = {l.unit_code: l for l in res.lines}
        # A-01: 20%*(1000+400)=280 + 25(igual) = 305 común, 20 reserva
        self.assertEqual(by_code["A-01"].common_share_usd, Decimal("305.00"))
        self.assertEqual(by_code["A-01"].reserve_share_usd, Decimal("20.00"))
        self.assertEqual(by_code["A-01"].total_usd, Decimal("325.00"))

    def test_tower_aliquot_and_tower_equal_allocations(self) -> None:
        expenses = [
            SettlementExpenseInput(
                expense_id="EXP-T1",
                description="Ascensor Torre A (alícuota interna 20:30 = 40%:60%)",
                expense_type="Común",
                amount_usd=Decimal("500.00"),
                allocation_basis=ALLOCATION_TOWER_ALIQUOT,
                target_tower="A",
                apply_reserve_fund=True,
            ),
            SettlementExpenseInput(
                expense_id="EXP-T2",
                description="Bomba Torre B (partes iguales)",
                expense_type="Extraordinario",
                amount_usd=Decimal("200.00"),
                allocation_basis=ALLOCATION_TOWER_EQUAL,
                target_tower="B",
                apply_reserve_fund=False,
            ),
        ]
        res = calculate_monthly_settlement(self.units, expenses, self.config)
        by_code = {l.unit_code: l for l in res.lines}

        # Torre A paga $500 (40%=$200, 60%=$300) + 10% reserva sobre $500 ($20 y $30)
        self.assertEqual(by_code["A-01"].common_share_usd, Decimal("200.00"))
        self.assertEqual(by_code["A-01"].reserve_share_usd, Decimal("20.00"))
        self.assertEqual(by_code["A-02"].common_share_usd, Decimal("300.00"))
        self.assertEqual(by_code["A-02"].reserve_share_usd, Decimal("30.00"))

        # Torre B paga $200 en partes iguales ($100 c/u) y $0 reserva
        self.assertEqual(by_code["B-01"].common_share_usd, Decimal("100.00"))
        self.assertEqual(by_code["B-01"].reserve_share_usd, Decimal("0.00"))
        self.assertEqual(by_code["B-02"].common_share_usd, Decimal("100.00"))
        self.assertEqual(by_code["B-02"].reserve_share_usd, Decimal("0.00"))
        self.assertEqual(res.grand_total_usd, Decimal("750.00"))


class TestNoticePdfAndCopilotExpenseExtensions(unittest.TestCase):
    def test_notice_pdf_renders_badges_and_fund_informational_section(self) -> None:
        ctx = NoticePdfContext(
            notice_id="NTC-001",
            period_key="2026-12",
            status="Emitido",
            condominium_name="Residencias Ávila",
            condominium_rif="J-00345678-8",
            condominium_address="Caracas",
            unit_code="A-01",
            owner_name="Luis Palma",
            issue_date="2026-12-26",
            due_date="2027-01-05",
            aliquot_percent=Decimal("25.0000"),
            exchange_rate_usd_ves=Decimal("50.0000"),
            common_expenses_total_usd=Decimal("1000.00"),
            reserve_fund_percent=Decimal("10.00"),
            reserve_contribution_total_usd=Decimal("0.00"),
            exclusive_expenses_total_usd=Decimal("0.00"),
            common_share_usd=Decimal("250.00"),
            reserve_share_usd=Decimal("0.00"),
            exclusive_charges_usd=Decimal("0.00"),
            rounding_adjustment_usd=Decimal("0.00"),
            total_usd=Decimal("250.00"),
            total_ves=Decimal("12500.00"),
            outstanding_usd=Decimal("250.00"),
            expenses=[
                NoticeExpenseLine(
                    category="Mantenimiento",
                    description="Bomba de agua (Cuota 1/3)",
                    expense_type="Extraordinario",
                    original_currency="USD",
                    original_amount=Decimal("1000.00"),
                    amount_usd=Decimal("1000.00"),
                    allocation_label="Torre A · Alícuota",
                    installment_label="Cuota 1/3",
                )
            ],
            fund_executed_expenses=[
                NoticeFundExpenseLine(
                    fund_name="Fondo de Reserva",
                    supplier_name="Bombas C.A.",
                    description="Reparación de emergencia",
                    amount_usd=Decimal("450.00"),
                )
            ],
        )
        html = build_notice_pdf_html(ctx)
        self.assertIn("Extraordinario", html)
        self.assertIn("Torre A · Alícuota", html)
        self.assertIn("Cuota 1/3", html)
        self.assertIn("Gastos Ejecutados con Cargo a Fondos", html)
        self.assertIn("Fondo de Reserva", html)
        self.assertIn("US$ 450.00", html)

    def test_copilot_validates_extended_create_expense_card(self) -> None:
        card, warnings = validate_and_normalize_action_card(
            {
                "type": "create_expense",
                "title": "Bomba Torre A diferida con inicial",
                "payload": {
                    "period_key": "2026-12",
                    "expense_date": "2026-12-26",
                    "expense_type": "Extraordinario",
                    "allocation_basis": "Por Torre (Alícuota)",
                    "target_tower": "a",
                    "category": "Mantenimiento",
                    "description": "Compra bomba Torre A",
                    "supplier_name": "Bombas C.A.",
                    "original_currency": "USD",
                    "original_amount": 3000,
                    "is_deferred": 1,
                    "installment_count": 3,
                    "initial_payment_mode": "Parcial",
                    "initial_payment_account": "Banco USD",
                    "initial_payment_amount": 1500,
                },
            },
            default_date="2026-12-26",
            default_period_key="2026-12",
            units=[{"name": "u1", "unit_code": "A-01", "tower_block": "A"}],
            active_accounts=[{"name": "ACC-1", "account_name": "Banco USD", "currency": "USD"}],
            leaf_accounts=[],
            pending_reports=[],
            active_funds=[{"name": "F-1", "fund_name": "Fondo de Reserva", "is_default_reserve": 1}],
        )
        self.assertEqual(warnings, [])
        self.assertIsNotNone(card)
        assert card is not None
        p = card["payload"]
        self.assertEqual(p["expense_type"], "Extraordinario")
        self.assertEqual(p["allocation_basis"], "Por Torre (Alícuota)")
        self.assertEqual(p["target_tower"], "A")
        self.assertEqual(p["apply_reserve_fund"], 0)
        self.assertEqual(p["is_deferred"], 1)
        self.assertEqual(p["installment_count"], 3)
        self.assertEqual(p["initial_payment_mode"], "Parcial")
        self.assertEqual(p["initial_payment_account"], "ACC-1")
        self.assertEqual(p["initial_payment_amount"], 1500.0)


if __name__ == "__main__":
    unittest.main()
