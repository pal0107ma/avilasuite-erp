from __future__ import annotations

import json
import unittest

from condominium_management.services.ai_provider import (
    AiAttachmentInput,
    AiConfig,
    AiNotConfiguredError,
    AiServiceError,
    call_structured_ai,
    parse_json_object_from_text,
    sanitize_ai_error_message,
)


class TestAiProvider(unittest.TestCase):
    def test_parse_json_from_plain_and_markdown_fences(self) -> None:
        self.assertEqual(parse_json_object_from_text('{"ok": true}'), {"ok": True})
        fenced = 'Aquí tienes:\n```json\n{"amount": 42.5, "currency": "USD"}\n```'
        self.assertEqual(parse_json_object_from_text(fenced), {"amount": 42.5, "currency": "USD"})
        with self.assertRaises(AiServiceError):
            parse_json_object_from_text("esto no es json")

    def test_sanitize_error_redacts_api_keys(self) -> None:
        msg = sanitize_ai_error_message(
            "Error 403 con clave AIzaSySecretKey1234567890 y sk-proj-999999999999",
            api_key="my-custom-key",
        )
        self.assertNotIn("AIzaSySecretKey1234567890", msg)
        self.assertNotIn("sk-proj-999999999999", msg)
        self.assertIn("[REDACTED]", msg)

    def test_unconfigured_provider_raises_not_configured(self) -> None:
        cfg = AiConfig(provider="gemini", api_key="", model="gemini-2.5-flash")
        self.assertFalse(cfg.is_configured)
        with self.assertRaises(AiNotConfiguredError):
            call_structured_ai(system_prompt="sys", user_prompt="hi", config=cfg)

    def test_gemini_adapter_sends_multimodal_payload_and_parses_json(self) -> None:
        captured: dict = {}

        def fake_post(url: str, headers: dict, payload: dict, timeout: int) -> tuple[int, str]:
            captured["url"] = url
            captured["headers"] = headers
            captured["payload"] = payload
            captured["timeout"] = timeout
            return (
                200,
                json.dumps(
                    {
                        "candidates": [
                            {
                                "content": {
                                    "parts": [{"text": '{"supplier_name": "HidroCaracas", "original_amount": 85.0}'}]
                                }
                            }
                        ],
                        "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 25, "totalTokenCount": 125},
                    }
                ),
            )

        cfg = AiConfig(provider="gemini", api_key="test-key", model="gemini-2.5-flash", timeout_seconds=30)
        res = call_structured_ai(
            system_prompt="Extrae JSON",
            user_prompt="Lee factura",
            attachments=[AiAttachmentInput(data=b"%PDF-1.4...", content_type="application/pdf", filename="fact.pdf")],
            config=cfg,
            http_post=fake_post,
        )
        self.assertEqual(res.provider, "gemini")
        self.assertEqual(res.data["supplier_name"], "HidroCaracas")
        self.assertEqual(res.usage["total_tokens"], 125)
        self.assertIn("models/gemini-2.5-flash:generateContent", captured["url"])
        self.assertEqual(captured["headers"]["x-goog-api-key"], "test-key")
        parts = captured["payload"]["contents"][0]["parts"]
        self.assertEqual(parts[1]["inlineData"]["mimeType"], "application/pdf")

    def test_openai_compatible_adapter_works_and_redacts_errors(self) -> None:
        def fake_ok(url: str, headers: dict, payload: dict, timeout: int) -> tuple[int, str]:
            self.assertTrue(url.endswith("/chat/completions"))
            self.assertEqual(headers["Authorization"], "Bearer sk-test-secret-123456")
            return (
                200,
                json.dumps(
                    {
                        "choices": [{"message": {"content": '{"reply": "Hola", "tool_calls": []}'}}],
                        "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
                    }
                ),
            )

        cfg = AiConfig(
            provider="openai_compatible",
            api_key="sk-test-secret-123456",
            model="gpt-4o-mini",
            base_url="https://api.openai.com/v1",
        )
        res = call_structured_ai(
            system_prompt="sys",
            user_prompt="hola",
            config=cfg,
            http_post=fake_ok,
        )
        self.assertEqual(res.provider, "openai_compatible")
        self.assertEqual(res.data["reply"], "Hola")

        def fake_err(url: str, headers: dict, payload: dict, timeout: int) -> tuple[int, str]:
            return 401, json.dumps({"error": {"message": "Invalid key sk-test-secret-123456"}})

        with self.assertRaises(AiServiceError) as ctx:
            call_structured_ai(system_prompt="sys", user_prompt="hola", config=cfg, http_post=fake_err)
        self.assertNotIn("sk-test-secret-123456", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
