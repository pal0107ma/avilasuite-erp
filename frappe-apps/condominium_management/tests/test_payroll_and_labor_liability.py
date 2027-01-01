from __future__ import annotations

from decimal import Decimal
import unittest

from condominium_management.services.labor_liability import (
    calculate_additional_seniority_amount,
    calculate_additional_seniority_days,
    calculate_final_settlement,
    calculate_prestaciones_interest,
    calculate_quarterly_guarantee,
    derive_default_reference_period,
    validate_prestaciones_advance,
)
from condominium_management.services.payroll import (
    LotttParams,
    PayrollConceptInput,
    WorkerPayrollInput,
    WorkerPeriodAdjustment,
    calculate_payroll_run,
    calculate_worker_payroll_slip,
    compute_completed_service_years,
    compute_integral_daily_salary,
    compute_retroactive_service_years,
    compute_vacation_days,
)
from condominium_management.services.payroll_pdf import (
    LaborSettlementPdfContext,
    PayrollSlipPdfContext,
    PayrollSlipPdfItem,
    build_labor_settlement_pdf_html,
    build_payroll_slip_pdf_html,
)


class TestPayrollAndLaborLiability(unittest.TestCase):
    def test_service_years_and_retroactive_fraction(self) -> None:
        # Exactamente 2 años y 6 meses (<= 6 meses -> 2 años retroactivos)
        self.assertEqual(compute_completed_service_years("2024-06-01", "2026-12-01"), 2)
        self.assertEqual(compute_retroactive_service_years("2024-06-01", "2026-12-01"), 2)

        # 2 años, 6 meses y 1 día (> 6 meses -> 3 años retroactivos según Art. 142c)
        self.assertEqual(compute_retroactive_service_years("2024-06-01", "2026-12-02"), 3)

        # Vacaciones: 1er año = 15, 3er año = 17, 20 años = tope 30
        self.assertEqual(compute_vacation_days(0), 15)
        self.assertEqual(compute_vacation_days(1), 15)
        self.assertEqual(compute_vacation_days(3), 17)
        self.assertEqual(compute_vacation_days(25), 30)

    def test_integral_salary_and_quincenal_bimoneda_payroll(self) -> None:
        # Salario base mensual 300 USD -> diario = 10.0000 USD
        # 2 años -> bono vacacional 16 días (alícuota 10 * 16/360 = 0.4444)
        # Utilidades 30 días (alícuota 10 * 30/360 = 0.8333)
        # Integral = 10 + 0.8333 + 0.4444 = 11.2778
        integral = compute_integral_daily_salary("300.00", completed_years=2, params=LotttParams())
        self.assertEqual(integral.daily_base_usd, Decimal("10.0000"))
        self.assertEqual(integral.daily_integral_usd, Decimal("11.2778"))

        concepts = (
            PayrollConceptInput("IVSS_EMP", "IVSS 4%", "Deducción", "Porcentaje del Salario Base", "USD", Decimal("4")),
            PayrollConceptInput("RPE_EMP", "RPE 0.5%", "Deducción", "Porcentaje del Salario Base", "USD", Decimal("0.5")),
            PayrollConceptInput("FAOV_EMP", "FAOV 1%", "Deducción", "Porcentaje del Salario Base", "USD", Decimal("1")),
            PayrollConceptInput("IVSS_PAT", "IVSS Pat 9%", "Aporte Patronal", "Porcentaje del Salario Base", "USD", Decimal("9")),
            PayrollConceptInput("BONO", "Bono Productividad", "Asignación", "Monto Fijo", "VES", Decimal("1000"), affects_integral_salary=True),
        )
        w_usd = WorkerPayrollInput(
            worker_code="W-01",
            full_name="Pedro Conserje",
            position="Conserje",
            hire_date="2024-01-15",
            salary_currency="USD",
            base_salary_monthly=Decimal("300.00"),
            cestaticket_monthly_usd=Decimal("40.00"),
            concepts=concepts,
        )
        w_ves = WorkerPayrollInput(
            worker_code="W-02",
            full_name="Luis Vigilante",
            position="Vigilante",
            hire_date="2025-01-15",
            salary_currency="VES",
            base_salary_monthly=Decimal("10000.00"),  # a tasa 50 => 200 USD mensual => 100 USD quincenal
            cestaticket_monthly_usd=Decimal("40.00"),
            concepts=(),
        )

        run = calculate_payroll_run(
            period_key="2026-12",
            pay_frequency="Quincenal",
            as_of_date="2026-12-15",
            exchange_rate_usd_ves="50.00",
            workers=[w_usd, w_ves],
            include_employer_contributions_in_expense=True,
            include_provisions_in_expense=False,
        )
        slip1 = run.slips[0]
        # W-01 quincenal: SAL_BASE 150 + CESTATICKET 20 + BONO (500 VES / 50 = 10 USD) = 180.00 USD
        self.assertEqual(slip1.gross_earnings_usd, Decimal("180.00"))
        # Deducciones sobre 150 USD: 4% (6.00) + 0.5% (0.75) + 1% (1.50) = 8.25 USD
        self.assertEqual(slip1.total_deductions_usd, Decimal("8.25"))
        self.assertEqual(slip1.net_pay_usd, Decimal("171.75"))
        self.assertEqual(slip1.net_pay_ves, Decimal("8587.50"))
        self.assertEqual(slip1.employer_contributions_usd, Decimal("13.50"))

        slip2 = run.slips[1]
        # W-02 quincenal: 5000 VES / 50 = 100 USD + 20 USD cestaticket = 120.00 USD
        self.assertEqual(slip2.gross_earnings_usd, Decimal("120.00"))
        self.assertEqual(slip2.net_pay_usd, Decimal("120.00"))

        # Costo total condominio = 180 + 120 + 13.50 aportes patronales = 313.50 USD
        self.assertEqual(run.total_condominium_cost_usd, Decimal("313.50"))

    def test_lottt_prestaciones_interest_advance_and_settlement_comparison(self) -> None:
        # Garantía trimestral: 15 días * 12.00 = 180.00 USD
        self.assertEqual(calculate_quarterly_guarantee("12.0000", 15), Decimal("180.00"))

        # Días adicionales: 1 año = 0; 3 años = 4 días; 20 años = tope 30 días
        self.assertEqual(calculate_additional_seniority_days(1), 0)
        self.assertEqual(calculate_additional_seniority_days(3), 4)
        self.assertEqual(calculate_additional_seniority_days(20), 30)
        days, amt = calculate_additional_seniority_amount("10.0000", 4)
        self.assertEqual(days, 6)
        self.assertEqual(amt, Decimal("60.00"))

        # Intereses BCV: 1000 USD * 18% * (30/360) = 15.00 USD
        self.assertEqual(calculate_prestaciones_interest("1000.00", "18.00", 30), Decimal("15.00"))

        # Anticipo Art. 144 (tope 75% de 1000 - 200 = 800 -> máx 600)
        net_g, max_adv = validate_prestaciones_advance("1000.00", "200.00", "500.00", "75")
        self.assertEqual(net_g, Decimal("800.00"))
        self.assertEqual(max_adv, Decimal("600.00"))
        with self.assertRaises(ValueError):
            validate_prestaciones_advance("1000.00", "200.00", "600.01", "75")

        # Escenario 1: Retroactividad > Garantía (3 años 7 meses => 4 años * 30 días = 120 días)
        set1 = calculate_final_settlement(
            hire_date="2023-05-01",
            termination_date="2026-12-15",
            base_monthly_usd="300.00",
            accumulated_guarantee_usd="500.00",
            accumulated_interest_usd="25.00",
            accumulated_advances_usd="100.00",
            accumulated_vacation_provision_usd="80.00",
            accumulated_profit_sharing_provision_usd="70.00",
            available_fund_cash_usd="1000.00",
        )
        self.assertEqual(set1.retroactive_years, 4)
        self.assertEqual(set1.selected_regime, "Retroactividad")
        self.assertGreater(set1.retroactive_prestaciones_usd, Decimal("500.00"))
        self.assertFalse(set1.is_fully_funded)
        self.assertGreater(set1.funding_shortfall_usd, Decimal("0.00"))

        # Escenario 2: Garantía > Retroactividad y vacaciones/utilidades recalculadas al último salario (11 meses -> 275 + 275)
        set2 = calculate_final_settlement(
            hire_date="2026-01-01",
            termination_date="2026-12-15",
            base_monthly_usd="300.00",
            accumulated_guarantee_usd="600.00",
            accumulated_interest_usd="10.00",
            accumulated_advances_usd="50.00",
            accumulated_vacation_provision_usd="40.00",
            accumulated_profit_sharing_provision_usd="30.00",
            available_fund_cash_usd="1500.00",
        )
        self.assertEqual(set2.selected_regime, "Garantía")
        self.assertEqual(set2.applicable_prestaciones_usd, Decimal("600.00"))
        self.assertEqual(set2.fractional_vacation_usd, Decimal("275.00"))
        self.assertEqual(set2.fractional_profit_sharing_usd, Decimal("275.00"))
        self.assertEqual(set2.net_settlement_usd, Decimal("1110.00"))
        self.assertTrue(set2.is_fully_funded)
        self.assertEqual(set2.funding_shortfall_usd, Decimal("0.00"))

        # Escenario 3: Despido Injustificado suma Indemnización Art. 92 igual a applicable_prestaciones_usd
        set3 = calculate_final_settlement(
            hire_date="2026-01-01",
            termination_date="2026-12-15",
            base_monthly_usd="300.00",
            accumulated_guarantee_usd="600.00",
            accumulated_interest_usd="10.00",
            accumulated_advances_usd="50.00",
            accumulated_vacation_provision_usd="40.00",
            accumulated_profit_sharing_provision_usd="30.00",
            available_fund_cash_usd="2000.00",
            termination_reason="Despido Injustificado",
        )
        self.assertEqual(set3.indemnification_usd, Decimal("600.00"))
        self.assertEqual(set3.net_settlement_usd, Decimal("1710.00"))

    def test_payroll_adjustments_reference_periods_and_pdf_html(self) -> None:
        w = WorkerPayrollInput(
            worker_code="W-NOV",
            full_name="Carlos Operador",
            position="Mantenimiento",
            hire_date="2025-01-01",
            salary_currency="USD",
            base_salary_monthly=Decimal("300.00"),  # diario $10, hora $1.25
            cestaticket_monthly_usd=Decimal("0.00"),
            concepts=(),
        )
        adj = WorkerPeriodAdjustment(
            days_worked=Decimal("10"),  # 10/15 de $150 = $100
            overtime_hours=Decimal("4"),  # 4h * $1.25 * 1.5 = $7.50
            holiday_days=Decimal("1"),  # 1d * $10 * 1.5 = $15.00
            bonus_usd=Decimal("20.00"),
            deduction_usd=Decimal("12.50"),
        )
        slip = calculate_worker_payroll_slip(
            worker=w,
            pay_frequency="Quincenal",
            as_of_date="2026-12-15",
            exchange_rate_usd_ves="100.00",
            adjustment=adj,
        )
        # Asignaciones = 100 + 7.50 + 15 + 20 = 142.50; Deducción = 12.50; Neto = 130.00
        self.assertEqual(slip.gross_earnings_usd, Decimal("142.50"))
        self.assertEqual(slip.total_deductions_usd, Decimal("12.50"))
        self.assertEqual(slip.net_pay_usd, Decimal("130.00"))

        self.assertEqual(derive_default_reference_period("Provisión Trimestral", "2026-12-15", 2), "2026-Q4")
        self.assertEqual(derive_default_reference_period("Intereses Prestaciones", "2026-12-15", 2), "2026-12")
        self.assertEqual(derive_default_reference_period("Días Adicionales", "2026-12-15", 3), "AÑO-3")

        slip_html = build_payroll_slip_pdf_html(
            PayrollSlipPdfContext(
                slip_name="PS-2026-00001",
                payroll_run="PR-2026-00001",
                period_key="2026-12",
                pay_frequency="Quincenal",
                start_date="2026-12-01",
                end_date="2026-12-15",
                payment_date="2026-12-15",
                condominium_name="Residencia Ávila",
                condominium_rif="J-12345678-9",
                condominium_address="Caracas",
                worker_code="W-NOV",
                worker_name="Carlos Operador",
                worker_cedula="V20123456",
                worker_position="Mantenimiento",
                hire_date="2025-01-01",
                exchange_rate_usd_ves=Decimal("100"),
                daily_base_salary_usd=Decimal("10"),
                daily_integral_salary_usd=Decimal("11.25"),
                gross_earnings_usd=Decimal("142.50"),
                total_deductions_usd=Decimal("12.50"),
                net_pay_usd=Decimal("130.00"),
                net_pay_ves=Decimal("13000.00"),
                items=[PayrollSlipPdfItem("SAL_BASE", "Salario Base", "Asignación", Decimal("100"), Decimal("10000"))],
            )
        )
        self.assertIn("Art. 106 LOTTT", slip_html)
        self.assertIn("Carlos Operador", slip_html)

        liq_html = build_labor_settlement_pdf_html(
            LaborSettlementPdfContext(
                movement_name="LLM-2026-00001",
                condominium_name="Residencia Ávila",
                condominium_rif="J-12345678-9",
                condominium_address="Caracas",
                worker_code="W-NOV",
                worker_name="Carlos Operador",
                worker_cedula="V20123456",
                worker_position="Mantenimiento",
                hire_date="2025-01-01",
                termination_date="2026-12-15",
                termination_reason="Despido Injustificado",
                service_duration_label="1 año(s), 11 mes(es), 14 día(s)",
                exchange_rate_usd_ves=Decimal("100"),
                daily_integral_salary_usd=Decimal("11.25"),
                selected_regime="Retroactividad",
                accumulated_guarantee_usd=Decimal("400"),
                retroactive_prestaciones_usd=Decimal("675"),
                applicable_prestaciones_usd=Decimal("675"),
                indemnification_usd=Decimal("675"),
                accumulated_interest_usd=Decimal("15"),
                fractional_vacation_usd=Decimal("275"),
                fractional_profit_sharing_usd=Decimal("275"),
                accumulated_advances_usd=Decimal("50"),
                net_settlement_usd=Decimal("1865"),
                net_settlement_ves=Decimal("186500"),
            )
        )
        self.assertIn("Indemnización por Despido Injustificado (Art. 92 LOTTT)", liq_html)
        self.assertIn("finiquito", liq_html.lower())


if __name__ == "__main__":
    unittest.main()
