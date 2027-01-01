from __future__ import annotations

from decimal import Decimal
import unittest

from condominium_management.services.aliquot import calculate_aliquots_by_area
from condominium_management.services.money import ZERO, quantize_money
from condominium_management.services.settlement_engine import (
    SettlementConfigInput,
    SettlementExpenseInput,
    SettlementUnitInput,
    calculate_monthly_settlement,
)


class TestSettlementEngine(unittest.TestCase):
    def test_three_equal_units_exact_cent_distribution(self) -> None:
        units = [
            SettlementUnitInput("A-03", Decimal("33.3333"), "Carlos"),
            SettlementUnitInput("A-01", Decimal("33.3334"), "Ana"),
            SettlementUnitInput("A-02", Decimal("33.3333"), "Bruno"),
        ]
        expenses = [
            SettlementExpenseInput("EXP-001", "Electricidad áreas comunes", "Común", Decimal("100.00")),
            SettlementExpenseInput("EXP-002", "Reparación llave de paso", "Exclusivo", Decimal("25.00"), "A-02"),
        ]
        config = SettlementConfigInput(
            period_key="2026-12",
            exchange_rate_usd_ves=Decimal("50.000000"),
            reserve_fund_percent=Decimal("10.00"),
        )

        result = calculate_monthly_settlement(units, expenses, config)

        self.assertEqual(result.common_expenses_usd, Decimal("100.00"))
        self.assertEqual(result.reserve_contribution_usd, Decimal("10.00"))
        self.assertEqual(result.exclusive_expenses_usd, Decimal("25.00"))
        self.assertEqual(result.grand_total_usd, Decimal("135.00"))

        self.assertEqual(sum((l.common_share_usd for l in result.lines), ZERO), Decimal("100.00"))
        self.assertEqual(sum((l.reserve_share_usd for l in result.lines), ZERO), Decimal("10.00"))
        self.assertEqual(sum((l.exclusive_charges_usd for l in result.lines), ZERO), Decimal("25.00"))
        self.assertEqual(sum((l.total_usd for l in result.lines), ZERO), Decimal("135.00"))

        by_unit = {l.unit_code: l for l in result.lines}
        self.assertEqual(by_unit["A-02"].exclusive_charges_usd, Decimal("25.00"))
        self.assertEqual(by_unit["A-01"].exclusive_charges_usd, Decimal("0.00"))
        self.assertEqual(by_unit["A-01"].total_ves, quantize_money(by_unit["A-01"].total_usd * Decimal("50")))

    def test_twelve_units_realistic_closing_is_deterministic(self) -> None:
        areas = [
            (f"T1-{i:02d}", Decimal("78.50") if i % 3 else Decimal("115.25"))
            for i in range(1, 13)
        ]
        aliquots = calculate_aliquots_by_area(areas)
        units = [
            SettlementUnitInput(code, aliquots[code], f"Propietario {code}")
            for code, _ in areas
        ]
        expenses = [
            SettlementExpenseInput("EXP-1", "Mantenimiento ascensor", "Común", Decimal("437.89")),
            SettlementExpenseInput("EXP-2", "Agua cisterna", "Común", Decimal("219.45")),
            SettlementExpenseInput("EXP-3", "Pintura fachada", "Extraordinario", Decimal("890.13")),
            SettlementExpenseInput("EXP-4", "Multa mudanza", "Exclusivo", Decimal("40.00"), "T1-04"),
            SettlementExpenseInput("EXP-5", "Destape tubería interna", "Exclusivo", Decimal("65.50"), "T1-09"),
        ]
        config = SettlementConfigInput(
            period_key="2026-12",
            exchange_rate_usd_ves=Decimal("54.782500"),
            reserve_fund_percent=Decimal("10.00"),
        )

        r1 = calculate_monthly_settlement(units, expenses, config)
        r2 = calculate_monthly_settlement(list(reversed(units)), list(reversed(expenses)), config)

        self.assertEqual(r1, r2)
        expected_common = Decimal("437.89") + Decimal("219.45") + Decimal("890.13")
        # Por defecto solo los gastos Comunes generan aporte al Fondo de Reserva (Extraordinario = False)
        expected_reserve = quantize_money((Decimal("437.89") + Decimal("219.45")) * Decimal("0.10"))
        expected_excl = Decimal("105.50")
        self.assertEqual(r1.common_expenses_usd, expected_common)
        self.assertEqual(r1.reserve_contribution_usd, expected_reserve)
        self.assertEqual(r1.exclusive_expenses_usd, expected_excl)
        self.assertEqual(r1.grand_total_usd, expected_common + expected_reserve + expected_excl)
        self.assertEqual(sum((l.total_usd for l in r1.lines), ZERO), r1.grand_total_usd)

    def test_validation_errors(self) -> None:
        units = [
            SettlementUnitInput("A-01", Decimal("50.0000")),
            SettlementUnitInput("A-02", Decimal("50.0000")),
        ]
        valid_exp = [SettlementExpenseInput("EXP-1", "Luz", "Común", Decimal("100.00"))]
        valid_cfg = SettlementConfigInput("2026-12", Decimal("50.00"))

        with self.assertRaises(ValueError):
            calculate_monthly_settlement([], valid_exp, valid_cfg)
        with self.assertRaises(ValueError):
            calculate_monthly_settlement(units, [], valid_cfg)
        with self.assertRaises(ValueError):
            calculate_monthly_settlement(
                units,
                valid_exp,
                SettlementConfigInput("2026-12", Decimal("0")),
            )
        with self.assertRaises(ValueError):
            calculate_monthly_settlement(
                units,
                [SettlementExpenseInput("EXP-2", "Cargo", "Exclusivo", Decimal("10.00"), "NO-EXISTE")],
                valid_cfg,
            )
        with self.assertRaises(ValueError):
            calculate_monthly_settlement(
                [SettlementUnitInput("A-01", Decimal("60.0000")), SettlementUnitInput("A-02", Decimal("30.0000"))],
                valid_exp,
                valid_cfg,
            )


if __name__ == "__main__":
    unittest.main()
