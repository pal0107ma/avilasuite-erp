from __future__ import annotations

from decimal import Decimal
import unittest

from condominium_management.services.treasury import (
    TreasuryMovementInput,
    validate_and_compute_movement,
)


class TestTreasury(unittest.TestCase):
    def test_income_and_expense(self) -> None:
        inc = validate_and_compute_movement(
            TreasuryMovementInput(
                movement_type="Ingreso",
                destination_account="Zelle USD",
                destination_currency="USD",
                destination_amount="150.50",
            )
        )
        self.assertEqual(inc.destination_amount, Decimal("150.50"))
        self.assertEqual(inc.source_amount, Decimal("0.00"))

        exp = validate_and_compute_movement(
            TreasuryMovementInput(
                movement_type="Egreso",
                source_account="Banco Mercantil VES",
                source_currency="VES",
                source_amount="2500.00",
            )
        )
        self.assertEqual(exp.source_amount, Decimal("2500.00"))
        self.assertEqual(exp.destination_amount, Decimal("0.00"))

    def test_same_currency_transfer(self) -> None:
        tr = validate_and_compute_movement(
            TreasuryMovementInput(
                movement_type="Transferencia",
                source_account="Caja USD",
                source_currency="USD",
                source_amount="200.00",
                destination_account="Zelle USD",
                destination_currency="USD",
            )
        )
        self.assertEqual(tr.source_amount, Decimal("200.00"))
        self.assertEqual(tr.destination_amount, Decimal("200.00"))

        with self.assertRaises(ValueError):
            validate_and_compute_movement(
                TreasuryMovementInput(
                    movement_type="Transferencia",
                    source_account="Caja USD",
                    source_currency="USD",
                    source_amount="200.00",
                    destination_account="Caja USD",
                    destination_currency="USD",
                )
            )

        with self.assertRaises(ValueError):
            validate_and_compute_movement(
                TreasuryMovementInput(
                    movement_type="Transferencia",
                    source_account="Caja USD",
                    source_currency="USD",
                    source_amount="200.00",
                    destination_account="Banco VES",
                    destination_currency="VES",
                )
            )

    def test_currency_conversions_usd_ves(self) -> None:
        usd_to_ves_mv = validate_and_compute_movement(
            TreasuryMovementInput(
                movement_type="Conversión",
                source_account="Caja USD",
                source_currency="USD",
                source_amount="100.00",
                destination_account="Banco VES",
                destination_currency="VES",
                exchange_rate="52.500000",
            )
        )
        self.assertEqual(usd_to_ves_mv.source_amount, Decimal("100.00"))
        self.assertEqual(usd_to_ves_mv.destination_amount, Decimal("5250.00"))

        ves_to_usd_mv = validate_and_compute_movement(
            TreasuryMovementInput(
                movement_type="Conversión",
                source_account="Banco VES",
                source_currency="VES",
                source_amount="5250.00",
                destination_account="Caja USD",
                destination_currency="USD",
                exchange_rate="52.500000",
            )
        )
        self.assertEqual(ves_to_usd_mv.destination_amount, Decimal("100.00"))

        # Rechazar tasa faltante o monto convertido incoherente
        with self.assertRaises(ValueError):
            validate_and_compute_movement(
                TreasuryMovementInput(
                    movement_type="Conversión",
                    source_account="Caja USD",
                    source_currency="USD",
                    source_amount="100.00",
                    destination_account="Banco VES",
                    destination_currency="VES",
                )
            )
        with self.assertRaises(ValueError):
            validate_and_compute_movement(
                TreasuryMovementInput(
                    movement_type="Conversión",
                    source_account="Caja USD",
                    source_currency="USD",
                    source_amount="100.00",
                    destination_account="Banco VES",
                    destination_currency="VES",
                    destination_amount="4000.00",
                    exchange_rate="52.500000",
                )
            )


if __name__ == "__main__":
    unittest.main()
