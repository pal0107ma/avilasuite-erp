"""Pruebas unitarias para el servicio de sincronización automática BCV."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import unittest

from condominium_management.services.exchange_rate_sync import (
    BcvRateQuote,
    DEFAULT_BCV_API_URL,
    build_shared_cache_key,
    format_sync_reference_note,
    get_venezuela_today,
    parse_dolarapi_payload,
    validate_bcv_api_url,
)


class TestExchangeRateSync(unittest.TestCase):
    def test_parse_dolarapi_official_payload(self) -> None:
        payload = {
            "fuente": "oficial",
            "nombre": "Oficial",
            "compra": None,
            "venta": None,
            "promedio": 52.4567891,
            "fechaActualizacion": "2026-12-20T16:00:00.000Z",
        }
        quote = parse_dolarapi_payload(payload, source_url=DEFAULT_BCV_API_URL)
        self.assertEqual(quote.rate, Decimal("52.456789"))
        self.assertEqual(quote.currency, "USD")
        self.assertEqual(quote.updated_at, "2026-12-20T16:00:00.000Z")
        self.assertEqual(quote.source_name, "Oficial")

        roundtrip = BcvRateQuote.from_cache_dict(quote.to_cache_dict())
        self.assertEqual(roundtrip, quote)

    def test_parse_rejects_invalid_payloads(self) -> None:
        with self.assertRaises(ValueError):
            parse_dolarapi_payload({"moneda": "EUR", "promedio": 55.1})
        with self.assertRaises(ValueError):
            parse_dolarapi_payload({"moneda": "USD", "promedio": 0})
        with self.assertRaises(ValueError):
            parse_dolarapi_payload({"moneda": "USD", "promedio": -10})
        with self.assertRaises(ValueError):
            parse_dolarapi_payload({"moneda": "USD"})

    def test_validate_bcv_api_url(self) -> None:
        self.assertEqual(validate_bcv_api_url(""), "")
        self.assertEqual(
            validate_bcv_api_url("  https://ve.dolarapi.com/v1/dolares/oficial  "),
            "https://ve.dolarapi.com/v1/dolares/oficial",
        )
        for bad in ("ftp://example.com/rate", "javascript:alert(1)", "ve.dolarapi.com/v1/dolares/oficial", "http://"):
            with self.assertRaises(ValueError, msg=f"Expected {bad!r} to fail"):
                validate_bcv_api_url(bad)

    def test_get_venezuela_today_midnight_boundary(self) -> None:
        # 2026-12-21 02:30 UTC == 2026-12-20 22:30 VET (UTC-4)
        utc_dt = datetime(2026, 12, 21, 2, 30, 0, tzinfo=timezone.utc)
        self.assertEqual(get_venezuela_today(utc_dt), "2026-12-20")

        # 2026-12-21 04:05 UTC == 2026-12-21 00:05 VET (UTC-4)
        utc_next = datetime(2026, 12, 21, 4, 5, 0, tzinfo=timezone.utc)
        self.assertEqual(get_venezuela_today(utc_next), "2026-12-21")

    def test_shared_cache_key_is_deterministic_and_scoped_by_url_and_date(self) -> None:
        k1 = build_shared_cache_key(DEFAULT_BCV_API_URL, "2026-12-20")
        k2 = build_shared_cache_key(DEFAULT_BCV_API_URL, "2026-12-20")
        k_next_day = build_shared_cache_key(DEFAULT_BCV_API_URL, "2026-12-21")
        k_other_url = build_shared_cache_key("https://api.example.com/bcv", "2026-12-20")

        self.assertEqual(k1, k2)
        self.assertNotEqual(k1, k_next_day)
        self.assertNotEqual(k1, k_other_url)
        self.assertTrue(k1.startswith("avilasuite:bcv_rate:"))

    def test_format_sync_reference_note(self) -> None:
        q = BcvRateQuote(
            rate=Decimal("52.500000"),
            source_url=DEFAULT_BCV_API_URL,
            updated_at="2026-12-20T16:00:00.000Z",
        )
        auto_note = format_sync_reference_note(q, manual_trigger=False)
        manual_note = format_sync_reference_note(q, manual_trigger=True)
        self.assertIn("automática", auto_note)
        self.assertIn("manual", manual_note)
        self.assertIn(DEFAULT_BCV_API_URL, auto_note)


if __name__ == "__main__":
    unittest.main()
