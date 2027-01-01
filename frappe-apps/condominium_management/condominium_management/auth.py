"""Autenticación de confianza desde Apache APISIX para realms managers y owners.

Flujo de seguridad:
1. Managers (/v1/condo/*):
   - APISIX valida criptográficamente el JWT Bearer contra JWKS de keycloak-isolated (managers).
   - APISIX inyecta X-Avila-Gateway-Secret, X-Avila-Auth-Realm=managers y X-Access-Token.
   - Este auth_hook mapea/auto-provisiona al operador en Frappe por correo electrónico
     (punto único para incorporar la matriz de roles RF-09).
2. Propietarios (/v1/owners/*):
   - APISIX ejecuta Token Exchange (central/owners -> isolated/owners) e introspección OIDC.
   - APISIX inyecta X-Avila-Gateway-Secret, X-Avila-Auth-Realm=owners y X-Userinfo / X-Access-Token.
   - Este auth_hook valida el issuer /realms/owners, normaliza la cédula (preferred_username),
     restringe estrictamente el path a condominium_management.api.owners.*, nunca otorga roles
     administrativos (usa un Website User técnico sin permisos) y expone la identidad en
     frappe.local.avila_owner_identity.
"""

from __future__ import annotations

import base64
import hmac
import json
import os
from typing import Any

from condominium_management.services.validators import normalize_owner_document

OWNER_GATEWAY_USER_EMAIL = "avila-owner-gateway@avilasuite.local"
OWNER_ALLOWED_PATH_PREFIX = "/api/method/condominium_management.api.owners."


def verify_gateway_secret(received: str | None, expected: str | None) -> bool:
    if not received or not expected:
        return False
    return hmac.compare_digest(received.strip(), expected.strip())


def decode_jwt_payload_unverified(token: str) -> dict[str, Any]:
    """Decodifica el payload base64url de un JWT cuya firma ya fue verificada por APISIX."""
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


def decode_userinfo_header(raw_header: str) -> dict[str, Any]:
    """Decodifica X-Userinfo inyectado por APISIX (JSON plano o Base64/Base64URL)."""
    trimmed = (raw_header or "").strip()
    if not trimmed:
        raise ValueError("Cabecera X-Userinfo vacía.")

    if trimmed.startswith("{"):
        try:
            payload = json.loads(trimmed)
        except Exception as exc:
            raise ValueError(f"JSON inválido en X-Userinfo: {exc}") from exc
    else:
        normalized = trimmed.replace("-", "+").replace("_", "/")
        padding = "=" * (-len(normalized) % 4)
        try:
            decoded = base64.b64decode(normalized + padding).decode("utf-8")
            payload = json.loads(decoded)
        except Exception as exc:
            raise ValueError(f"Base64/JSON inválido en X-Userinfo: {exc}") from exc

    if not isinstance(payload, dict):
        raise ValueError("El contenido de X-Userinfo debe ser un objeto JSON.")
    return payload


def is_allowed_owner_request_path(path: str | None) -> bool:
    """Garantiza que los tokens del realm owners solo alcancen el módulo api.owners."""
    cleaned = (path or "").strip()
    return cleaned.startswith(OWNER_ALLOWED_PATH_PREFIX)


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


def extract_owner_identity_from_claims(claims: dict[str, Any]) -> dict[str, Any]:
    """Extrae y valida la identidad federada del propietario (iss /realms/owners + cédula + email verificado)."""
    iss = str(claims.get("iss") or "").strip()
    sub = str(claims.get("sub") or "").strip()
    if not iss or not iss.rstrip("/").endswith("/realms/owners"):
        raise ValueError("El issuer del token no corresponde al realm owners.")
    if not sub:
        raise ValueError("El token del propietario no contiene un claim sub válido.")

    raw_cedula = str(claims.get("preferred_username") or "").strip()
    if not raw_cedula:
        raise ValueError("El token del propietario no contiene cédula o RIF en preferred_username.")

    email_verified = claims.get("email_verified") is True
    email = str(claims.get("email") or "").strip().lower()
    if not email_verified or not email:
        raise ValueError(
            "El token del propietario debe tener un correo electrónico verificado (email_verified=true)."
        )

    normalized_cedula = normalize_owner_document(raw_cedula)
    return {
        "iss": iss,
        "sub": sub,
        "cedula": normalized_cedula,
        "cedula_lower": normalized_cedula.lower(),
        "email": email,
        "email_verified": True,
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


def _ensure_owner_gateway_user() -> str:
    """Crea/obtiene la cuenta técnica sin privilegios de Desk para peticiones de propietarios."""
    import frappe

    existing = frappe.db.get_value("User", OWNER_GATEWAY_USER_EMAIL, ["name", "enabled"], as_dict=True)
    if existing:
        if not int(existing["enabled"]):
            frappe.throw("El gateway de propietarios se encuentra deshabilitado.", frappe.AuthenticationError)
        return existing["name"]

    prev_user = frappe.session.user
    try:
        frappe.set_user("Administrator")
        user_doc = frappe.get_doc(
            {
                "doctype": "User",
                "email": OWNER_GATEWAY_USER_EMAIL,
                "first_name": "ÁvilaSuite",
                "last_name": "Owners Gateway",
                "enabled": 1,
                "user_type": "Website User",
                "send_welcome_email": 0,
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

    auth_realm = (frappe.get_request_header("X-Avila-Auth-Realm") or "managers").strip().lower()

    if auth_realm == "owners":
        req_path = getattr(frappe.local.request, "path", "") or ""
        if not is_allowed_owner_request_path(req_path):
            frappe.throw(
                "Los tokens de propietarios solo pueden acceder a los endpoints /v1/owners/*.",
                frappe.PermissionError,
            )

        raw_userinfo = frappe.get_request_header("X-Userinfo")
        raw_token = frappe.get_request_header("X-Access-Token")
        try:
            if raw_userinfo:
                claims = decode_userinfo_header(raw_userinfo)
            elif raw_token:
                claims = decode_jwt_payload_unverified(raw_token)
            else:
                raise ValueError("Falta X-Userinfo o X-Access-Token para autenticar al propietario.")
            owner_identity = extract_owner_identity_from_claims(claims)
        except ValueError as exc:
            frappe.throw(str(exc), frappe.AuthenticationError)

        saved_form_dict = frappe.local.form_dict
        try:
            gateway_user = _ensure_owner_gateway_user()
            frappe.set_user(gateway_user)
            frappe.local.avila_owner_identity = owner_identity
        finally:
            frappe.local.form_dict = saved_form_dict
        frappe.local.flags.ignore_csrf = True
        return

    if auth_realm != "managers":
        frappe.throw("Realm de autenticación no soportado.", frappe.AuthenticationError)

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
