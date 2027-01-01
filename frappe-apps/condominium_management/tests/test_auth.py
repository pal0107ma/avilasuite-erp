from __future__ import annotations

import base64
import json
import unittest

from condominium_management.auth import (
    decode_jwt_payload_unverified,
    decode_userinfo_header,
    extract_identity_from_claims,
    extract_owner_identity_from_claims,
    is_allowed_owner_request_path,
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

    def test_decode_userinfo_and_extract_owner_identity(self) -> None:
        raw_payload = {
            "iss": "http://isolated.localhost:8081/realms/owners",
            "sub": "federated-owner-sub-1",
            "preferred_username": "v12345678",
            "email": "Propietario@Ejemplo.com",
            "email_verified": True,
        }
        b64 = base64.urlsafe_b64encode(json.dumps(raw_payload).encode()).decode().rstrip("=")
        decoded_b64 = decode_userinfo_header(b64)
        decoded_json = decode_userinfo_header(json.dumps(raw_payload))
        self.assertEqual(decoded_b64, raw_payload)
        self.assertEqual(decoded_json, raw_payload)

        owner_ident = extract_owner_identity_from_claims(decoded_b64)
        self.assertEqual(owner_ident["cedula"], "V12345678")
        self.assertEqual(owner_ident["cedula_lower"], "v12345678")
        self.assertEqual(owner_ident["email"], "propietario@ejemplo.com")
        self.assertTrue(owner_ident["email_verified"])

        # Reject unverified or missing email
        for bad_email_claims in (
            {**raw_payload, "email_verified": False},
            {k: v for k, v in raw_payload.items() if k != "email_verified"},
            {**raw_payload, "email": ""},
        ):
            with self.assertRaises(ValueError):
                extract_owner_identity_from_claims(bad_email_claims)

        # Juridical and government profiles (including leading zeros) are accepted and uppercased
        jur_ident = extract_owner_identity_from_claims({**raw_payload, "preferred_username": "j000123456"})
        self.assertEqual(jur_ident["cedula"], "J000123456")
        gov_ident = extract_owner_identity_from_claims({**raw_payload, "preferred_username": "g2000123450"})
        self.assertEqual(gov_ident["cedula"], "G2000123450")

        # Reject wrong realm issuer
        with self.assertRaises(ValueError):
            extract_owner_identity_from_claims(
                {**raw_payload, "iss": "http://isolated.localhost:8081/realms/managers"}
            )

        # Reject malformed cedula or hyphenated format
        for bad_username in ("v01234567", "v-12345678", "j-00012345-6", "x12345678"):
            with self.assertRaises(ValueError, msg=f"Should reject {bad_username!r}"):
                extract_owner_identity_from_claims({**raw_payload, "preferred_username": bad_username})

    def test_owner_path_restriction(self) -> None:
        self.assertTrue(
            is_allowed_owner_request_path("/api/method/condominium_management.api.owners.verify_membership")
        )
        self.assertFalse(
            is_allowed_owner_request_path("/api/method/condominium_management.api.v1.list_workers")
        )
        self.assertFalse(is_allowed_owner_request_path("/api/resource/Condominium Owner"))


if __name__ == "__main__":
    unittest.main()
