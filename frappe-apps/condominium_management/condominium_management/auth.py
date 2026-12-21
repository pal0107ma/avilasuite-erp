"""Autenticación de confianza desde Apache APISIX (JWKS validado, sin roles RF-09 todavía).

Flujo de seguridad:
1. APISIX valida criptográficamente el JWT Bearer contra JWKS de keycloak-isolated (managers).
2. APISIX elimina Authorization/Cookie, pasa el JWT verificado en X-Access-Token e inyecta
   el secreto compartido X-Avila-Gateway-Secret.
3. Este auth_hook valida X-Avila-Gateway-Secret en tiempo constante y mapea/auto-provisiona
   al usuario en Frappe por su correo electrónico como System Manager (punto único para
   incorporar la matriz de roles RF-09 en la siguiente etapa).
"""

from __future__ import annotations

import base64
import hmac
import json
import os
from typing import Any


def verify_gateway_secret(received: str | None, expected: str | None) -> bool:
    if not received or not expected:
        return False
    return hmac.compare_digest(received.strip(), expected.strip())


def decode_jwt_payload_unverified(token: str) -> dict[str, Any]:
    """Decodifica el payload base64url de un JWT cuya firma ya fue verificada por APISIX JWKS."""
    raw = (token or "").strip()
    if raw.lower().startswith("bearer "):
        raw = raw[7:].strip()
    parts = raw.split(".")
    if len(parts) != 3 or not parts[1]:
        raise ValueError("Token JWT malformado en X-Access-Token.")

    segment = parts[1]
    padding = "=" * (-len(segment) % 4)
    try:
        decoded = base64.urlsafe_b64decode(segment + padding)
        payload = json.loads(decoded.decode("utf-8"))
    except Exception as exc:
        raise ValueError(f"No se pudo decodificar el payload del JWT: {exc}") from exc

    if not isinstance(payload, dict):
        raise ValueError("El payload del JWT debe ser un objeto JSON.")
    return payload


def extract_identity_from_claims(claims: dict[str, Any]) -> dict[str, str]:
    sub = str(claims.get("sub") or "").strip()
    email = str(claims.get("email") or "").strip().lower()
    preferred = str(claims.get("preferred_username") or "").strip().lower()

    if not email:
        if "@" in preferred:
            email = preferred
        elif sub:
            email = f"{sub}@avilasuite.local"
        else:
            raise ValueError("El JWT no contiene email, preferred_username ni sub.")

    given_name = str(claims.get("given_name") or "").strip()
    family_name = str(claims.get("family_name") or "").strip()
    full_name = str(claims.get("name") or "").strip()

    if not given_name:
        if full_name:
            parts = full_name.split(" ", 1)
            given_name = parts[0]
            if not family_name and len(parts) > 1:
                family_name = parts[1]
        else:
            given_name = email.split("@", 1)[0]

    return {
        "sub": sub,
        "email": email,
        "first_name": given_name[:140],
        "last_name": family_name[:140],
    }


def _ensure_frappe_staff_user(identity: dict[str, str]) -> str:
    import frappe

    email = identity["email"]
    existing = frappe.db.get_value("User", email, ["name", "enabled"], as_dict=True)
    if existing:
        if not int(existing["enabled"]):
            frappe.throw("El usuario se encuentra deshabilitado en este condominio.", frappe.AuthenticationError)
        return existing["name"]

    prev_user = frappe.session.user
    try:
        frappe.set_user("Administrator")
        user_doc = frappe.get_doc(
            {
                "doctype": "User",
                "email": email,
                "first_name": identity["first_name"],
                "last_name": identity["last_name"],
                "enabled": 1,
                "user_type": "System User",
                "send_welcome_email": 0,
                "roles": [{"role": "System Manager"}],
            }
        )
        user_doc.insert(ignore_permissions=True)
        frappe.db.commit()
        return user_doc.name
    finally:
        if prev_user:
            frappe.set_user(prev_user)


def authenticate_gateway_request() -> None:
    """Frappe auth_hook activado únicamente cuando la petición entra autenticada desde APISIX."""
    import frappe

    if not getattr(frappe.local, "request", None):
        return

    received_secret = frappe.get_request_header("X-Avila-Gateway-Secret")
    if received_secret is None:
        return

    expected_secret = os.environ.get("ERP_GATEWAY_SHARED_SECRET") or frappe.conf.get(
        "erp_gateway_shared_secret"
    )
    if not verify_gateway_secret(received_secret, expected_secret):
        frappe.throw("Invalid gateway secret.", frappe.AuthenticationError)

    token = frappe.get_request_header("X-Access-Token")
    if not token:
        frappe.throw("Missing verified access token from gateway.", frappe.AuthenticationError)

    try:
        claims = decode_jwt_payload_unverified(token)
        identity = extract_identity_from_claims(claims)
    except ValueError as exc:
        frappe.throw(str(exc), frappe.AuthenticationError)

    saved_form_dict = frappe.local.form_dict
    try:
        user_name = _ensure_frappe_staff_user(identity)
        frappe.set_user(user_name)
    finally:
        frappe.local.form_dict = saved_form_dict
    frappe.local.flags.ignore_csrf = True
