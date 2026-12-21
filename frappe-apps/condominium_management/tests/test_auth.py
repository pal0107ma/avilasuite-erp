from __future__ import annotations

import base64
import json
import unittest

from condominium_management.auth import (
    decode_jwt_payload_unverified,
    extract_identity_from_claims,
    verify_gateway_secret,
)


def _fake_jwt(payload: dict) -> str:
    hdr = base64.urlsafe_b64encode(json.dumps({"alg": "RS256", "typ": "JWT"}).encode()).decode().rstrip("=")
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    return f"{hdr}.{body}.signature"


class TestGatewayAuth(unittest.TestCase):
    def test_verify_gateway_secret(self) -> None:
        self.assertTrue(verify_gateway_secret("super-secret-123", "super-secret-123"))
        self.assertFalse(verify_gateway_secret("wrong", "super-secret-123"))
        self.assertFalse(verify_gateway_secret("", "super-secret-123"))
        self.assertFalse(verify_gateway_secret("super-secret-123", None))

    def test_decode_jwt_and_extract_identity(self) -> None:
        token = _fake_jwt(
            {
                "sub": "kc-sub-001",
                "email": "Admin.Gestora@Ejemplo.com",
                "given_name": "Ana",
                "family_name": "Pérez",
            }
        )
        claims = decode_jwt_payload_unverified(f"Bearer {token}")
        ident = extract_identity_from_claims(claims)
        self.assertEqual(ident["email"], "admin.gestora@ejemplo.com")
        self.assertEqual(ident["first_name"], "Ana")
        self.assertEqual(ident["last_name"], "Pérez")

        fallback = extract_identity_from_claims({"sub": "kc-99", "name": "Carlos Ruiz"})
        self.assertEqual(fallback["email"], "kc-99@avilasuite.local")
        self.assertEqual(fallback["first_name"], "Carlos")
        self.assertEqual(fallback["last_name"], "Ruiz")

        with self.assertRaises(ValueError):
            decode_jwt_payload_unverified("not-a-jwt")


if __name__ == "__main__":
    unittest.main()
