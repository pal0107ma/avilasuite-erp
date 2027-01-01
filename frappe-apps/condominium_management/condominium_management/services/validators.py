"""Validadores y normalizadores estrictos compartidos entre DocTypes (espejo de Joi frontend)."""

from __future__ import annotations

import re

# Cédula natural venezolana sin guion (V o E + 6 a 9 dígitos sin cero delante, ej. V32145380, E81234567)
CEDULA_PATTERN = re.compile(r"^[VE][1-9][0-9]{5,8}$")

# RIF jurídico venezolano con guiones (referencia para formatos fiscales de condominio)
JURIDICAL_RIF_PATTERN = re.compile(r"^[JjGg]-[0-9]{8,9}-[0-9]$")

# Propietario (sin guiones, prefijo en MAYÚSCULA):
# - Persona natural (V/E): 6 a 9 dígitos sin cero inicial (ej. V32145380, E81234567)
# - Persona jurídica o gobierno (J/G): 9 a 10 dígitos incluyendo verificador, admite ceros delante (ej. J000123456, G2000123450)
OWNER_DOCUMENT_PATTERN = re.compile(
    r"^(?:[VE][1-9][0-9]{5,8}|[JG][0-9]{9,10})$"
)

# Correo electrónico estándar (compatible con dominios modernos y .local en pruebas)
EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$")

# Teléfono venezolano local (0412-1234567, 02121234567) o internacional E.164 (+584121234567)
PHONE_PATTERN = re.compile(r"^(?:\+[1-9][0-9]{7,14}|0[1-9][0-9]{2}-?[0-9]{7})$")


def normalize_cedula(value: str | None) -> str:
    """Valida y normaliza una cédula venezolana natural sin guion (V/E, 6-9 dígitos sin cero inicial).

    Acepta entrada con o sin guion (ej. 'V-32145380' o 'V32145380') y devuelve siempre sin guion ('V32145380').
    """
    cleaned = re.sub(r"[\s-]+", "", (value or "").strip().upper())
    if not CEDULA_PATTERN.match(cleaned):
        raise ValueError(
            "Formato de cédula inválido. Use V o E seguido de 6 a 9 dígitos sin ceros delante ni guion (ej. V32145380, E81234567)."
        )
    return cleaned


def normalize_owner_document(value: str | None) -> str:
    """Valida y normaliza documento de propietario sin guiones (V/E natural o J/G jurídico/gobierno)."""
    cleaned = (value or "").strip().upper()
    if not OWNER_DOCUMENT_PATTERN.match(cleaned):
        raise ValueError(
            "Formato de Cédula/RIF de propietario inválido. "
            "Usa prefijo en mayúscula sin guiones: V/E + 6 a 9 dígitos sin cero inicial "
            "(ej. V32145380, E81234567) o J/G + 9 a 10 dígitos (ej. J000123456, G2000123450)."
        )
    return cleaned


def normalize_email(value: str | None, *, required: bool = False) -> str:
    """Valida y normaliza correo electrónico en minúsculas."""
    cleaned = (value or "").strip().lower()
    if not cleaned:
        if required:
            raise ValueError("El correo electrónico es obligatorio.")
        return ""
    if len(cleaned) > 255 or not EMAIL_PATTERN.match(cleaned):
        raise ValueError("Formato de correo electrónico inválido (ej. nombre@dominio.com).")
    return cleaned


def normalize_phone(value: str | None, *, required: bool = False) -> str:
    """Valida y normaliza teléfono en formato venezolano (0412-1234567) o internacional (+584121234567)."""
    cleaned = re.sub(r"\s+", "", (value or "").strip())
    if not cleaned:
        if required:
            raise ValueError("El número de teléfono es obligatorio.")
        return ""
    if not PHONE_PATTERN.match(cleaned):
        raise ValueError(
            "Formato de teléfono inválido. Use formato venezolano (ej. 0412-1234567) o internacional (ej. +584121234567)."
        )
    return cleaned
