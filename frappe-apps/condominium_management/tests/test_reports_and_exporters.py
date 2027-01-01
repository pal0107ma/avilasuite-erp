from __future__ import annotations

from decimal import Decimal
import io
import unittest
import xml.etree.ElementTree as ET
import zipfile

from condominium_management.services.exporters import (
    accounting_report_to_workbook_sheets,
    export_rows_to_csv,
    export_sheets_to_xlsx,
    report_to_workbook_sheets,
)
from condominium_management.services.reports import (
    ReportExpenseInput,
    ReportFundInput,
    ReportNoticeSummaryInput,
    ReportTreasuryAccountInput,
    ReportTreasuryMovementInput,
    ReportWorkerLiabilityInput,
    build_assembly_financial_package,
    build_expenses_by_category_report,
    build_funds_reconciliation_report,
    build_income_vs_expense_report,
    build_labor_liability_report,
)


class TestReportsAndExporters(unittest.TestCase):
    def test_financial_reports_and_privacy_flag(self) -> None:
        movements = [
            ReportTreasuryMovementInput("TM-1", "2026-12-05", "Ingreso", "", Decimal("0"), "USD", Decimal("500.00")),
            ReportTreasuryMovementInput("TM-2", "2026-12-06", "Ingreso", "", Decimal("0"), "VES", Decimal("5000.00"), Decimal("50.00")),
            ReportTreasuryMovementInput("TM-3", "2026-12-10", "Egreso", "USD", Decimal("220.00"), "", Decimal("0")),
        ]
        expenses = [
            ReportExpenseInput("EXP-1", "2026-12", "2026-12-05", "Común", "Nómina", "Nómina Personal", "USD", Decimal("300.00"), Decimal("300.00"), True),
            ReportExpenseInput("EXP-2", "2026-12", "2026-12-08", "Común", "Mantenimiento", "Ascensores CA", "USD", Decimal("100.00"), Decimal("100.00"), False),
        ]
        notices = [
            ReportNoticeSummaryInput("AV-1", "2026-12", Decimal("440.00"), Decimal("110.00"), False),
            ReportNoticeSummaryInput("AV-OPEN", "OPENING-2026-11-30", Decimal("200.00"), Decimal("0.00"), True),
        ]

        inc_exp = build_income_vs_expense_report(movements, expenses, notices, exchange_rate_usd_ves="50.00")
        self.assertEqual(inc_exp["cash_basis"]["income_total_equiv_usd"], "600.00")
        self.assertEqual(inc_exp["cash_basis"]["expense_total_equiv_usd"], "220.00")
        self.assertEqual(inc_exp["cash_basis"]["net_cash_equiv_usd"], "380.00")
        self.assertEqual(inc_exp["accrual_basis"]["billed_notices_usd"], "440.00")
        self.assertEqual(inc_exp["accrual_basis"]["collection_rate_percent"], "75.00")

        by_cat = build_expenses_by_category_report(expenses, period_key="2026-12")
        self.assertEqual(by_cat["grand_total_usd"], "400.00")
        self.assertEqual(by_cat["categories"][0]["category"], "Nómina")
        self.assertEqual(by_cat["categories"][0]["share_percent"], "75.00")

        funds_rep = build_funds_reconciliation_report(
            funds=[
                ReportFundInput("Fondo de Reserva", "Reserva", "Activo", Decimal("500.00"), Decimal("400.00"), Decimal("5000.00")),
                ReportFundInput("Fondo Prestaciones", "Prestaciones", "Activo", Decimal("600.00"), Decimal("300.00"), Decimal("0.00")),
            ],
            accounts=[
                ReportTreasuryAccountInput("Zelle", "Billetera Digital", "USD", "BofA", "Fondo de Reserva", Decimal("400.00"), "Activa"),
                ReportTreasuryAccountInput("Banesco VES", "Banco", "VES", "Banesco", "Fondo de Reserva", Decimal("5000.00"), "Activa"),
            ],
            as_of_date="2026-12-20",
            exchange_rate_usd_ves="50.00",
        )
        # Fondo Reserva: 400 + (5000/50=100) = 500 -> cobertura 100.00%
        self.assertEqual(funds_rep["funds"][0]["available_cash_equiv_usd"], "500.00")
        self.assertEqual(funds_rep["funds"][0]["coverage_percent"], "100.00")
        self.assertEqual(funds_rep["summary"]["total_treasury_equiv_usd"], "500.00")

        workers = [
            ReportWorkerLiabilityInput(
                worker_code="TRAB-001",
                full_name="Ana Conserje",
                position="Conserje",
                hire_date="2025-01-01",
                status="Activo",
                base_monthly_usd=Decimal("300.00"),
                accumulated_guarantee_usd=Decimal("400.00"),
                accumulated_interest_usd=Decimal("20.00"),
                accumulated_advances_usd=Decimal("50.00"),
                accumulated_vacation_provision_usd=Decimal("60.00"),
                accumulated_profit_sharing_provision_usd=Decimal("40.00"),
            )
        ]
        # Modo Junta (oculta sueldos individuales)
        labor_board = build_labor_liability_report(
            workers, "2026-12-20", payroll_fund_cash_usd="300.00", exchange_rate_usd_ves="50.00", hide_individual_salaries=True
        )
        self.assertEqual(labor_board["workers"], [])
        self.assertEqual(labor_board["active_workers_count"], 1)

        # Modo Admin (incluye detalle individual)
        labor_admin = build_labor_liability_report(
            workers, "2026-12-20", payroll_fund_cash_usd="300.00", exchange_rate_usd_ves="50.00", hide_individual_salaries=False
        )
        self.assertEqual(len(labor_admin["workers"]), 1)
        self.assertEqual(labor_admin["workers"][0]["worker_code"], "TRAB-001")

        # Paquete de Asamblea + exportación CSV y XLSX multi-hoja
        delinq_stub = {
            "total_units": 3,
            "delinquent_units": 1,
            "total_outstanding_usd": "110.00",
            "total_outstanding_ves": "5500.00",
            "total_overdue_usd": "110.00",
            "total_credit_balance_usd": "0.00",
            "buckets": {
                "Al día": {"unit_count": 2, "outstanding_usd": "0.00", "overdue_usd": "0.00"},
                "1 mes": {"unit_count": 1, "outstanding_usd": "110.00", "overdue_usd": "110.00"},
                "2 meses": {"unit_count": 0, "outstanding_usd": "0.00", "overdue_usd": "0.00"},
                "3+ meses": {"unit_count": 0, "outstanding_usd": "0.00", "overdue_usd": "0.00"},
            },
            "units": [
                {
                    "unit_code": "A-01",
                    "owner_name": "Carlos",
                    "outstanding_usd": "110.00",
                    "overdue_usd": "110.00",
                    "credit_balance_usd": "0.00",
                    "overdue_months": 1,
                    "aging_bucket": "1 mes",
                }
            ],
        }
        pkg = build_assembly_financial_package(
            condominium_name="Residencia Ávila",
            as_of_date="2026-12-20",
            delinquency=delinq_stub,
            income_vs_expense=inc_exp,
            expenses_by_category=by_cat,
            funds_reconciliation=funds_rep,
            labor_liability=labor_board,
            period_key="2026-12",
        )
        sheets = report_to_workbook_sheets("assembly", pkg)
        self.assertGreaterEqual(len(sheets), 7)

        csv_bytes = export_rows_to_csv(sheets[0].columns, sheets[0].rows)
        self.assertTrue(csv_bytes.startswith(b"\xef\xbb\xbf"))
        self.assertIn("Residencia Ávila", csv_bytes.decode("utf-8-sig"))

        xlsx_bytes = export_sheets_to_xlsx(sheets)
        with zipfile.ZipFile(io.BytesIO(xlsx_bytes), "r") as zf:
            names = set(zf.namelist())
            self.assertIn("[Content_Types].xml", names)
            self.assertIn("xl/workbook.xml", names)
            self.assertIn("xl/styles.xml", names)
            self.assertIn("xl/worksheets/sheet1.xml", names)
            wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
            sheet_nodes = wb_root.findall(".//{http://schemas.openxmlformats.org/spreadsheetml/2006/main}sheet")
            self.assertEqual(len(sheet_nodes), len(sheets))
            sheet1_xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
            self.assertIn("Residencia Ávila", sheet1_xml)

    def test_accounting_report_exporters(self) -> None:
        stmts = {
            "trial_balance": {
                "rows": [
                    {
                        "account_number": "1.1.01.01",
                        "account_name": "Zelle",
                        "account_currency": "USD",
                        "opening_debit_usd": 0,
                        "opening_credit_usd": 0,
                        "period_debit_usd": 100,
                        "period_credit_usd": 0,
                        "closing_debit_usd": 100,
                        "closing_credit_usd": 0,
                        "balance_account_currency": 100,
                    }
                ],
                "totals": {
                    "opening_debit_usd": 0,
                    "opening_credit_usd": 0,
                    "period_debit_usd": 100,
                    "period_credit_usd": 100,
                    "closing_debit_usd": 100,
                    "closing_credit_usd": 100,
                },
            },
            "balance_sheet": {
                "assets": [{"account_number": "1.1.01.01", "account_name": "Zelle", "account_currency": "USD", "balance_usd": 100, "balance_account_currency": 100}],
                "liabilities": [],
                "equity": [],
                "current_result_usd": 100,
                "totals": {"assets_usd": 100, "liabilities_usd": 0, "liabilities_and_equity_usd": 100},
            },
            "income_statement": {
                "income": [{"account_number": "4.1.01", "account_name": "Cuotas", "amount_usd": 100}],
                "expenses": [],
                "totals": {"income_usd": 100, "expenses_usd": 0, "net_result_usd": 100},
            },
        }
        sheets = accounting_report_to_workbook_sheets("financial_statements", stmts)
        self.assertEqual(len(sheets), 3)
        xlsx = export_sheets_to_xlsx(sheets)
        with zipfile.ZipFile(io.BytesIO(xlsx), "r") as zf:
            self.assertIn("xl/worksheets/sheet3.xml", zf.namelist())

        ledger_sheets = accounting_report_to_workbook_sheets(
            "account_ledger",
            {
                "account_number": "1.1.03",
                "account_currency": "USD",
                "from_date": "2026-01-01",
                "to_date": "2026-12-31",
                "opening_balance_usd": 0,
                "opening_balance_account_currency": 0,
                "total_debit_usd": 110,
                "total_credit_usd": 60,
                "closing_balance_usd": 50,
                "closing_balance_account_currency": 50,
                "rows": [
                    {"posting_date": "2026-12-20", "voucher_no": "JE-1", "voucher_type": "Journal Entry", "remarks": "Cierre", "debit_usd": 110, "credit_usd": 0, "running_balance_usd": 110, "running_balance_account_currency": 110}
                ],
            },
        )
        self.assertEqual(len(ledger_sheets), 1)
        csv_bytes = export_rows_to_csv(ledger_sheets[0].columns, ledger_sheets[0].rows)
        self.assertIn("SALDO INICIAL", csv_bytes.decode("utf-8-sig"))


if __name__ == "__main__":
    unittest.main()
