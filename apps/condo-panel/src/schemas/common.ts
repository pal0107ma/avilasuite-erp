import Joi from "joi";

// Cédula venezolana natural sin guion: V o E + 6 a 9 dígitos sin cero delante (ej. V32145380, E81234567)
export const CEDULA_REGEX = /^[VE][1-9][0-9]{5,8}$/;

// RIF jurídico venezolano: J o G + guion + 8 a 9 dígitos sin cero delante + dígito verificador (ej. J-12345678-9)
export const JURIDICAL_RIF_REGEX = /^[JjGg]-[1-9][0-9]{7,8}-[0-9]$/;

// Propietario (sin guiones, MAYÚSCULAS): natural (V/E + 6-9 dígitos sin cero inicial) o jurídico/gobierno (J/G + 9-10 dígitos, admite ceros delante)
export const OWNER_DOCUMENT_REGEX = /^(?:[VE][1-9][0-9]{5,8}|[JG][0-9]{9,10})$/;

// RIF de condominio (J/G/V/E con dígito verificador opcional, admite ceros iniciales como J-00345678-8)
export const CONDO_RIF_REGEX = /^[JGVEjgve]-[0-9]{7,9}(-[0-9])?$/;

// Teléfono venezolano local (0412-1234567, 0212-5551234) o internacional E.164 (+584121234567)
export const PHONE_REGEX = /^(?:\+[1-9][0-9]{7,14}|0[1-9][0-9]{2}-?[0-9]{7})$/;

// Período contable YYYY-MM
export const PERIOD_KEY_REGEX = /^\d{4}-(0[1-9]|1[0-2])$/;

// Fecha ISO YYYY-MM-DD
export const ISO_DATE_REGEX = /^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/;

// Código identificador (unidades, trabajadores): alfanumérico, guiones o guiones bajos, sin espacios
export const CODE_REGEX = /^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$/;

export const messagesEs: Record<string, string> = {
  "string.empty": "Este campo es obligatorio.",
  "any.required": "Este campo es obligatorio.",
  "any.only": "Valor no permitido.",
  "string.email": "Debe ser un correo electrónico válido (ej. nombre@dominio.com).",
  "string.min": "Debe tener al menos {#limit} caracteres.",
  "string.max": "No puede superar los {#limit} caracteres.",
  "number.base": "Debe ingresar un número válido.",
  "number.positive": "Debe ser mayor a cero.",
  "number.min": "Debe ser mayor o igual a {#limit}.",
  "number.max": "No puede ser mayor a {#limit}.",
  "number.integer": "Debe ser un número entero."
};

export const cedulaField = () =>
  Joi.string()
    .trim()
    .uppercase()
    .required()
    .custom((value: string, helpers) => {
      const cleaned = value.replace(/[\s-]+/g, "");
      if (!CEDULA_REGEX.test(cleaned)) {
        return helpers.error("string.pattern.base");
      }
      return cleaned;
    })
    .messages({
      ...messagesEs,
      "string.pattern.base":
        "Formato inválido. Use V o E seguido de 6 a 9 dígitos sin ceros delante ni guion (ej. V32145380, E81234567)."
    });

export const ownerDocumentField = () =>
  Joi.string()
    .trim()
    .uppercase()
    .pattern(OWNER_DOCUMENT_REGEX)
    .required()
    .messages({
      ...messagesEs,
      "string.pattern.base":
        "Sin guiones: V/E + 6 a 9 dígitos sin cero inicial (ej. V32145380) o J/G + 9 a 10 dígitos (ej. J000123456, G2000123450)."
    });

export const optionalCondoRifField = () =>
  Joi.string()
    .trim()
    .uppercase()
    .allow("")
    .optional()
    .pattern(CONDO_RIF_REGEX)
    .messages({
      ...messagesEs,
      "string.pattern.base": "Formato de RIF inválido (ej. J-12345678-9)."
    });

export const optionalEmailField = () =>
  Joi.string()
    .trim()
    .lowercase()
    .allow("")
    .optional()
    .email({ tlds: false })
    .max(255)
    .messages(messagesEs);

export const optionalPhoneField = () =>
  Joi.string()
    .trim()
    .allow("")
    .optional()
    .custom((value: string, helpers) => {
      if (!value) return "";
      const cleaned = value.replace(/\s+/g, "");
      if (!PHONE_REGEX.test(cleaned)) {
        return helpers.error("string.pattern.base");
      }
      return cleaned;
    })
    .messages({
      ...messagesEs,
      "string.pattern.base":
        "Formato inválido. Use formato venezolano (ej. 0412-1234567) o internacional (ej. +584121234567)."
    });

export const isoDateField = (required = true) => {
  const base = Joi.string()
    .trim()
    .pattern(ISO_DATE_REGEX)
    .messages({
      ...messagesEs,
      "string.pattern.base": "Debe ser una fecha válida (YYYY-MM-DD)."
    });
  return required ? base.required() : base.allow("").optional();
};

export const periodKeyField = () =>
  Joi.string()
    .trim()
    .pattern(PERIOD_KEY_REGEX)
    .required()
    .messages({
      ...messagesEs,
      "string.pattern.base": "El período debe tener formato YYYY-MM (ej. 2026-12)."
    });

export const codeField = (example: string) =>
  Joi.string()
    .trim()
    .uppercase()
    .pattern(CODE_REGEX)
    .required()
    .messages({
      ...messagesEs,
      "string.pattern.base": `Solo letras, números, guiones o guion bajo, sin espacios (ej. ${example}).`
    });

export const requiredPositiveNumber = () =>
  Joi.number().empty("").positive().required().messages(messagesEs);

export const optionalPositiveNumber = () =>
  Joi.number().empty("").positive().optional().messages(messagesEs);

export const requiredNonNegativeNumber = () =>
  Joi.number().empty("").min(0).required().messages(messagesEs);
