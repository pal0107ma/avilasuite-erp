from __future__ import annotations

import unittest

from condominium_management.services.owner_custody import build_custody_account_ledger


class TestOwnerCustodyLedger(unittest.TestCase):
    def test_running_balance_and_concepts_across_all_movement_types(self) -> None:
        acc_id = "TA-CUST-USD"
        movements = [
            {
                "name": "TM-0001",
                "creation": "2026-12-01 09:00:00",
                "movement_date": "2026-12-01",
                "movement_type": "Saldo Inicial",
                "destination_account": acc_id,
                "destination_amount": 100.0,
                "notes": "Arranque caja chica",
            },
            {
                "name": "TM-0002",
                "creation": "2026-12-05 10:00:00",
                "movement_date": "2026-12-05",
                "movement_type": "Transferencia",
                "source_account": "TA-BANK-USD",
                "source_amount": 250.5,
                "destination_account": acc_id,
                "destination_amount": 250.5,
                "reference_number": "ENT-01",
                "receipt_s3_key": "sites/c1/treasury/2026-12/ent01.pdf",
                "notes": "Efectivo para compras menores",
            },
            {
                "name": "TM-0003",
                "creation": "2026-12-07 14:30:00",
                "movement_date": "2026-12-07",
                "movement_type": "Egreso",
                "source_account": acc_id,
                "source_amount": 80.25,
                "reference_doctype": "Condominium Expense",
                "reference_name": "EXP-2026-00010",
                "notes": "",
            },
            {
                "name": "TM-0004",
                "creation": "2026-12-10 16:00:00",
                "movement_date": "2026-12-10",
                "movement_type": "Transferencia",
                "source_account": acc_id,
                "source_amount": 70.25,
                "destination_account": "TA-BANK-USD",
                "destination_amount": 70.25,
                "notes": "Devolución sobrante",
            },
        ]

        res = build_custody_account_ledger(
            account_id=acc_id,
            currency="USD",
            movements=movements,
            account_name_map={"TA-BANK-USD": "Banesco Panamá USD"},
            expense_map={
                "EXP-2026-00010": {
                    "supplier_name": "Ferretería Ávila",
                    "description": "Compra bombillos pasillo",
                    "invoice_number": "FAC-99",
                    "receipt_s3_key": "sites/c1/expenses/2026-12/fac99.jpg",
                }
            },
        )

        self.assertEqual(res["total_inflows"], 350.5)
        self.assertEqual(res["total_outflows"], 150.5)
        self.assertEqual(res["computed_balance"], 200.0)
        self.assertEqual(res["movement_count"], 4)

        entries = res["entries"]
        # Orden descendente: TM-0004 primero, TM-0001 último
        self.assertEqual([e["movement_id"] for e in entries], ["TM-0004", "TM-0003", "TM-0002", "TM-0001"])
        self.assertEqual(entries[0]["running_balance"], 200.0)
        self.assertEqual(entries[0]["direction"], "out")
        self.assertIn("Devolución enviada a Banesco Panamá USD", entries[0]["concept"])

        # Gasto pagado desde custodia hereda proveedor, factura y comprobante del gasto
        self.assertEqual(entries[1]["running_balance"], 270.25)
        self.assertEqual(entries[1]["signed_amount"], -80.25)
        self.assertIn("Ferretería Ávila", entries[1]["concept"])
        self.assertIn("FAC-99", entries[1]["concept"])
        self.assertEqual(entries[1]["receipt_s3_key"], "sites/c1/expenses/2026-12/fac99.jpg")

        self.assertEqual(entries[2]["running_balance"], 350.5)
        self.assertEqual(entries[2]["direction"], "in")
        self.assertIn("Asignación recibida desde Banesco Panamá USD", entries[2]["concept"])

        self.assertEqual(entries[3]["running_balance"], 100.0)

    def test_conversion_and_limit(self) -> None:
        acc_id = "TA-CUST-VES"
        movements = [
            {
                "name": "TM-1",
                "creation": "2026-12-01 08:00:00",
                "movement_date": "2026-12-01",
                "movement_type": "Ingreso",
                "destination_account": acc_id,
                "destination_amount": 5000.0,
            },
            {
                "name": "TM-2",
                "creation": "2026-12-02 08:00:00",
                "movement_date": "2026-12-02",
                "movement_type": "Conversión",
                "source_account": "TA-USD",
                "source_currency": "USD",
                "source_amount": 100.0,
                "destination_account": acc_id,
                "destination_currency": "VES",
                "destination_amount": 5200.0,
                "exchange_rate": 52.0,
            },
        ]

        res = build_custody_account_ledger(
            account_id=acc_id,
            currency="VES",
            movements=movements,
            account_name_map={"TA-USD": "Caja USD"},
            limit=1,
        )
        self.assertEqual(res["computed_balance"], 10200.0)
        self.assertEqual(res["movement_count"], 2)
        self.assertEqual(len(res["entries"]), 1)
        self.assertIn("Conversión recibida USD→VES", res["entries"][0]["concept"])

    def test_outgoing_transfer_includes_bank_fee_in_running_balance(self) -> None:
        acc_id = "TA-CUST-USD"
        res = build_custody_account_ledger(
            account_id=acc_id,
            currency="USD",
            movements=[
                {
                    "name": "TM-1",
                    "creation": "2026-12-01 08:00:00",
                    "movement_date": "2026-12-01",
                    "movement_type": "Ingreso",
                    "destination_account": acc_id,
                    "destination_amount": 200.0,
                },
                {
                    "name": "TM-2",
                    "creation": "2026-12-02 08:00:00",
                    "movement_date": "2026-12-02",
                    "movement_type": "Transferencia",
                    "source_account": acc_id,
                    "source_amount": 100.0,
                    "bank_fee_amount": 3.0,
                    "destination_account": "TA-BANK",
                    "destination_amount": 100.0,
                },
            ],
            account_name_map={"TA-BANK": "Banco USD"},
        )
        self.assertEqual(res["computed_balance"], 97.0)
        self.assertEqual(res["total_outflows"], 103.0)
        self.assertIn("comisión/IGTF 3.00 USD", res["entries"][0]["concept"])


if __name__ == "__main__":
    unittest.main()
