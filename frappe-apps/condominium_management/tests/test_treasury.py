from __future__ import annotations

from decimal import Decimal
import unittest

from condominium_management.services.treasury import (
    TreasuryMovementInput,
    build_account_statement_ledger,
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

    def test_transfer_and_conversion_with_igtf_fee_and_derived_rate(self) -> None:
        tr_fee = validate_and_compute_movement(
            TreasuryMovementInput(
                movement_type="Transferencia",
                source_account="Banco USD",
                source_currency="USD",
                source_amount="100.00",
                destination_account="Caja USD",
                destination_currency="USD",
                bank_fee_amount="3.00",
            )
        )
        self.assertEqual(tr_fee.source_amount, Decimal("100.00"))
        self.assertEqual(tr_fee.destination_amount, Decimal("100.00"))
        self.assertEqual(tr_fee.bank_fee_amount, Decimal("3.00"))
        self.assertEqual(tr_fee.total_source_debit, Decimal("103.00"))

        # Conversión con monto neto recibido sin tasa explícita -> deriva tasa real
        conv = validate_and_compute_movement(
            TreasuryMovementInput(
                movement_type="Conversión",
                source_account="Banco USD",
                source_currency="USD",
                source_amount="100.00",
                destination_account="Banco VES",
                destination_currency="VES",
                destination_amount="5180.00",
                bank_fee_amount="3.00",
            )
        )
        self.assertEqual(conv.exchange_rate, Decimal("51.800000"))
        self.assertEqual(conv.destination_amount, Decimal("5180.00"))
        self.assertEqual(conv.bank_fee_amount, Decimal("3.00"))
        self.assertEqual(conv.total_source_debit, Decimal("103.00"))

    def test_account_statement_ledger_running_balance_fees_and_reconciliation(self) -> None:
        acc_id = "TA-USD-1"
        movements = [
            {
                "name": "TM-1",
                "creation": "2026-12-01 08:00:00",
                "movement_date": "2026-12-01",
                "movement_type": "Saldo Inicial",
                "destination_account": acc_id,
                "destination_amount": 500.0,
                "is_reconciled": 1,
            },
            {
                "name": "TM-2",
                "creation": "2026-12-05 10:00:00",
                "movement_date": "2026-12-05",
                "movement_type": "Transferencia",
                "source_account": acc_id,
                "source_amount": 100.0,
                "bank_fee_amount": 3.0,
                "destination_account": "TA-CUST-1",
                "destination_amount": 100.0,
                "is_reconciled": 0,
            },
        ]
        stmt = build_account_statement_ledger(
            account_id=acc_id,
            currency="USD",
            movements=movements,
            account_name_map={"TA-CUST-1": "Caja Custodia"},
        )
        self.assertEqual(stmt["book_balance"], 397.0)
        self.assertEqual(stmt["reconciled_balance"], 500.0)
        self.assertEqual(stmt["unreconciled_count"], 1)
        self.assertEqual(stmt["entries"][0]["amount"], 103.0)
        self.assertEqual(stmt["entries"][0]["bank_fee_amount"], 3.0)
        self.assertTrue(stmt["entries"][0]["can_cancel"])
        self.assertFalse(stmt["entries"][1]["can_cancel"])  # TM-1 está conciliado


if __name__ == "__main__":
    unittest.main()
