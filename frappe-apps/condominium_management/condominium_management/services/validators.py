"""Validadores y normalizadores estrictos compartidos entre DocTypes (espejo de Joi frontend)."""

from __future__ import annotations

import re

# Cédula natural venezolana: V o E + guion + 6 a 9 dígitos sin cero delante
CEDULA_PATTERN = re.compile(r"^[VvEe]-[1-9][0-9]{5,8}$")

# RIF jurídico venezolano: J o G + guion + 8 a 9 dígitos sin cero delante + dígito verificador
JURIDICAL_RIF_PATTERN = re.compile(r"^[JjGg]-[1-9][0-9]{7,8}-[0-9]$")

# Propietario: persona natural (cédula V/E) o persona jurídica (RIF J/G)
OWNER_DOCUMENT_PATTERN = re.compile(
    r"^(?:[VvEe]-[1-9][0-9]{5,8}|[JjGg]-[1-9][0-9]{7,8}-[0-9])$"
)

# Correo electrónico estándar (compatible con dominios modernos y .local en pruebas)
EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$")

# Teléfono venezolano local (0412-1234567, 02121234567) o internacional E.164 (+584121234567)
PHONE_PATTERN = re.compile(r"^(?:\+[1-9][0-9]{7,14}|0[1-9][0-9]{2}-?[0-9]{7})$")


def normalize_cedula(value: str | None) -> str:
    """Valida y normaliza una cédula venezolana natural (V/E, 6-9 dígitos sin cero inicial)."""
    cleaned = (value or "").strip().upper()
    if not CEDULA_PATTERN.match(cleaned):
        raise ValueError(
            "Formato de cédula inválido. Use V o E seguido de 6 a 9 dígitos sin ceros delante (ej. V-32145380, E-81234567)."
        )
    return cleaned


def normalize_owner_document(value: str | None) -> str:
    """Valida y normaliza cédula natural (V/E sin ceros delante) o RIF jurídico (J/G-XXXXXXXX-X)."""
    cleaned = (value or "").strip().upper()
    if not OWNER_DOCUMENT_PATTERN.match(cleaned):
        raise ValueError(
            "Formato de Cédula/RIF inválido. Use cédula sin ceros delante (ej. V-32145380, E-81234567) o RIF jurídico (ej. J-12345678-9)."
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
