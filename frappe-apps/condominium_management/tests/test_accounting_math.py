"""Pruebas unitarias para el motor matemático contable USD + multi-moneda VES."""

from __future__ import annotations

from decimal import Decimal
import unittest

from condominium_management.services.accounting_math import (
    build_account_ledger_rows,
    build_financial_statements_from_gl,
    compute_conversion_fx_diff,
    compute_fiscal_year_closing_lines,
    compute_ves_revaluation_delta,
    map_expense_category_to_account_code,
    validate_balanced_journal_lines,
    ves_to_erpnext_exchange_rate,
)


class TestAccountingMath(unittest.TestCase):
    def test_ves_to_erpnext_exchange_rate(self) -> None:
        # 1 USD = 100 VES -> 1 VES = 0.01 USD
        self.assertEqual(ves_to_erpnext_exchange_rate("100"), Decimal("0.010000000"))
        self.assertEqual(ves_to_erpnext_exchange_rate("940.7704"), Decimal("0.001062959"))
        with self.assertRaises(ValueError):
            ves_to_erpnext_exchange_rate(0)

    def test_conversion_fx_diff_gain_and_loss(self) -> None:
        # Vendo $100 USD y recibo 95.000 Bs con BCV en 940 -> 95.000/940 = $101.06 -> Ganancia $1.06
        gain = compute_conversion_fx_diff(
            source_currency="USD",
            source_amount="100",
            dest_currency="VES",
            dest_amount="95000",
            bcv_rate_ves_per_usd="940",
        )
        self.assertEqual(gain.source_usd, Decimal("100.00"))
        self.assertEqual(gain.destination_usd, Decimal("101.06"))
        self.assertEqual(gain.gain_usd, Decimal("1.06"))
        self.assertEqual(gain.loss_usd, Decimal("0.00"))

        # Compro $100 USD pagando 96.000 Bs con BCV en 940 -> entrego $102.13 y recibo $100 -> Pérdida $2.13
        loss = compute_conversion_fx_diff(
            source_currency="VES",
            source_amount="96000",
            dest_currency="USD",
            dest_amount="100",
            bcv_rate_ves_per_usd="940",
        )
        self.assertEqual(loss.source_usd, Decimal("102.13"))
        self.assertEqual(loss.destination_usd, Decimal("100.00"))
        self.assertEqual(loss.gain_usd, Decimal("0.00"))
        self.assertEqual(loss.loss_usd, Decimal("2.13"))

    def test_ves_revaluation_delta(self) -> None:
        # Tengo 940.000 Bs registrados en libros a $1.000 (tasa 940). BCV sube a 960 -> fair = $979.17 -> pérdida -$20.83
        rev = compute_ves_revaluation_delta(
            account="Banesco Bs - C1",
            account_name="Banesco Bs",
            balance_ves="940000",
            book_balance_usd="1000",
            closing_rate_ves_per_usd="960",
        )
        self.assertEqual(rev.fair_balance_usd, Decimal("979.17"))
        self.assertEqual(rev.diff_usd, Decimal("-20.83"))

    def test_validate_balanced_journal_lines(self) -> None:
        dr, cr = validate_balanced_journal_lines(
            [
                {"account": "5.1.01", "debit": "125.50", "credit": "0"},
                {"account": "2.1.01", "debit": "0", "credit": "125.50"},
            ]
        )
        self.assertEqual((dr, cr), (Decimal("125.50"), Decimal("125.50")))

        with self.assertRaises(ValueError):
            validate_balanced_journal_lines(
                [
                    {"account": "5.1.01", "debit": "100", "credit": "0"},
                    {"account": "2.1.01", "debit": "0", "credit": "90"},
                ]
            )
        with self.assertRaises(ValueError):
            validate_balanced_journal_lines([{"account": "5.1.01", "debit": "100", "credit": "0"}])

    def test_category_mapping_and_financial_statements_balance(self) -> None:
        self.assertEqual(map_expense_category_to_account_code("Mantenimiento Ascensores"), "5.1.01")
        self.assertEqual(map_expense_category_to_account_code("Servicios Públicos"), "5.1.02")
        self.assertEqual(map_expense_category_to_account_code("Nómina"), "5.1.03")
        self.assertEqual(map_expense_category_to_account_code("Seguros"), "5.1.05")
        self.assertEqual(map_expense_category_to_account_code("Varios"), "5.1.06")

        accounts = [
            {"name": "Zelle - C1", "account_number": "1.1.01.01", "account_name": "Zelle", "root_type": "Asset", "account_currency": "USD", "is_group": 0},
            {"name": "CxC - C1", "account_number": "1.1.03", "account_name": "CxC Propietarios", "root_type": "Asset", "account_currency": "USD", "is_group": 0},
            {"name": "CxP - C1", "account_number": "2.1.01", "account_name": "CxP Proveedores", "root_type": "Liability", "account_currency": "USD", "is_group": 0},
            {"name": "Reserva - C1", "account_number": "3.1.01", "account_name": "Fondo Reserva", "root_type": "Equity", "account_currency": "USD", "is_group": 0},
            {"name": "Cuotas - C1", "account_number": "4.1.01", "account_name": "Cuotas Comunes", "root_type": "Income", "account_currency": "USD", "is_group": 0},
            {"name": "Mant - C1", "account_number": "5.1.01", "account_name": "Mantenimiento", "root_type": "Expense", "account_currency": "USD", "is_group": 0},
        ]
        gl_rows = [
            # Gasto $100
            {"account": "Mant - C1", "posting_date": "2026-12-10", "debit": 100, "credit": 0, "debit_in_account_currency": 100, "credit_in_account_currency": 0},
            {"account": "CxP - C1", "posting_date": "2026-12-10", "debit": 0, "credit": 100, "debit_in_account_currency": 0, "credit_in_account_currency": 100},
            # Cierre $110 ($100 comunes + $10 reserva)
            {"account": "CxC - C1", "posting_date": "2026-12-20", "debit": 110, "credit": 0, "debit_in_account_currency": 110, "credit_in_account_currency": 0},
            {"account": "Cuotas - C1", "posting_date": "2026-12-20", "debit": 0, "credit": 100, "debit_in_account_currency": 0, "credit_in_account_currency": 100},
            {"account": "Reserva - C1", "posting_date": "2026-12-20", "debit": 0, "credit": 10, "debit_in_account_currency": 0, "credit_in_account_currency": 10},
            # Cobro $60 en Zelle
            {"account": "Zelle - C1", "posting_date": "2026-12-21", "debit": 60, "credit": 0, "debit_in_account_currency": 60, "credit_in_account_currency": 0},
            {"account": "CxC - C1", "posting_date": "2026-12-21", "debit": 0, "credit": 60, "debit_in_account_currency": 0, "credit_in_account_currency": 60},
        ]
        stmts = build_financial_statements_from_gl(accounts, gl_rows, "2026-12-01", "2026-12-31")
        self.assertTrue(stmts["trial_balance"]["totals"]["is_balanced"])
        self.assertTrue(stmts["balance_sheet"]["totals"]["is_balanced"])
        self.assertEqual(stmts["balance_sheet"]["totals"]["assets_usd"], 110.0)
        self.assertEqual(stmts["balance_sheet"]["totals"]["liabilities_usd"], 100.0)
        self.assertEqual(stmts["balance_sheet"]["totals"]["equity_usd"], 10.0)
        self.assertEqual(stmts["income_statement"]["totals"]["net_result_usd"], 0.0)

    def test_fiscal_year_closing_and_income_statement_exclusion(self) -> None:
        accounts = [
            {"name": "Zelle - C1", "account_number": "1.1.01.01", "account_name": "Zelle", "root_type": "Asset", "account_currency": "USD", "is_group": 0},
            {"name": "Resultados - C1", "account_number": "3.2.01", "account_name": "Resultados Acumulados", "root_type": "Equity", "account_currency": "USD", "is_group": 0},
            {"name": "Cuotas - C1", "account_number": "4.1.01", "account_name": "Cuotas", "root_type": "Income", "account_currency": "USD", "is_group": 0},
            {"name": "Mant - C1", "account_number": "5.1.01", "account_name": "Mantenimiento", "root_type": "Expense", "account_currency": "USD", "is_group": 0},
        ]
        gl_rows = [
            {"account": "Zelle - C1", "posting_date": "2026-06-15", "debit": 500, "credit": 0, "debit_in_account_currency": 500, "credit_in_account_currency": 0, "voucher_type": "Journal Entry"},
            {"account": "Cuotas - C1", "posting_date": "2026-06-15", "debit": 0, "credit": 500, "debit_in_account_currency": 0, "credit_in_account_currency": 500, "voucher_type": "Journal Entry"},
            {"account": "Mant - C1", "posting_date": "2026-07-10", "debit": 320, "credit": 0, "debit_in_account_currency": 320, "credit_in_account_currency": 0, "voucher_type": "Journal Entry"},
            {"account": "Zelle - C1", "posting_date": "2026-07-10", "debit": 0, "credit": 320, "debit_in_account_currency": 0, "credit_in_account_currency": 320, "voucher_type": "Journal Entry"},
        ]

        closing = compute_fiscal_year_closing_lines(accounts, gl_rows, 2026)
        self.assertTrue(closing["has_entries"])
        self.assertEqual(closing["total_income_usd"], 500.0)
        self.assertEqual(closing["total_expense_usd"], 320.0)
        self.assertEqual(closing["net_result_usd"], 180.0)

        # Simular posteo del Closing Entry el 2026-12-31
        gl_after = list(gl_rows) + [
            {"account": "Cuotas - C1", "posting_date": "2026-12-31", "debit": 500, "credit": 0, "debit_in_account_currency": 500, "credit_in_account_currency": 0, "voucher_type": "Closing Entry"},
            {"account": "Mant - C1", "posting_date": "2026-12-31", "debit": 0, "credit": 320, "debit_in_account_currency": 0, "credit_in_account_currency": 320, "voucher_type": "Closing Entry"},
            {"account": "Resultados - C1", "posting_date": "2026-12-31", "debit": 0, "credit": 180, "debit_in_account_currency": 0, "credit_in_account_currency": 180, "voucher_type": "Closing Entry"},
        ]
        # El Estado de Resultados 2026 sigue mostrando $500 - $320 = $180 aunque ya esté cerrado
        stmts_2026 = build_financial_statements_from_gl(accounts, gl_after, "2026-01-01", "2026-12-31")
        self.assertEqual(stmts_2026["income_statement"]["totals"]["income_usd"], 500.0)
        self.assertEqual(stmts_2026["income_statement"]["totals"]["expenses_usd"], 320.0)
        self.assertEqual(stmts_2026["income_statement"]["totals"]["net_result_usd"], 180.0)
        self.assertTrue(stmts_2026["balance_sheet"]["totals"]["is_balanced"])
        self.assertEqual(stmts_2026["balance_sheet"]["current_result_usd"], 0.0)

        # En 2027, las cuentas nominales arrancan en 0.00 en el Balance de Comprobación
        stmts_2027 = build_financial_statements_from_gl(accounts, gl_after, "2027-01-01", "2027-01-31")
        tb_by_acc = {r["account"]: r for r in stmts_2027["trial_balance"]["rows"]}
        self.assertNotIn("Cuotas - C1", tb_by_acc)
        self.assertNotIn("Mant - C1", tb_by_acc)
        self.assertEqual(tb_by_acc["Resultados - C1"]["opening_credit_usd"], 180.0)

    def test_account_ledger_running_balance_asset_and_liability(self) -> None:
        ledger_asset = build_account_ledger_rows(
            opening_raw_usd="100.00",
            opening_raw_cur="100.00",
            entries=[
                {"name": "GL-1", "posting_date": "2026-12-05", "voucher_type": "Journal Entry", "voucher_no": "JE-1", "remarks": "Cobro", "debit": 50, "credit": 0, "debit_in_account_currency": 50, "credit_in_account_currency": 0},
                {"name": "GL-2", "posting_date": "2026-12-06", "voucher_type": "Journal Entry", "voucher_no": "JE-2", "remarks": "Pago", "debit": 0, "credit": 30, "debit_in_account_currency": 0, "credit_in_account_currency": 30},
            ],
            root_type="Asset",
        )
        self.assertEqual(ledger_asset["opening_balance_usd"], 100.0)
        self.assertEqual(ledger_asset["rows"][0]["running_balance_usd"], 150.0)
        self.assertEqual(ledger_asset["closing_balance_usd"], 120.0)

        # Pasivo (saldo natural acreedor -> raw negativo se muestra positivo)
        ledger_liab = build_account_ledger_rows(
            opening_raw_usd="-200.00",
            opening_raw_cur="-200.00",
            entries=[
                {"name": "GL-3", "posting_date": "2026-12-10", "voucher_type": "Journal Entry", "voucher_no": "JE-3", "remarks": "Abono CxP", "debit": 80, "credit": 0, "debit_in_account_currency": 80, "credit_in_account_currency": 0},
            ],
            root_type="Liability",
        )
        self.assertEqual(ledger_liab["opening_balance_usd"], 200.0)
        self.assertEqual(ledger_liab["closing_balance_usd"], 120.0)


if __name__ == "__main__":
    unittest.main()
