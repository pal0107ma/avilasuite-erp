from __future__ import annotations

import unittest

from condominium_management.services.ai_copilot import (
    ALLOWED_READ_TOOLS,
    compact_tool_output,
    run_copilot_tool_loop,
    validate_and_normalize_action_card,
)
from condominium_management.services.ai_provider import AiAttachmentInput, AiCompletionResult


class TestAiCopilot(unittest.TestCase):
    def setUp(self) -> None:
        self.units = [{"name": "U-1", "unit_code": "A-101"}, {"name": "U-2", "unit_code": "A-102"}]
        self.accounts = [
            {"name": "ACC-USD", "account_name": "Banesco USD", "currency": "USD", "status": "Activa"},
            {"name": "ACC-VES", "account_name": "Mercantil Bs", "currency": "VES", "status": "Activa"},
        ]
        self.coa = [
            {"name": "5.1.06 - Otros Gastos - C", "account_number": "5.1.06", "account_name": "Otros Gastos", "is_group": 0, "account_currency": "USD"},
            {"name": "1.1.01.01 - Banesco USD - C", "account_number": "1.1.01.01", "account_name": "Banesco USD", "is_group": 0, "account_currency": "USD"},
        ]
        self.pending_reports = [
            {
                "name": "OPR-001",
                "unit": "U-1",
                "unit_code_snapshot": "A-101",
                "payment_date": "2026-12-20",
                "currency": "USD",
                "amount_original": 110.0,
                "treasury_account": "ACC-USD",
            }
        ]

    def test_tool_loop_executes_whitelisted_read_tools_and_blocks_unknown(self) -> None:
        calls: list[str] = []

        def fake_ai(**kwargs):
            if len(calls) == 0:
                calls.append("round1")
                return AiCompletionResult(
                    data={
                        "tool_calls": [
                            {"name": "get_delinquency_summary", "args": {}},
                            {"name": "delete_everything", "args": {}},
                        ],
                        "reply": "",
                    },
                    provider="gemini",
                    model="gemini-2.5-flash",
                )
            calls.append("round2")
            return AiCompletionResult(
                data={"tool_calls": [], "reply": "Hay 2 unidades morosas por $250.", "action_card": None},
                provider="gemini",
                model="gemini-2.5-flash",
            )

        def fake_exec(name: str, args: dict):
            self.assertEqual(name, "get_delinquency_summary")
            return {"delinquent_units": 2, "total_outstanding_usd": "250.00"}

        final_data, executed, provider, model = run_copilot_tool_loop(
            system_prompt="sys",
            initial_user_prompt="morosos?",
            attachments=[],
            tool_executor=fake_exec,
            call_ai_fn=fake_ai,
        )
        self.assertEqual(len(calls), 2)
        self.assertEqual([t["name"] for t in executed], ["get_delinquency_summary"])
        self.assertIn("$250", final_data["reply"])
        self.assertEqual(provider, "gemini")
        self.assertEqual(model, "gemini-2.5-flash")

    def test_validate_create_expense_and_journal_and_payment_cards(self) -> None:
        exp_card, exp_warn = validate_and_normalize_action_card(
            {
                "type": "create_expense",
                "payload": {
                    "supplier_name": "HidroCaracas",
                    "description": "Reparación bomba",
                    "original_currency": "USD",
                    "original_amount": 150,
                    "expense_type": "Común",
                    "category": "Mantenimiento",
                },
            },
            default_date="2026-12-26",
            default_period_key="2026-12",
            units=self.units,
            active_accounts=self.accounts,
            leaf_accounts=self.coa,
            pending_reports=self.pending_reports,
            has_attachment=True,
        )
        self.assertIsNotNone(exp_card)
        self.assertEqual(exp_warn, [])
        self.assertTrue(exp_card["attach_chat_file"])
        self.assertEqual(exp_card["payload"]["period_key"], "2026-12")

        je_card, je_warn = validate_and_normalize_action_card(
            {
                "type": "create_manual_journal_entry",
                "payload": {
                    "user_remark": "Comisión bancaria",
                    "lines": [
                        {"account_number": "5.1.06", "debit": 20, "credit": 0},
                        {"account_number": "1.1.01.01", "debit": 0, "credit": 20},
                    ],
                },
            },
            default_date="2026-12-26",
            default_period_key="2026-12",
            units=self.units,
            active_accounts=self.accounts,
            leaf_accounts=self.coa,
            pending_reports=self.pending_reports,
        )
        self.assertIsNotNone(je_card)
        self.assertEqual(je_warn, [])
        self.assertEqual(je_card["payload"]["total_debit"], 20.0)

        # Rechazar unidad inexistente en register_payment
        bad_pay, pay_warn = validate_and_normalize_action_card(
            {
                "type": "register_payment",
                "payload": {"unit_code": "Z-999", "amount_original": 50, "currency": "USD"},
            },
            default_date="2026-12-26",
            default_period_key="2026-12",
            units=self.units,
            active_accounts=self.accounts,
            leaf_accounts=self.coa,
            pending_reports=self.pending_reports,
        )
        self.assertIsNone(bad_pay)
        self.assertTrue(any("Z-999" in w for w in pay_warn))

        # Validar approve de reporte pendiente
        rev_card, rev_warn = validate_and_normalize_action_card(
            {
                "type": "review_payment_report",
                "payload": {"decision": "approve", "report_name": "OPR-001"},
            },
            default_date="2026-12-26",
            default_period_key="2026-12",
            units=self.units,
            active_accounts=self.accounts,
            leaf_accounts=self.coa,
            pending_reports=self.pending_reports,
        )
        self.assertIsNotNone(rev_card)
        self.assertEqual(rev_warn, [])
        self.assertEqual(rev_card["payload"]["treasury_account"], "ACC-USD")

    def test_tool_loop_sends_attachments_only_on_round_zero_and_accumulates_usage(self) -> None:
        attachment_counts: list[int] = []
        usage_acc: dict[str, int] = {}

        def fake_ai(**kwargs):
            attachment_counts.append(len(kwargs.get("attachments") or []))
            if len(attachment_counts) == 1:
                return AiCompletionResult(
                    data={"tool_calls": [{"name": "list_owners", "args": {"search": "María"}}], "reply": ""},
                    provider="gemini",
                    model="gemini-3.5-flash-lite",
                    usage={"prompt_tokens": 500, "completion_tokens": 40, "total_tokens": 540},
                )
            return AiCompletionResult(
                data={"tool_calls": [], "reply": "Encontré a María Pérez.", "action_card": None},
                provider="gemini",
                model="gemini-3.5-flash-lite",
                usage={"prompt_tokens": 200, "completion_tokens": 30, "total_tokens": 230},
            )

        att = AiAttachmentInput(data=b"%PDF-1.4 fake", content_type="application/pdf", filename="f.pdf")
        final_data, executed, _, _ = run_copilot_tool_loop(
            system_prompt="sys",
            initial_user_prompt="busca a María",
            attachments=[att],
            tool_executor=lambda name, args: {"items": [{"name": "own-1", "full_name": "María Pérez"}]},
            call_ai_fn=fake_ai,
            usage_out=usage_acc,
        )
        self.assertEqual(attachment_counts, [1, 0])
        self.assertEqual(usage_acc["rounds"], 2)
        self.assertEqual(usage_acc["prompt_tokens"], 700)
        self.assertEqual(usage_acc["completion_tokens"], 70)
        self.assertEqual(usage_acc["total_tokens"], 770)
        self.assertEqual([t["name"] for t in executed], ["list_owners"])
        self.assertIn("María", final_data["reply"])

    def test_compact_tool_output_and_extended_read_tools(self) -> None:
        huge = {
            "totals": {"outstanding_usd": 12500.0, "units_count": 200},
            "items": [{"unit_code": f"A-{i:03d}", "notes": "x" * 120} for i in range(200)],
        }
        compacted = compact_tool_output(huge, max_chars=2000)
        self.assertIsInstance(compacted, dict)
        self.assertEqual(compacted["totals"]["outstanding_usd"], 12500.0)
        self.assertTrue(compacted.get("_truncated"))
        self.assertLess(len(compacted["items"]), 200)

        for required_tool in (
            "list_owners",
            "get_owner",
            "list_workers",
            "list_payroll_runs",
            "get_labor_liability_report",
            "get_treasury_account_statement",
            "list_recurring_expense_templates",
        ):
            self.assertIn(required_tool, ALLOWED_READ_TOOLS)


if __name__ == "__main__":
    unittest.main()
