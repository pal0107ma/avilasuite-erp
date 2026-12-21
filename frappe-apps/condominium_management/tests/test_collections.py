from __future__ import annotations

from decimal import Decimal
import unittest

from condominium_management.services.collections import (
    ManualAllocationInput,
    OpenNoticeInput,
    StatementNoticeInput,
    StatementPaymentInput,
    allocate_payment_to_notices,
    build_delinquency_summary,
    build_unit_statement,
)


class TestCollections(unittest.TestCase):
    def test_fifo_allocation_partial_multiple_and_excess_credit(self) -> None:
        notices = [
            OpenNoticeInput("AV-2026-11-A-101", "2026-11", "2026-12-05", Decimal("60.00")),
            OpenNoticeInput("AV-2026-10-A-101", "2026-10", "2026-11-05", Decimal("40.00")),
        ]

        # Pago parcial de $30 imputa primero al aviso más antiguo (2026-10)
        partial = allocate_payment_to_notices(Decimal("30.00"), notices)
        self.assertEqual(partial.allocated_total_usd, Decimal("30.00"))
        self.assertEqual(partial.excess_credit_usd, Decimal("0.00"))
        self.assertEqual(len(partial.allocations), 1)
        self.assertEqual(partial.allocations[0].notice_id, "AV-2026-10-A-101")
        self.assertEqual(partial.allocations[0].outstanding_after_usd, Decimal("10.00"))

        # Pago con excedente ($125 sobre $100 pendientes -> $25 a saldo a favor)
        excess = allocate_payment_to_notices(Decimal("125.00"), notices)
        self.assertEqual(excess.allocated_total_usd, Decimal("100.00"))
        self.assertEqual(excess.excess_credit_usd, Decimal("25.00"))
        self.assertEqual([a.notice_id for a in excess.allocations], ["AV-2026-10-A-101", "AV-2026-11-A-101"])
        self.assertEqual(excess.allocations[0].outstanding_after_usd, Decimal("0.00"))
        self.assertEqual(excess.allocations[1].outstanding_after_usd, Decimal("0.00"))

    def test_manual_allocation_and_errors(self) -> None:
        notices = [
            OpenNoticeInput("AV-2026-10-A-101", "2026-10", "2026-11-05", Decimal("40.00")),
            OpenNoticeInput("AV-2026-11-A-101", "2026-11", "2026-12-05", Decimal("60.00")),
        ]
        res = allocate_payment_to_notices(
            Decimal("50.00"),
            notices,
            manual_allocations=[ManualAllocationInput("AV-2026-11-A-101", Decimal("50.00"))],
        )
        self.assertEqual(res.allocations[0].notice_id, "AV-2026-11-A-101")
        self.assertEqual(res.allocations[0].outstanding_after_usd, Decimal("10.00"))
        self.assertEqual(res.excess_credit_usd, Decimal("0.00"))

        with self.assertRaises(ValueError):
            allocate_payment_to_notices(
                Decimal("50.00"),
                notices,
                manual_allocations=[ManualAllocationInput("AV-2026-10-A-101", Decimal("45.00"))],
            )
        with self.assertRaises(ValueError):
            allocate_payment_to_notices(
                Decimal("30.00"),
                notices,
                manual_allocations=[ManualAllocationInput("AV-2026-10-A-101", Decimal("35.00"))],
            )

    def test_statement_and_delinquency_buckets(self) -> None:
        st_delinquent = build_unit_statement(
            unit_code="A-101",
            owner_name="Ana Pérez",
            notices=[
                StatementNoticeInput("AV-2026-09-A-101", "2026-09", "2026-09-25", "2026-10-05", Decimal("50.00"), Decimal("2500.00"), Decimal("50.00"), "Emitido"),
                StatementNoticeInput("AV-2026-10-A-101", "2026-10", "2026-10-25", "2026-11-05", Decimal("60.00"), Decimal("3000.00"), Decimal("20.00"), "Parcial"),
            ],
            payments=[
                StatementPaymentInput("PAY-1", "2026-11-10", "Zelle", "USD", Decimal("40.00"), Decimal("40.00"), Decimal("40.00"), Decimal("0.00"), "ZEL-01"),
            ],
            credit_balance_usd=Decimal("0.00"),
            as_of_date="2026-12-20",
            exchange_rate_usd_ves=Decimal("50.00"),
        )
        self.assertEqual(st_delinquent["outstanding_usd"], "70.00")
        self.assertEqual(st_delinquent["outstanding_ves"], "3500.00")
        self.assertEqual(st_delinquent["overdue_months"], 2)
        self.assertEqual(st_delinquent["aging_bucket"], "2 meses")
        self.assertEqual(st_delinquent["ledger"][-1]["running_balance_usd"], "70.00")

        st_current = build_unit_statement(
            unit_code="A-102",
            owner_name="Bruno Díaz",
            notices=[],
            payments=[],
            credit_balance_usd=Decimal("15.00"),
            as_of_date="2026-12-20",
            exchange_rate_usd_ves=Decimal("50.00"),
        )
        self.assertEqual(st_current["aging_bucket"], "Al día")
        self.assertEqual(st_current["net_balance_usd"], "-15.00")

        summary = build_delinquency_summary([st_delinquent, st_current])
        self.assertEqual(summary["total_units"], 2)
        self.assertEqual(summary["delinquent_units"], 1)
        self.assertEqual(summary["total_outstanding_usd"], "70.00")
        self.assertEqual(summary["total_credit_balance_usd"], "15.00")
        self.assertEqual(summary["buckets"]["2 meses"]["unit_count"], 1)
        self.assertEqual(summary["buckets"]["Al día"]["unit_count"], 1)


if __name__ == "__main__":
    unittest.main()
