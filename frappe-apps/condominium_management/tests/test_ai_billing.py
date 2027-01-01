from __future__ import annotations

from decimal import Decimal
import unittest

from condominium_management.services.ai_billing import (
    AiBillingConfig,
    DEFAULT_BASE_MONTHLY_TOKENS,
    build_public_billing_snapshot,
    compute_usage_charge,
    evaluate_billing_alerts,
    format_public_activity_item,
    route_copilot_tier,
)


class TestAiBilling(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = AiBillingConfig.from_env(
            {
                "base_monthly_tokens": 5_000_000,
                "markup_multiplier": "2.0",
                "base_model": "gemini-3.5-flash-lite",
                "advanced_model": "gemini-3.5-flash",
            }
        )

    def test_base_usage_inside_5m_pool_costs_zero_to_client_but_tracks_api_cost(self) -> None:
        charge = compute_usage_charge(
            tier="base",
            prompt_tokens=900_000,
            completion_tokens=100_000,
            base_tokens_limit=5_000_000,
            base_tokens_used_before=1_000_000,
            config=self.cfg,
        )
        self.assertEqual(charge.base_tokens_charged, 1_000_000)
        self.assertEqual(charge.overage_tokens_charged, 0)
        self.assertEqual(charge.advanced_tokens_charged, 0)
        self.assertEqual(charge.billable_usd, Decimal("0"))
        # API cost: 0.9 * 0.15 + 0.1 * 0.60 = 0.135 + 0.060 = 0.195000
        self.assertEqual(charge.estimated_api_cost_usd, Decimal("0.195000"))

    def test_base_usage_crossing_5m_boundary_prorates_overage_at_2x(self) -> None:
        charge = compute_usage_charge(
            tier="base",
            prompt_tokens=1_600_000,
            completion_tokens=400_000,
            base_tokens_limit=5_000_000,
            base_tokens_used_before=4_000_000,
            config=self.cfg,
        )
        # Remaining base = 1,000,000; overage = 1,000,000 (50% of 2,000,000 -> 800k in, 200k out)
        self.assertEqual(charge.base_tokens_charged, 1_000_000)
        self.assertEqual(charge.overage_tokens_charged, 1_000_000)
        # Overage billing at 2x (0.30 in / 1.20 out): 0.8 * 0.30 + 0.2 * 1.20 = 0.24 + 0.24 = 0.480000
        self.assertEqual(charge.billable_usd, Decimal("0.480000"))
        # Full API cost: 1.6 * 0.15 + 0.4 * 0.60 = 0.24 + 0.24 = 0.480000
        self.assertEqual(charge.estimated_api_cost_usd, Decimal("0.480000"))

    def test_advanced_tier_never_consumes_5m_base_pool_and_bills_exact_2x(self) -> None:
        charge = compute_usage_charge(
            tier="advanced",
            prompt_tokens=100_000,
            completion_tokens=20_000,
            base_tokens_limit=DEFAULT_BASE_MONTHLY_TOKENS,
            base_tokens_used_before=50_000,
            config=self.cfg,
        )
        self.assertEqual(charge.base_tokens_charged, 0)
        self.assertEqual(charge.advanced_tokens_charged, 120_000)
        # API cost (1.50 / 7.50): 0.1 * 1.50 + 0.02 * 7.50 = 0.15 + 0.15 = 0.300000
        self.assertEqual(charge.estimated_api_cost_usd, Decimal("0.300000"))
        # Billable at 2.0x (3.00 / 15.00): 0.1 * 3.00 + 0.02 * 15.00 = 0.30 + 0.30 = 0.600000
        self.assertEqual(charge.billable_usd, Decimal("0.600000"))

    def test_deterministic_router_routes_operational_vs_complex_and_applies_silent_fallback(self) -> None:
        # Operación rutinaria -> siempre base
        op = route_copilot_tier(
            messages=[{"role": "user", "content": "¿Qué unidades están morosas hoy?"}],
            current_route="/collections",
            can_use_extra_budget=True,
            config=self.cfg,
        )
        self.assertEqual(op.effective_tier, "base")
        self.assertEqual(op.model, "gemini-3.5-flash-lite")
        self.assertFalse(op.fallback_applied)

        # Auditoría / asiento contable con presupuesto disponible -> advanced
        adv = route_copilot_tier(
            messages=[{"role": "user", "content": "Propón un asiento contable para reclasificar el fondo"}],
            current_route="/accounting",
            can_use_extra_budget=True,
            config=self.cfg,
        )
        self.assertEqual(adv.requested_tier, "advanced")
        self.assertEqual(adv.effective_tier, "advanced")
        self.assertEqual(adv.model, "gemini-3.5-flash")
        self.assertFalse(adv.fallback_applied)

        # Misma consulta compleja con tope $0.00 -> fallback silencioso a base
        fb = route_copilot_tier(
            messages=[{"role": "user", "content": "Analiza el pasivo laboral LOTTT y retroactividad"}],
            current_route="/payroll",
            can_use_extra_budget=False,
            config=self.cfg,
        )
        self.assertEqual(fb.requested_tier, "advanced")
        self.assertEqual(fb.effective_tier, "base")
        self.assertEqual(fb.model, "gemini-3.5-flash-lite")
        self.assertTrue(fb.fallback_applied)

    def test_alert_thresholds_80_and_100_percent(self) -> None:
        self.assertEqual(
            evaluate_billing_alerts(
                base_tokens_used=3_999_999,
                base_tokens_limit=5_000_000,
                extra_spend_usd=Decimal("0"),
                extra_budget_cap_usd=Decimal("0"),
            ),
            ("none", "disabled"),
        )
        self.assertEqual(
            evaluate_billing_alerts(
                base_tokens_used=4_000_000,
                base_tokens_limit=5_000_000,
                extra_spend_usd=Decimal("8.00"),
                extra_budget_cap_usd=Decimal("10.00"),
            ),
            ("warning_80", "warning_80"),
        )
        self.assertEqual(
            evaluate_billing_alerts(
                base_tokens_used=5_000_000,
                base_tokens_limit=5_000_000,
                extra_spend_usd=Decimal("10.00"),
                extra_budget_cap_usd=Decimal("10.00"),
            ),
            ("exhausted_100", "exhausted_100"),
        )

    def test_public_dtos_never_expose_model_provider_tier_or_internal_api_cost(self) -> None:
        snap = build_public_billing_snapshot(
            period_key="2027-01",
            base_tokens_limit=5_000_000,
            base_tokens_used=1_250_000,
            extra_budget_cap_usd=Decimal("15.00"),
            extra_spend_usd=Decimal("2.50"),
            requests_count=42,
        )
        for forbidden in ("model", "provider", "tier", "estimated_api_cost_usd", "advanced_tokens_used"):
            self.assertNotIn(forbidden, snap)
        self.assertEqual(snap["estimated_extra_iva_usd"], 0.4)
        self.assertEqual(snap["estimated_extra_total_usd"], 2.9)

        ev = format_public_activity_item(
            {
                "name": "ev-1",
                "event_timestamp": "2027-01-01 18:00:00",
                "user_email": "manager@condo.test",
                "action": "ai_copilot_chat",
                "tier": "advanced",
                "model": "gemini-3.5-flash",
                "provider": "gemini",
                "base_tokens_charged": 0,
                "billable_usd": 0.123456,
                "estimated_api_cost_usd": 0.061728,
                "ok": 1,
            }
        )
        for forbidden in ("model", "provider", "tier", "estimated_api_cost_usd"):
            self.assertNotIn(forbidden, ev)
        self.assertEqual(ev["action_label"], "Consulta al Copiloto IA")
        self.assertEqual(ev["extra_usd"], 0.123456)


if __name__ == "__main__":
    unittest.main()
