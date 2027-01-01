"""Pruebas unitarias para el motor de abonos multimoneda a facturas de proveedores."""

from __future__ import annotations

from decimal import Decimal
import unittest

from condominium_management.services.expense_payments import (
    compute_disbursement_usd,
    compute_expense_payment_summary,
)


class TestExpensePayments(unittest.TestCase):
    def test_partial_usd_and_remaining_ves_disbursements(self) -> None:
        # Factura de $500 USD: abono #1 por $200 USD
        d1 = compute_disbursement_usd(
            amount="200",
            account_currency="USD",
            exchange_rate=None,
            outstanding_usd="500",
        )
        self.assertEqual(d1.source_amount, Decimal("200.00"))
        self.assertEqual(d1.applied_usd, Decimal("200.00"))

        s1 = compute_expense_payment_summary("500", [d1.applied_usd])
        self.assertEqual(s1.paid_usd, Decimal("200.00"))
        self.assertEqual(s1.outstanding_usd, Decimal("300.00"))
        self.assertEqual(s1.payment_status, "Parcial")

        # Abono #2 en VES saldando los $300 restantes a tasa 940.7704
        d2 = compute_disbursement_usd(
            amount=None,
            account_currency="VES",
            exchange_rate="940.7704",
            outstanding_usd=s1.outstanding_usd,
        )
        self.assertEqual(d2.source_currency, "VES")
        self.assertEqual(d2.source_amount, Decimal("282231.12"))
        self.assertEqual(d2.applied_usd, Decimal("300.00"))

        s2 = compute_expense_payment_summary("500", [d1.applied_usd, d2.applied_usd])
        self.assertEqual(s2.paid_usd, Decimal("500.00"))
        self.assertEqual(s2.outstanding_usd, Decimal("0.00"))
        self.assertEqual(s2.payment_status, "Pagado")

        # Tras revertir abono #2 vuelve a Parcial
        s3 = compute_expense_payment_summary("500", [d1.applied_usd])
        self.assertEqual(s3.payment_status, "Parcial")
        self.assertEqual(s3.outstanding_usd, Decimal("300.00"))

    def test_ves_rounding_tolerance_and_overpayment_rejection(self) -> None:
        # $0.01 de redondeo VES -> USD se ajusta al saldo pendiente exacto
        rounded = compute_disbursement_usd(
            amount="100.01",
            account_currency="USD",
            exchange_rate=None,
            outstanding_usd="100.00",
        )
        self.assertEqual(rounded.applied_usd, Decimal("100.00"))

        # Sobrepago > $0.01 se rechaza
        with self.assertRaises(ValueError):
            compute_disbursement_usd(
                amount="100.05",
                account_currency="USD",
                exchange_rate=None,
                outstanding_usd="100.00",
            )

        # VES sin tasa se rechaza
        with self.assertRaises(ValueError):
            compute_disbursement_usd(
                amount="50000",
                account_currency="VES",
                exchange_rate=None,
                outstanding_usd="100.00",
            )

        # Factura ya pagada se rechaza
        with self.assertRaises(ValueError):
            compute_disbursement_usd(
                amount="10",
                account_currency="USD",
                exchange_rate=None,
                outstanding_usd="0.00",
            )

    def test_settle_in_ves_full_recognizes_fx_gain_and_loss(self) -> None:
        # Factura pactada por Bs 100.000 @ 100 = $1.000. Se paga Bs 100.000 cuando BCV subió a 110 -> banco sale $909.09 -> ganancia $90.91
        gain = compute_disbursement_usd(
            amount="100000",
            account_currency="VES",
            exchange_rate="110",
            outstanding_usd="1000.00",
            settle_in_ves_full=True,
        )
        self.assertEqual(gain.source_amount, Decimal("100000.00"))
        self.assertEqual(gain.applied_usd, Decimal("1000.00"))
        self.assertEqual(gain.bank_usd, Decimal("909.09"))
        self.assertEqual(gain.fx_gain_loss_usd, Decimal("90.91"))

        # Si la tasa bajó a 95 -> Bs 100.000 = $1.052.63 -> pérdida cambiaria -$52.63
        loss = compute_disbursement_usd(
            amount="100000",
            account_currency="VES",
            exchange_rate="95",
            outstanding_usd="1000.00",
            settle_in_ves_full=True,
        )
        self.assertEqual(loss.applied_usd, Decimal("1000.00"))
        self.assertEqual(loss.bank_usd, Decimal("1052.63"))
        self.assertEqual(loss.fx_gain_loss_usd, Decimal("-52.63"))

        # No aplica a cuenta USD
        with self.assertRaises(ValueError):
            compute_disbursement_usd(
                amount="100",
                account_currency="USD",
                exchange_rate="110",
                outstanding_usd="100.00",
                settle_in_ves_full=True,
            )


if __name__ == "__main__":
    unittest.main()
