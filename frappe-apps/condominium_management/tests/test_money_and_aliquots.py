from __future__ import annotations

from decimal import Decimal
import unittest

from condominium_management.services.aliquot import (
    calculate_aliquots_by_area,
    hamilton_allocate,
    validate_aliquot_sum,
)
from condominium_management.services.money import (
    normalize_rif,
    quantize_money,
    to_decimal,
    usd_to_ves,
    validate_period_key,
    ves_to_usd,
)


class TestMoneyAndAliquots(unittest.TestCase):
    def test_decimal_conversions_avoid_binary_float_artifacts(self) -> None:
        self.assertEqual(quantize_money(to_decimal(0.1) + to_decimal(0.2)), Decimal("0.30"))
        self.assertEqual(quantize_money("10.005"), Decimal("10.01"))
        self.assertEqual(to_decimal(None), Decimal("0"))
        with self.assertRaises(ValueError):
            to_decimal(True)
        with self.assertRaises(ValueError):
            to_decimal("NaN")
        with self.assertRaises(ValueError):
            to_decimal("abc")

    def test_usd_ves_conversions(self) -> None:
        rate = Decimal("52.451200")
        self.assertEqual(usd_to_ves(Decimal("100.00"), rate), Decimal("5245.12"))
        self.assertEqual(ves_to_usd(Decimal("5245.12"), rate), Decimal("100.00"))
        with self.assertRaises(ValueError):
            usd_to_ves(Decimal("10"), Decimal("0"))
        with self.assertRaises(ValueError):
            ves_to_usd(Decimal("10"), Decimal("-1"))

    def test_period_key_and_rif_validation(self) -> None:
        self.assertEqual(validate_period_key("2026-12"), (2026, 12))
        self.assertEqual(validate_period_key(" 2026-01 "), (2026, 1))
        for bad in ("2026-00", "2026-13", "26-12", "2026/12", ""):
            with self.assertRaises(ValueError):
                validate_period_key(bad)

        self.assertEqual(normalize_rif(" j-12345678-9 "), "J-12345678-9")
        self.assertEqual(normalize_rif("v-12345678"), "V-12345678")
        with self.assertRaises(ValueError):
            normalize_rif("X-123")

    def test_calculate_aliquots_by_area_sums_to_exact_100_percent(self) -> None:
        # 3 unidades idénticas: 33.3333 * 3 = 99.9999 -> residuo 0.0001 asignado determinísticamente a A-101
        res = calculate_aliquots_by_area([("A-103", 80), ("A-101", 80), ("A-102", 80)])
        self.assertEqual(sum(res.values()), Decimal("100.0000"))
        self.assertEqual(res["A-101"], Decimal("33.3334"))
        self.assertEqual(res["A-102"], Decimal("33.3333"))
        self.assertEqual(res["A-103"], Decimal("33.3333"))

        # Áreas desiguales
        unequal = calculate_aliquots_by_area([("A-1", "75.50"), ("A-2", "112.25"), ("PH-1", "180.00")])
        self.assertEqual(sum(unequal.values()), Decimal("100.0000"))

    def test_hamilton_allocate_zero_and_errors(self) -> None:
        zeros = hamilton_allocate(Decimal("0.00"), [("U1", 50), ("U2", 50)])
        self.assertEqual(zeros, {"U1": Decimal("0.00"), "U2": Decimal("0.00")})
        with self.assertRaises(ValueError):
            hamilton_allocate(Decimal("10.00"), [("U1", 0)])
        with self.assertRaises(ValueError):
            hamilton_allocate(Decimal("-5.00"), [("U1", 100)])

    def test_validate_aliquot_sum(self) -> None:
        ok = validate_aliquot_sum([("U1", "50.0000"), ("U2", "50.0000")])
        self.assertTrue(ok.valid)
        self.assertEqual(ok.total_percent, Decimal("100.0000"))

        within_tol = validate_aliquot_sum([("U1", "50.0000"), ("U2", "49.9950")], tolerance="0.0100")
        self.assertTrue(within_tol.valid)

        out_of_tol = validate_aliquot_sum([("U1", "50.0000"), ("U2", "49.5000")], tolerance="0.0100")
        self.assertFalse(out_of_tol.valid)
        self.assertIsNotNone(out_of_tol.error)

        zero_unit = validate_aliquot_sum([("U1", "100.0000"), ("U2", "0.0000")])
        self.assertFalse(zero_unit.valid)


if __name__ == "__main__":
    unittest.main()
