from __future__ import annotations

from decimal import Decimal
import unittest

from condominium_management.services.opening_import import validate_opening_payload


class TestOpeningImport(unittest.TestCase):
    def test_csv_and_auto_aliquots_validation(self) -> None:
        units_csv = """unit_code,tower_block,floor,area_m2,owner_name,opening_debt_usd,opening_credit_usd
A-101,Torre A,1,80,Ana Pérez,120.50,0
A-102,Torre A,1,80,Bruno Díaz,0,15.00
A-103,Torre A,1,80,Carla Gómez,40.00,0
"""
        accounts = [
            {"account_name": "Zelle USD", "account_type": "Billetera Digital", "currency": "USD", "opening_balance": "500.00"},
            {"account_name": "Mercantil VES", "account_type": "Banco", "currency": "VES", "opening_balance": "26250.00"},
        ]
        funds = [
            {"fund_name": "Fondo de Reserva", "fund_type": "Reserva", "is_default_reserve": 1, "accounting_balance_usd": "300.00", "available_cash_usd": "200.00"},
        ]

        res = validate_opening_payload(
            units=units_csv,
            accounts=accounts,
            funds=funds,
            auto_calculate_aliquots=True,
        )
        self.assertTrue(res.valid, res.errors)
        self.assertEqual(res.total_aliquot_percent, Decimal("100.0000"))
        self.assertEqual(res.total_units_receivable_usd, Decimal("160.50"))
        self.assertEqual(res.total_units_credit_usd, Decimal("15.00"))
        self.assertEqual(res.total_treasury_usd, Decimal("500.00"))
        self.assertEqual(res.total_treasury_ves, Decimal("26250.00"))

    def test_detects_duplicates_and_invalid_balances(self) -> None:
        res = validate_opening_payload(
            units=[
                {"unit_code": "A-101", "area_m2": 80, "aliquot_percent": 50, "opening_debt_usd": 10, "opening_credit_usd": 5},
                {"unit_code": "A-101", "area_m2": 80, "aliquot_percent": 50},
            ],
            accounts=[
                {"account_name": "Caja", "account_type": "Caja", "currency": "EUR", "opening_balance": -10},
            ],
        )
        self.assertFalse(res.valid)
        self.assertGreaterEqual(len(res.errors), 3)


if __name__ == "__main__":
    unittest.main()
