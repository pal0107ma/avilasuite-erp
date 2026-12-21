import Joi from "joi";
import {
  cedulaField,
  codeField,
  isoDateField,
  messagesEs,
  optionalCondoRifField,
  optionalEmailField,
  optionalPhoneField,
  optionalPositiveNumber,
  ownerDocumentField,
  periodKeyField,
  requiredNonNegativeNumber,
  requiredPositiveNumber
} from "./common";

// ---------------------------------------------------------------------------
// 1. Propietarios (OwnersPage)
// ---------------------------------------------------------------------------

export interface OwnerFormValues {
  full_name: string;
  cedula: string;
  email: string;
  phone: string;
  address: string;
  notes: string;
  status: "Activo" | "Inactivo";
}

export const ownerFormSchema = Joi.object<OwnerFormValues>({
  full_name: Joi.string().trim().min(2).max(140).required().messages(messagesEs),
  cedula: ownerDocumentField(),
  email: optionalEmailField(),
  phone: optionalPhoneField(),
  address: Joi.string().trim().max(300).allow("").optional().messages(messagesEs),
  notes: Joi.string().trim().max(500).allow("").optional().messages(messagesEs),
  status: Joi.string().valid("Activo", "Inactivo").default("Activo").messages(messagesEs)
});

// ---------------------------------------------------------------------------
// 2. Unidades y Vínculos N:M (UnitsPage)
// ---------------------------------------------------------------------------

export interface CreateUnitFormValues {
  unit_code: string;
  tower_block: string;
  floor: string;
  area_m2: number | string;
}

export const createUnitSchema = Joi.object<CreateUnitFormValues>({
  unit_code: codeField("A-01"),
  tower_block: Joi.string().trim().max(60).allow("").optional().messages(messagesEs),
  floor: Joi.string().trim().max(20).allow("").optional().messages(messagesEs),
  area_m2: requiredPositiveNumber()
});

export interface EditUnitFormValues {
  unit_code: string;
  tower_block: string;
  floor: string;
  area_m2: number | string;
  status: "Activa" | "Inactiva";
}

export const editUnitSchema = Joi.object<EditUnitFormValues>({
  unit_code: codeField("A-01"),
  tower_block: Joi.string().trim().max(60).allow("").optional().messages(messagesEs),
  floor: Joi.string().trim().max(20).allow("").optional().messages(messagesEs),
  area_m2: requiredPositiveNumber(),
  status: Joi.string().valid("Activa", "Inactiva").required().messages(messagesEs)
});

export interface AssignUnitOwnerFormValues {
  owner_id: string;
  ownership_percent: number | string;
  is_primary: boolean;
  start_date: string;
  notes: string;
}

export const createAssignUnitOwnerSchema = (maxPercent = 100) =>
  Joi.object<AssignUnitOwnerFormValues>({
    owner_id: Joi.string().trim().required().messages(messagesEs),
    ownership_percent: Joi.number()
      .empty("")
      .positive()
      .max(maxPercent)
      .required()
      .messages({
        ...messagesEs,
        "number.max": `No puede exceder el porcentaje disponible (${maxPercent.toFixed(2)}%).`
      }),
    is_primary: Joi.boolean().default(false),
    start_date: isoDateField(true),
    notes: Joi.string().trim().max(300).allow("").optional().messages(messagesEs)
  });

export interface TransferOwnershipFormValues {
  transfer_date: string;
  notes: string;
}

export const transferOwnershipSchema = Joi.object<TransferOwnershipFormValues>({
  transfer_date: isoDateField(true),
  notes: Joi.string().trim().max(500).allow("").optional().messages(messagesEs)
});

// ---------------------------------------------------------------------------
// 3. Gastos y Cierre Mensual (SettlementsPage)
// ---------------------------------------------------------------------------

export interface CreateExpenseFormValues {
  expense_date: string;
  expense_type: "Común" | "Exclusivo";
  target_unit: string;
  category: string;
  description: string;
  supplier_name: string;
  invoice_number: string;
  original_currency: "USD" | "VES";
  original_amount: number | string;
}

export const createExpenseSchema = Joi.object<CreateExpenseFormValues>({
  expense_date: isoDateField(true),
  expense_type: Joi.string().valid("Común", "Exclusivo").required().messages(messagesEs),
  target_unit: Joi.when("expense_type", {
    is: "Exclusivo",
    then: Joi.string().trim().required().messages({
      ...messagesEs,
      "string.empty": "Debe seleccionar la unidad para un gasto exclusivo.",
      "any.required": "Debe seleccionar la unidad para un gasto exclusivo."
    }),
    otherwise: Joi.string().trim().allow("").optional()
  }),
  category: Joi.string().trim().min(2).max(80).required().messages(messagesEs),
  description: Joi.string().trim().min(3).max(240).required().messages(messagesEs),
  supplier_name: Joi.string().trim().min(2).max(140).required().messages(messagesEs),
  invoice_number: Joi.string().trim().max(60).allow("").optional().messages(messagesEs),
  original_currency: Joi.string().valid("USD", "VES").required().messages(messagesEs),
  original_amount: requiredPositiveNumber()
});

export interface PayExpenseFormValues {
  treasury_account: string;
  reference_number: string;
}

export const payExpenseSchema = Joi.object<PayExpenseFormValues>({
  treasury_account: Joi.string().trim().required().messages(messagesEs),
  reference_number: Joi.string().trim().max(80).allow("").optional().messages(messagesEs)
});

// ---------------------------------------------------------------------------
// 4. Cobranza (CollectionsPage)
// ---------------------------------------------------------------------------

export interface RegisterPaymentFormValues {
  unit_code: string;
  payment_date: string;
  payment_method: "Zelle" | "Transferencia" | "Pago Móvil" | "Efectivo USD" | "Efectivo VES";
  currency: "USD" | "VES";
  treasury_account: string;
  amount_original: number | string;
  reference_number: string;
  notes: string;
}

export const registerPaymentSchema = Joi.object<RegisterPaymentFormValues>({
  unit_code: Joi.string().trim().required().messages(messagesEs),
  payment_date: isoDateField(true),
  payment_method: Joi.string()
    .valid("Zelle", "Transferencia", "Pago Móvil", "Efectivo USD", "Efectivo VES")
    .required()
    .messages(messagesEs),
  currency: Joi.string().valid("USD", "VES").required().messages(messagesEs),
  treasury_account: Joi.string().trim().required().messages(messagesEs),
  amount_original: requiredPositiveNumber(),
  reference_number: Joi.string().trim().max(80).allow("").optional().messages(messagesEs),
  notes: Joi.string().trim().max(300).allow("").optional().messages(messagesEs)
});

// ---------------------------------------------------------------------------
// 5. Tesorería (TreasuryPage)
// ---------------------------------------------------------------------------

export interface CreateTreasuryAccountFormValues {
  account_name: string;
  account_type: "Banco" | "Caja" | "Billetera Digital" | "Custodia Terceros";
  currency: "USD" | "VES";
  bank_name: string;
  account_number: string;
  fund: string;
}

export const createTreasuryAccountSchema = Joi.object<CreateTreasuryAccountFormValues>({
  account_name: Joi.string().trim().min(2).max(120).required().messages(messagesEs),
  account_type: Joi.string()
    .valid("Banco", "Caja", "Billetera Digital", "Custodia Terceros")
    .required()
    .messages(messagesEs),
  currency: Joi.string().valid("USD", "VES").required().messages(messagesEs),
  bank_name: Joi.string().trim().max(100).allow("").optional().messages(messagesEs),
  account_number: Joi.string().trim().max(60).allow("").optional().messages(messagesEs),
  fund: Joi.string().trim().allow("").optional().messages(messagesEs)
});

export interface CreateTreasuryMovementFormValues {
  movement_type: "Ingreso" | "Egreso" | "Transferencia" | "Conversión" | "Saldo Inicial";
  movement_date: string;
  source_account: string;
  source_amount: number | string;
  destination_account: string;
  destination_amount: number | string;
  exchange_rate: number | string;
  reference_number: string;
  notes: string;
}

export const createTreasuryMovementSchema = Joi.object<CreateTreasuryMovementFormValues>({
  movement_type: Joi.string()
    .valid("Ingreso", "Egreso", "Transferencia", "Conversión", "Saldo Inicial")
    .required()
    .messages(messagesEs),
  movement_date: isoDateField(true),
  source_account: Joi.when("movement_type", {
    is: Joi.valid("Egreso", "Transferencia", "Conversión"),
    then: Joi.string().trim().required().messages(messagesEs),
    otherwise: Joi.string().trim().allow("").optional()
  }),
  source_amount: Joi.when("movement_type", {
    is: Joi.valid("Egreso", "Transferencia", "Conversión"),
    then: requiredPositiveNumber(),
    otherwise: Joi.any().optional()
  }),
  destination_account: Joi.when("movement_type", {
    is: Joi.valid("Ingreso", "Saldo Inicial"),
    then: Joi.string().trim().required().messages(messagesEs),
    otherwise: Joi.when("movement_type", {
      is: Joi.valid("Transferencia", "Conversión"),
      then: Joi.string()
        .trim()
        .required()
        .disallow(Joi.ref("source_account"))
        .messages({
          ...messagesEs,
          "any.invalid": "La cuenta destino debe ser distinta a la cuenta origen."
        }),
      otherwise: Joi.string().trim().allow("").optional()
    })
  }),
  destination_amount: Joi.when("movement_type", {
    is: Joi.valid("Ingreso", "Saldo Inicial"),
    then: requiredPositiveNumber(),
    otherwise: Joi.any().optional()
  }),
  exchange_rate: Joi.when("movement_type", {
    is: "Conversión",
    then: optionalPositiveNumber(),
    otherwise: Joi.any().optional()
  }),
  reference_number: Joi.string().trim().max(80).allow("").optional().messages(messagesEs),
  notes: Joi.string().trim().max(300).allow("").optional().messages(messagesEs)
});

// ---------------------------------------------------------------------------
// 6. Nómina y Pasivo Laboral LOTTT (PayrollPage)
// ---------------------------------------------------------------------------

export interface CreateWorkerFormValues {
  worker_code: string;
  full_name: string;
  cedula: string;
  position: string;
  hire_date: string;
  salary_currency: "USD" | "VES";
  base_salary_monthly: number | string;
  cestaticket_monthly_usd: number | string;
  pay_frequency: "Quincenal" | "Mensual";
}

export const createWorkerSchema = Joi.object<CreateWorkerFormValues>({
  worker_code: codeField("TRAB-001"),
  full_name: Joi.string().trim().min(2).max(140).required().messages(messagesEs),
  cedula: cedulaField(),
  position: Joi.string().trim().min(2).max(100).required().messages(messagesEs),
  hire_date: isoDateField(true),
  salary_currency: Joi.string().valid("USD", "VES").required().messages(messagesEs),
  base_salary_monthly: requiredPositiveNumber(),
  cestaticket_monthly_usd: requiredNonNegativeNumber(),
  pay_frequency: Joi.string().valid("Quincenal", "Mensual").required().messages(messagesEs)
});

export interface CreatePayrollRunFormValues {
  period_key: string;
  pay_frequency: "Quincenal" | "Mensual";
  period_sequence: "1ra Quincena" | "2da Quincena" | "Mensual";
  start_date: string;
  end_date: string;
  payment_date: string;
}

export const createPayrollRunSchema = Joi.object<CreatePayrollRunFormValues>({
  period_key: periodKeyField(),
  pay_frequency: Joi.string().valid("Quincenal", "Mensual").required().messages(messagesEs),
  period_sequence: Joi.string()
    .valid("1ra Quincena", "2da Quincena", "Mensual")
    .required()
    .messages(messagesEs),
  start_date: isoDateField(true),
  end_date: isoDateField(true).custom((value: string, helpers) => {
    const startDate = helpers.state.ancestors[0]?.start_date as string | undefined;
    if (startDate && value < startDate) {
      return helpers.error("date.min");
    }
    return value;
  }).messages({
    ...messagesEs,
    "date.min": "La fecha fin no puede ser anterior a la fecha inicio."
  }),
  payment_date: isoDateField(true)
});

export interface PayPayrollRunFormValues {
  treasury_account: string;
}

export const payPayrollRunSchema = Joi.object<PayPayrollRunFormValues>({
  treasury_account: Joi.string().trim().required().messages(messagesEs)
});

export interface CreateLaborLiabilityFormValues {
  worker_code: string;
  movement_type:
    | "Provisión Trimestral"
    | "Días Adicionales"
    | "Intereses Prestaciones"
    | "Anticipo"
    | "Liquidación Final";
  movement_date: string;
  amount_usd: number | string;
  treasury_account: string;
}

export const createLaborLiabilitySchema = Joi.object<CreateLaborLiabilityFormValues>({
  worker_code: Joi.string().trim().required().messages(messagesEs),
  movement_type: Joi.string()
    .valid(
      "Provisión Trimestral",
      "Días Adicionales",
      "Intereses Prestaciones",
      "Anticipo",
      "Liquidación Final"
    )
    .required()
    .messages(messagesEs),
  movement_date: isoDateField(true),
  amount_usd: optionalPositiveNumber(),
  treasury_account: Joi.string().trim().allow("").optional()
});

// ---------------------------------------------------------------------------
// 7. Configuración y Tasas de Cambio (SettingsPage)
// ---------------------------------------------------------------------------

export interface UpdateSettingsFormValues {
  condominium_name: string;
  rif: string;
  email_sender: string;
  reserve_fund_percent: number | string;
  cutoff_day: number | string;
  due_days: number | string;
  lottt_profit_sharing_days: number | string;
  lottt_annual_interest_rate: number | string;
  auto_sync_bcv_rate: boolean;
  bcv_rate_api_url: string;
}

export const updateSettingsSchema = Joi.object<UpdateSettingsFormValues>({
  condominium_name: Joi.string().trim().min(2).max(160).required().messages(messagesEs),
  rif: optionalCondoRifField(),
  email_sender: optionalEmailField(),
  reserve_fund_percent: Joi.number().empty("").min(0).max(100).required().messages(messagesEs),
  cutoff_day: Joi.number().empty("").integer().min(1).max(28).required().messages(messagesEs),
  due_days: Joi.number().empty("").integer().min(0).max(90).required().messages(messagesEs),
  lottt_profit_sharing_days: Joi.number()
    .empty("")
    .integer()
    .min(15)
    .max(120)
    .required()
    .messages(messagesEs),
  lottt_annual_interest_rate: Joi.number().empty("").min(0).max(100).required().messages(messagesEs),
  auto_sync_bcv_rate: Joi.boolean().required().messages(messagesEs),
  bcv_rate_api_url: Joi.string()
    .trim()
    .uri({ scheme: ["http", "https"] })
    .max(300)
    .allow("")
    .optional()
    .messages({
      ...messagesEs,
      "string.uri": "Ingresa una URL válida que comience por http:// o https://.",
      "string.uriCustomScheme": "Ingresa una URL válida que comience por http:// o https://."
    })
});

export interface CreateExchangeRateFormValues {
  rate_date: string;
  rate: number | string;
  source: "BCV" | "Manual";
  notes: string;
}

export const createExchangeRateSchema = Joi.object<CreateExchangeRateFormValues>({
  rate_date: isoDateField(true),
  rate: requiredPositiveNumber(),
  source: Joi.string().valid("BCV", "Manual").required().messages(messagesEs),
  notes: Joi.string().trim().max(300).allow("").optional().messages(messagesEs)
});
