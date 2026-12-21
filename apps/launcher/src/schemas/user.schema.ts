import Joi from "joi";

const messagesEs = {
  "string.empty": "Este campo es obligatorio.",
  "any.required": "Este campo es obligatorio.",
  "string.email": "Debe ser un correo electrónico válido.",
  "string.min": "Debe tener al menos {#limit} caracteres.",
  "string.max": "No puede superar los {#limit} caracteres."
};

export const createKeycloakUserSchema = Joi.object({
  email: Joi.string().trim().email({ tlds: false }).max(255).required().messages(messagesEs),
  firstName: Joi.string().trim().min(1).max(100).required().messages(messagesEs),
  lastName: Joi.string().trim().min(1).max(100).required().messages(messagesEs),
  temporaryPassword: Joi.string()
    .allow("")
    .optional()
    .custom((value: string, helpers) => {
      if (!value) return value;
      if (value.length < 8) {
        return helpers.message({ custom: "La contraseña debe tener al menos 8 caracteres." });
      }
      if (!/[A-Z]/.test(value) || !/[a-z]/.test(value) || !/[0-9]/.test(value)) {
        return helpers.message({
          custom: "Debe incluir al menos 1 mayúscula, 1 minúscula y 1 número."
        });
      }
      return value;
    }),
  assignUserManagerRole: Joi.boolean().default(false),
  sendUpdatePasswordEmail: Joi.boolean().default(true)
});
