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
  expense_type: "Común" | "Exclusivo" | "Extraordinario";
  allocation_basis: "Alícuota" | "Partes Iguales" | "Por Torre (Alícuota)" | "Por Torre (Partes Iguales)";
  target_tower: string;
  target_unit: string;
  apply_reserve_fund: boolean;
  category: string;
  description: string;
  supplier_name: string;
  invoice_number: string;
  original_currency: "USD" | "VES";
  original_amount: number | string;
  // Pago al contado o con inicial en 1 paso
  initial_payment_mode: "Por Pagar" | "Pagado" | "Parcial";
  initial_payment_account: string;
  initial_payment_amount: number | string;
  initial_payment_date: string;
  initial_payment_exchange_rate: number | string;
  initial_payment_reference: string;
  // Cargo a Fondo
  charge_to_fund: boolean;
  fund: string;
  exclude_from_settlement: boolean;
  // Diferimiento en cuotas
  is_deferred: boolean;
  installment_count: number | string;
  // Reembolso a propietario / Junta
  is_reimbursement: boolean;
  reimbursement_unit: string;
  reimbursement_person_name: string;
  reimbursement_mode: "" | "Tesorería" | "Saldo a Favor";
}

export const createExpenseSchema = Joi.object<CreateExpenseFormValues>({
  expense_date: isoDateField(true),
  expense_type: Joi.string().valid("Común", "Exclusivo", "Extraordinario").required().messages(messagesEs),
  allocation_basis: Joi.string()
    .valid("Alícuota", "Partes Iguales", "Por Torre (Alícuota)", "Por Torre (Partes Iguales)")
    .default("Alícuota")
    .messages(messagesEs),
  target_tower: Joi.when("expense_type", {
    is: Joi.valid("Común", "Extraordinario"),
    then: Joi.when("allocation_basis", {
      is: Joi.valid("Por Torre (Alícuota)", "Por Torre (Partes Iguales)"),
      then: Joi.string().trim().required().messages({
        ...messagesEs,
        "string.empty": "Selecciona la torre objetivo para prorrateo Por Torre.",
        "any.required": "Selecciona la torre objetivo para prorrateo Por Torre."
      }),
      otherwise: Joi.string().trim().allow("").optional()
    }),
    otherwise: Joi.string().trim().allow("").optional()
  }),
  target_unit: Joi.when("expense_type", {
    is: "Exclusivo",
    then: Joi.string().trim().required().messages({
      ...messagesEs,
      "string.empty": "Debe seleccionar la unidad para un gasto exclusivo.",
      "any.required": "Debe seleccionar la unidad para un gasto exclusivo."
    }),
    otherwise: Joi.string().trim().allow("").optional()
  }),
  apply_reserve_fund: Joi.boolean().default(true),
  category: Joi.string().trim().min(2).max(80).required().messages(messagesEs),
  description: Joi.string().trim().min(3).max(240).required().messages(messagesEs),
  supplier_name: Joi.string().trim().min(2).max(140).required().messages(messagesEs),
  invoice_number: Joi.string().trim().max(60).allow("").optional().messages(messagesEs),
  original_currency: Joi.string().valid("USD", "VES").required().messages(messagesEs),
  original_amount: requiredPositiveNumber(),
  initial_payment_mode: Joi.string().valid("Por Pagar", "Pagado", "Parcial").default("Por Pagar").messages(messagesEs),
  initial_payment_account: Joi.when("initial_payment_mode", {
    is: Joi.valid("Pagado", "Parcial"),
    then: Joi.string().trim().required().messages({
      ...messagesEs,
      "string.empty": "Selecciona la cuenta de tesorería para el pago.",
      "any.required": "Selecciona la cuenta de tesorería para el pago."
    }),
    otherwise: Joi.string().trim().allow("").optional()
  }),
  initial_payment_amount: Joi.when("initial_payment_mode", {
    is: "Parcial",
    then: requiredPositiveNumber(),
    otherwise: Joi.any().optional()
  }),
  initial_payment_date: isoDateField(false),
  initial_payment_exchange_rate: optionalPositiveNumber(),
  initial_payment_reference: Joi.string().trim().max(80).allow("").optional().messages(messagesEs),
  charge_to_fund: Joi.boolean().default(false),
  fund: Joi.when("charge_to_fund", {
    is: true,
    then: Joi.string().trim().required().messages({
      ...messagesEs,
      "string.empty": "Selecciona el fondo que financiará este gasto.",
      "any.required": "Selecciona el fondo que financiará este gasto."
    }),
    otherwise: Joi.string().trim().allow("").optional()
  }),
  exclude_from_settlement: Joi.boolean().default(false),
  is_deferred: Joi.boolean().default(false),
  installment_count: Joi.when("is_deferred", {
    is: true,
    then: Joi.number().empty("").integer().min(2).max(36).required().messages({
      ...messagesEs,
      "number.min": "Debe diferir en al menos 2 cuotas.",
      "number.max": "El máximo permitido es 36 cuotas."
    }),
    otherwise: Joi.any().optional()
  }),
  is_reimbursement: Joi.boolean().default(false),
  reimbursement_unit: Joi.when("is_reimbursement", {
    is: true,
    then: Joi.string().trim().required().messages({
      ...messagesEs,
      "string.empty": "Selecciona la unidad del propietario a reembolsar.",
      "any.required": "Selecciona la unidad del propietario a reembolsar."
    }),
    otherwise: Joi.string().trim().allow("").optional()
  }),
  reimbursement_person_name: Joi.string().trim().max(140).allow("").optional().messages(messagesEs),
  reimbursement_mode: Joi.when("is_reimbursement", {
    is: true,
    then: Joi.string().valid("Tesorería", "Saldo a Favor").required().messages(messagesEs),
    otherwise: Joi.string().allow("").optional()
  })
});

export interface RecurringTemplateFormValues {
  template_name: string;
  status: "Activo" | "Inactivo";
  expense_type: "Común" | "Exclusivo" | "Extraordinario";
  allocation_basis: "Alícuota" | "Partes Iguales" | "Por Torre (Alícuota)" | "Por Torre (Partes Iguales)";
  target_tower: string;
  target_unit: string;
  apply_reserve_fund: boolean;
  category: string;
  supplier_name: string;
  description: string;
  original_currency: "USD" | "VES";
  default_amount: number | string;
  is_variable_amount: boolean;
  default_day_of_month: number | string;
  fund: string;
  charge_to_fund: boolean;
  exclude_from_settlement: boolean;
  default_payment_mode: "Por Pagar" | "Pagado";
  default_treasury_account: string;
}

export const recurringTemplateSchema = Joi.object<RecurringTemplateFormValues>({
  template_name: Joi.string().trim().min(2).max(120).required().messages(messagesEs),
  status: Joi.string().valid("Activo", "Inactivo").default("Activo").messages(messagesEs),
  expense_type: Joi.string().valid("Común", "Exclusivo", "Extraordinario").required().messages(messagesEs),
  allocation_basis: Joi.string()
    .valid("Alícuota", "Partes Iguales", "Por Torre (Alícuota)", "Por Torre (Partes Iguales)")
    .default("Alícuota")
    .messages(messagesEs),
  target_tower: Joi.when("expense_type", {
    is: Joi.valid("Común", "Extraordinario"),
    then: Joi.when("allocation_basis", {
      is: Joi.valid("Por Torre (Alícuota)", "Por Torre (Partes Iguales)"),
      then: Joi.string().trim().required().messages(messagesEs),
      otherwise: Joi.string().trim().allow("").optional()
    }),
    otherwise: Joi.string().trim().allow("").optional()
  }),
  target_unit: Joi.when("expense_type", {
    is: "Exclusivo",
    then: Joi.string().trim().required().messages(messagesEs),
    otherwise: Joi.string().trim().allow("").optional()
  }),
  apply_reserve_fund: Joi.boolean().default(true),
  category: Joi.string().trim().min(2).max(80).required().messages(messagesEs),
  supplier_name: Joi.string().trim().min(2).max(140).required().messages(messagesEs),
  description: Joi.string().trim().min(3).max(240).required().messages(messagesEs),
  original_currency: Joi.string().valid("USD", "VES").required().messages(messagesEs),
  default_amount: requiredPositiveNumber(),
  is_variable_amount: Joi.boolean().default(false),
  default_day_of_month: Joi.number().empty("").integer().min(1).max(28).default(1).messages(messagesEs),
  charge_to_fund: Joi.boolean().default(false),
  fund: Joi.when("charge_to_fund", {
    is: true,
    then: Joi.string().trim().required().messages(messagesEs),
    otherwise: Joi.string().trim().allow("").optional()
  }),
  exclude_from_settlement: Joi.boolean().default(false),
  default_payment_mode: Joi.string().valid("Por Pagar", "Pagado").default("Por Pagar").messages(messagesEs),
  default_treasury_account: Joi.when("default_payment_mode", {
    is: "Pagado",
    then: Joi.string().trim().required().messages({
      ...messagesEs,
      "string.empty": "Selecciona la cuenta de tesorería sugerida.",
      "any.required": "Selecciona la cuenta de tesorería sugerida."
    }),
    otherwise: Joi.string().trim().allow("").optional()
  })
});

export interface PayExpenseFormValues {
  treasury_account: string;
  amount: number | string;
  movement_date: string;
  exchange_rate: number | string;
  reference_number: string;
  notes: string;
}

export const payExpenseSchema = Joi.object<PayExpenseFormValues>({
  treasury_account: Joi.string().trim().required().messages(messagesEs),
  amount: requiredPositiveNumber(),
  movement_date: isoDateField(true),
  exchange_rate: optionalPositiveNumber(),
  reference_number: Joi.string().trim().max(80).allow("").optional().messages(messagesEs),
  notes: Joi.string().trim().max(300).allow("").optional().messages(messagesEs)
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

export interface FundFormValues {
  fund_name: string;
  fund_type: "Reserva" | "Prestaciones" | "Especial";
  is_default_reserve: boolean;
  status: "Activo" | "Inactivo";
  accounting_balance_usd: number | string;
  description: string;
}

export const fundFormSchema = Joi.object<FundFormValues>({
  fund_name: Joi.string().trim().min(2).max(120).required().messages(messagesEs),
  fund_type: Joi.string().valid("Reserva", "Prestaciones", "Especial").required().messages(messagesEs),
  is_default_reserve: Joi.boolean().required().messages(messagesEs),
  status: Joi.string().valid("Activo", "Inactivo").required().messages(messagesEs),
  accounting_balance_usd: Joi.number().empty("").min(0).default(0).messages(messagesEs),
  description: Joi.string().trim().max(300).allow("").optional().messages(messagesEs)
});

export interface CreateTreasuryAccountFormValues {
  account_name: string;
  account_type: "Banco" | "Caja" | "Billetera Digital" | "Custodia Terceros";
  custodian_owner: string;
  currency: "USD" | "VES";
  status: "Activa" | "Inactiva";
  bank_name: string;
  bank_code: string;
  account_number: string;
  holder_name: string;
  holder_document: string;
  pago_movil_phone: string;
  payment_instructions: string;
  accepts_owner_payments: boolean;
  fund: string;
  opening_balance: number | string;
  opening_date: string;
  opening_exchange_rate: number | string;
  opening_reference: string;
}

export const createTreasuryAccountSchema = Joi.object<CreateTreasuryAccountFormValues>({
  account_name: Joi.string().trim().min(2).max(120).required().messages(messagesEs),
  account_type: Joi.string()
    .valid("Banco", "Caja", "Billetera Digital", "Custodia Terceros")
    .required()
    .messages(messagesEs),
  custodian_owner: Joi.when("account_type", {
    is: Joi.valid("Custodia Terceros", "Caja"),
    then: Joi.string().trim().allow("").optional().messages(messagesEs),
    otherwise: Joi.string().trim().valid("").optional().messages({
      ...messagesEs,
      "any.only": "Solo las cuentas tipo Caja o Custodia Terceros pueden asignarse a un propietario."
    })
  }),
  currency: Joi.string().valid("USD", "VES").required().messages(messagesEs),
  status: Joi.string().valid("Activa", "Inactiva").default("Activa").messages(messagesEs),
  bank_name: Joi.string().trim().max(100).allow("").optional().messages(messagesEs),
  bank_code: Joi.string()
    .trim()
    .pattern(/^[0-9]{4}$/)
    .allow("")
    .optional()
    .messages({
      ...messagesEs,
      "string.pattern.base": "El código de banco debe tener 4 dígitos (ej. 0134)."
    }),
  account_number: Joi.string().trim().max(120).allow("").optional().messages(messagesEs),
  holder_name: Joi.string().trim().max(140).allow("").optional().messages(messagesEs),
  holder_document: Joi.string().trim().max(32).allow("").optional().messages(messagesEs),
  pago_movil_phone: Joi.string().trim().max(32).allow("").optional().messages(messagesEs),
  payment_instructions: Joi.string().trim().max(400).allow("").optional().messages(messagesEs),
  accepts_owner_payments: Joi.boolean().default(true).messages(messagesEs),
  fund: Joi.string().trim().allow("").optional().messages(messagesEs),
  opening_balance: Joi.number().empty("").min(0).optional().messages(messagesEs),
  opening_date: isoDateField(false),
  opening_exchange_rate: optionalPositiveNumber(),
  opening_reference: Joi.string().trim().max(80).allow("").optional().messages(messagesEs)
});

export interface CustodyOperationFormValues {
  operation_mode: "assign" | "return" | "direct_income";
  custody_account: string;
  counterparty_account: string;
  movement_date: string;
  amount: number | string;
  exchange_rate: number | string;
  reference_number: string;
  notes: string;
}

export const custodyOperationSchema = Joi.object<CustodyOperationFormValues>({
  operation_mode: Joi.string().valid("assign", "return", "direct_income").required().messages(messagesEs),
  custody_account: Joi.string().trim().required().messages({
    ...messagesEs,
    "string.empty": "Selecciona la cuenta en custodia del propietario.",
    "any.required": "Selecciona la cuenta en custodia del propietario."
  }),
  counterparty_account: Joi.when("operation_mode", {
    is: Joi.valid("assign", "return"),
    then: Joi.string()
      .trim()
      .required()
      .disallow(Joi.ref("custody_account"))
      .messages({
        ...messagesEs,
        "string.empty": "Selecciona la cuenta bancaria o caja del condominio.",
        "any.required": "Selecciona la cuenta bancaria o caja del condominio.",
        "any.invalid": "La cuenta del condominio debe ser distinta a la cuenta en custodia."
      }),
    otherwise: Joi.string().trim().allow("").optional()
  }),
  movement_date: isoDateField(true),
  amount: requiredPositiveNumber(),
  exchange_rate: optionalPositiveNumber(),
  reference_number: Joi.string().trim().max(80).allow("").optional().messages(messagesEs),
  notes: Joi.string().trim().max(300).allow("").optional().messages(messagesEs)
});

export interface CustodyHandoverFormValues {
  new_custodian_owner: string;
  new_account_name: string;
  handover_date: string;
  reference_number: string;
  notes: string;
}

export const custodyHandoverSchema = Joi.object<CustodyHandoverFormValues>({
  new_custodian_owner: Joi.string().trim().required().messages({
    ...messagesEs,
    "string.empty": "Selecciona el nuevo propietario custodio.",
    "any.required": "Selecciona el nuevo propietario custodio."
  }),
  new_account_name: Joi.string().trim().max(120).allow("").optional().messages(messagesEs),
  handover_date: isoDateField(true),
  reference_number: Joi.string().trim().max(80).allow("").optional().messages(messagesEs),
  notes: Joi.string().trim().max(300).allow("").optional().messages(messagesEs)
});

export interface CreateTreasuryMovementFormValues {
  movement_type: "Ingreso" | "Egreso" | "Transferencia" | "Conversión" | "Saldo Inicial";
  movement_date: string;
  movement_category: string;
  fund: string;
  source_account: string;
  source_amount: number | string;
  bank_fee_amount: number | string;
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
  movement_category: Joi.string().trim().max(80).allow("").optional().messages(messagesEs),
  fund: Joi.string().trim().allow("").optional().messages(messagesEs),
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
  bank_fee_amount: Joi.when("movement_type", {
    is: Joi.valid("Transferencia", "Conversión"),
    then: Joi.number().empty("").min(0).optional().messages(messagesEs),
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
    otherwise: Joi.when("movement_type", {
      is: "Conversión",
      then: optionalPositiveNumber(),
      otherwise: Joi.any().optional()
    })
  }),
  exchange_rate: optionalPositiveNumber(),
  reference_number: Joi.string().trim().max(80).allow("").optional().messages(messagesEs),
  notes: Joi.string().trim().max(300).allow("").optional().messages(messagesEs)
});

export interface ReconcileAccountFormValues {
  statement_date: string;
  actual_balance: number | string;
  adjustment_category: string;
  exchange_rate: number | string;
  reference_number: string;
  notes: string;
}

export const reconcileAccountSchema = Joi.object<ReconcileAccountFormValues>({
  statement_date: isoDateField(true),
  actual_balance: requiredNonNegativeNumber(),
  adjustment_category: Joi.string().trim().max(80).allow("").optional().messages(messagesEs),
  exchange_rate: optionalPositiveNumber(),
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
  amount_original: number | string;
  movement_date: string;
  exchange_rate: number | string;
  reference_number: string;
}

export const payPayrollRunSchema = Joi.object<PayPayrollRunFormValues>({
  treasury_account: Joi.string().trim().required().messages(messagesEs),
  amount_original: optionalPositiveNumber(),
  movement_date: isoDateField(true),
  exchange_rate: optionalPositiveNumber(),
  reference_number: Joi.string().trim().max(80).allow("").optional().messages(messagesEs)
});

export interface CreateLaborLiabilityFormValues {
  worker_code: string;
  movement_type:
    | "Provisión Trimestral"
    | "Días Adicionales"
    | "Intereses Prestaciones"
    | "Anticipo"
    | "Pago Intereses"
    | "Pago Vacaciones"
    | "Pago Utilidades"
    | "Liquidación Final"
    | "Ajuste Saldo Inicial";
  movement_date: string;
  reference_period: string;
  termination_reason: "Renuncia" | "Despido Justificado" | "Despido Injustificado";
  amount_usd: number | string;
  treasury_account: string;
  reference_number: string;
  guarantee_delta_usd: number | string;
  interest_delta_usd: number | string;
  advances_delta_usd: number | string;
  vacation_delta_usd: number | string;
  profit_sharing_delta_usd: number | string;
  notes: string;
}

export const createLaborLiabilitySchema = Joi.object<CreateLaborLiabilityFormValues>({
  worker_code: Joi.string().trim().required().messages(messagesEs),
  movement_type: Joi.string()
    .valid(
      "Provisión Trimestral",
      "Días Adicionales",
      "Intereses Prestaciones",
      "Anticipo",
      "Pago Intereses",
      "Pago Vacaciones",
      "Pago Utilidades",
      "Liquidación Final",
      "Ajuste Saldo Inicial"
    )
    .required()
    .messages(messagesEs),
  movement_date: isoDateField(true),
  reference_period: Joi.string().trim().max(32).allow("").optional().messages(messagesEs),
  termination_reason: Joi.string()
    .valid("Renuncia", "Despido Justificado", "Despido Injustificado")
    .default("Renuncia")
    .messages(messagesEs),
  amount_usd: optionalPositiveNumber(),
  treasury_account: Joi.string().trim().allow("").optional(),
  reference_number: Joi.string().trim().max(80).allow("").optional().messages(messagesEs),
  guarantee_delta_usd: Joi.number().empty("").min(0).optional().messages(messagesEs),
  interest_delta_usd: Joi.number().empty("").min(0).optional().messages(messagesEs),
  advances_delta_usd: Joi.number().empty("").min(0).optional().messages(messagesEs),
  vacation_delta_usd: Joi.number().empty("").min(0).optional().messages(messagesEs),
  profit_sharing_delta_usd: Joi.number().empty("").min(0).optional().messages(messagesEs),
  notes: Joi.string().trim().max(300).allow("").optional().messages(messagesEs)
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
  ai_enabled: boolean;
  ai_extra_budget_usd: number | string;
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
    }),
  ai_enabled: Joi.boolean().default(true).messages(messagesEs),
  ai_extra_budget_usd: Joi.number()
    .empty("")
    .min(0)
    .max(10000)
    .default(0)
    .messages(messagesEs)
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
