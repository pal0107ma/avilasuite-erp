export interface ResolvedCondominiumResponse {
  id: string;
  domain_id: string;
  legal_name: string;
  launcher_url: string;
  name: string;
  rif: string;
  location: string;
  site: string;
  panel_url: string;
  api_base: string;
  status: string;
  matched_by: "panel_url" | "api_base";
}

export interface ExchangeRateItem {
  name: string;
  rate_date: string;
  from_currency: string;
  to_currency: string;
  rate: number;
  source: string;
  notes?: string;
}

export interface SyncBcvExchangeRateResponse {
  status: "created" | "already_up_to_date" | "skipped_manual_exists" | "disabled";
  rate_date?: string;
  rate?: number;
  api_url?: string;
  from_cache?: boolean;
  message: string;
  snapshot?: ExchangeRateItem;
}

export type AiBaseAlertLevel = "none" | "warning_80" | "exhausted_100";
export type AiExtraAlertLevel = "disabled" | "none" | "warning_80" | "exhausted_100";

export interface AiBillingPeriodSnapshot {
  period_key: string;
  base_tokens_limit: number;
  base_tokens_used: number;
  base_tokens_remaining: number;
  base_usage_percent: number;
  base_alert_level: AiBaseAlertLevel;
  extra_budget_cap_usd: number;
  extra_spend_usd: number;
  extra_spend_exact_usd?: number;
  extra_remaining_usd: number;
  extra_usage_percent: number;
  extra_alert_level: AiExtraAlertLevel;
  can_use_extra_budget: boolean;
  iva_rate: number;
  estimated_extra_iva_usd: number;
  estimated_extra_total_usd: number;
  requests_count: number;
}

export interface AiBillingActivityItem {
  id: string;
  timestamp: string;
  user: string;
  action_label: string;
  base_tokens_charged: number;
  extra_usd: number;
  ok: boolean;
}

export interface AiBillingSummaryResponse {
  current: AiBillingPeriodSnapshot;
  periods: AiBillingPeriodSnapshot[];
  activity: AiBillingActivityItem[];
}

export interface AiStatusResponse extends AiBillingPeriodSnapshot {
  configured: boolean;
  enabled: boolean;
  available: boolean;
  daily_limit: number;
  used_today: number;
  remaining_today: number;
}

export interface SessionContextResponse {
  user: string;
  full_name: string;
  site: string;
  app_version: string;
  condominium: {
    condominium_name: string;
    rif: string;
    base_currency: string;
    secondary_currency: string;
    reserve_fund_percent: number;
    cutoff_day: number;
    due_days: number;
  };
  latest_exchange_rate: ExchangeRateItem | null;
  ai_status?: AiStatusResponse;
}

export interface CondominiumSettingsData {
  condominium_name: string;
  rif: string;
  address?: string;
  email_sender?: string;
  base_currency: string;
  secondary_currency: string;
  reserve_fund_percent: number;
  cutoff_day: number;
  due_days: number;
  aliquot_tolerance: number;
  default_payroll_fund?: string;
  lottt_vacation_base_days?: number;
  lottt_vacation_extra_days_per_year?: number;
  lottt_vacation_bonus_base_days?: number;
  lottt_vacation_bonus_extra_per_year?: number;
  lottt_profit_sharing_days?: number;
  lottt_guarantee_days_per_quarter?: number;
  lottt_additional_days_per_year?: number;
  lottt_retroactive_days_per_year?: number;
  lottt_max_advance_percent?: number;
  lottt_annual_interest_rate?: number;
  auto_sync_bcv_rate?: number | boolean;
  bcv_rate_api_url?: string;
  effective_bcv_rate_api_url?: string;
  bcv_last_sync_at?: string;
  bcv_last_sync_status?: string;
  ai_enabled?: number | boolean;
  ai_extra_budget_usd?: number;
  ai_daily_limit?: number;
  ai_status?: AiStatusResponse;
}

export interface OwnerUnitLink {
  ownership_name: string;
  unit_id: string;
  unit_code: string;
  tower_block?: string;
  floor?: string;
  area_m2: number;
  unit_status: string;
  current_balance_usd?: number;
  status?: "Activo" | "Histórico";
  ownership_percent: number;
  is_primary: number;
  start_date: string;
  end_date?: string;
  cutoff_balance_usd?: number;
  cutoff_balance_ves?: number;
  cutoff_credit_usd?: number;
  notes?: string;
}

export interface OwnerCustodyAccountSummary {
  name: string;
  account_name: string;
  account_type: string;
  currency: "USD" | "VES" | string;
  status: string;
  current_balance: number;
  notes?: string;
}

export interface OwnerItem {
  name: string;
  full_name: string;
  cedula?: string;
  email?: string;
  phone?: string;
  address?: string;
  status: string;
  erpnext_customer?: string;
  notes?: string;
  units: OwnerUnitLink[];
  total_balance_usd?: number;
  custody_accounts_count?: number;
}

export interface OwnerDetailResponse extends OwnerItem {
  active_units: OwnerUnitLink[];
  historic_units: OwnerUnitLink[];
  consolidated_balance_usd?: number;
  consolidated_credit_usd?: number;
  custody_accounts?: OwnerCustodyAccountSummary[];
  recent_payment_reports?: OwnerPaymentReportItem[];
  can_delete: boolean;
  delete_block_reason: string | null;
}

export interface UnitOwnerLink {
  ownership_name: string;
  owner_id: string;
  full_name: string;
  cedula?: string;
  email?: string;
  phone?: string;
  ownership_percent: number;
  is_primary: number;
  start_date: string;
  notes?: string;
}

export interface UnitOwnershipRecord {
  name: string;
  unit: string;
  unit_id?: string;
  unit_code?: string;
  owner_id: string;
  full_name: string;
  cedula?: string;
  email?: string;
  phone?: string;
  status: "Activo" | "Histórico";
  ownership_percent: number;
  is_primary: number;
  start_date: string;
  end_date?: string;
  cutoff_balance_usd: number;
  cutoff_balance_ves: number;
  cutoff_credit_usd: number;
  notes?: string;
}

export interface UnitItem {
  name: string;
  unit_code: string;
  tower_block?: string;
  floor?: string;
  area_m2: number;
  aliquot_percent: number;
  status: string;
  owners: UnitOwnerLink[];
  owner_name: string;
  owner_cedula?: string;
  owner_email?: string;
  owner_phone?: string;
  current_balance_usd: number;
  current_balance_ves: number;
  credit_balance_usd: number;
  last_transfer_date?: string;
}

export interface UnitDetailResponse extends UnitItem {
  total_area_m2: string;
  active_units_count: number;
  ownership_records: UnitOwnershipRecord[];
  statement: UnitStatementResponse;
  can_delete: boolean;
  delete_block_reason: string | null;
  active_links_count: number;
}

export interface UnitsListResponse {
  items: UnitItem[];
  total_area_m2: string;
  active_units_count: number;
  aliquot_summary: {
    valid: boolean;
    total_percent: string;
    difference: string;
    tolerance: string;
    error: string | null;
  };
}

export interface OwnershipHistoryItem {
  name: string;
  unit: string;
  transfer_date: string;
  previous_owner_name: string;
  new_owner_name: string;
  new_owner_cedula?: string;
  cutoff_balance_usd: number;
  cutoff_balance_ves: number;
  cutoff_credit_usd: number;
  notes?: string;
}

export interface FundItem {
  name: string;
  fund_name: string;
  fund_type: "Reserva" | "Prestaciones" | "Especial" | string;
  status: "Activo" | "Inactivo" | string;
  is_default_reserve: number;
  accounting_balance_usd: number;
  available_cash_usd: number;
  available_cash_ves: number;
  description?: string;
  can_edit_accounting_balance?: boolean;
  accounting_lock_reason?: string | null;
}

export type AttachmentCategory = "expenses" | "payments" | "treasury";

export type AttachmentDoctype =
  | "Condominium Expense"
  | "Condominium Payment"
  | "Treasury Movement"
  | "Owner Payment Report";

export interface UploadAttachmentResponse {
  s3_key: string;
  bucket: string;
  content_type: string;
  extension: string;
  size: number;
  filename: string;
  doctype: AttachmentDoctype | null;
  docname: string | null;
}

export interface OwnerReportTargetUnit {
  unit_id: string;
  unit_code: string;
}

export interface OwnerReportApprovedPayment {
  payment_name: string;
  unit_id: string;
  unit_code: string;
  amount_original: number;
  amount_usd: number;
}

export interface OwnerPaymentReportItem {
  name: string;
  status: "Pendiente" | "Aprobado" | "Rechazado" | "Anulado" | "Revertido";
  is_receipt_only?: boolean;
  unit: string;
  unit_code?: string;
  unit_code_snapshot?: string;
  target_units?: OwnerReportTargetUnit[];
  condominium_owner: string;
  owner_name_snapshot?: string;
  submitted_by_cedula: string;
  submitted_at?: string;
  payment_type: "Comprobante" | "Pago Total" | "Abono" | string;
  payment_date?: string;
  payment_method?: string;
  treasury_account?: string;
  treasury_account_name?: string;
  currency?: "USD" | "VES" | "";
  amount_original: number;
  exchange_rate: number;
  amount_usd_estimated: number;
  reference_number?: string;
  target_notice?: string;
  target_notice_period?: string;
  receipt_s3_key?: string;
  receipt_sha256?: string;
  has_duplicate_hash?: boolean;
  owner_notes?: string;
  reviewed_by?: string;
  reviewed_at?: string;
  review_notes?: string;
  rejection_reason?: string;
  reversal_reason?: string;
  approved_payment?: string;
  approved_payments?: OwnerReportApprovedPayment[];
  ai_match_status?: "Sin analizar" | "Coincide" | "Revisar";
  ai_confidence?: number;
  ai_summary?: string;
  ai_verification?: AiPaymentVerificationResult | null;
  ai_analyzed_at?: string;
}

export interface OwnerReportReviewOpenNotice {
  notice_id: string;
  period_key: string;
  issue_date: string;
  due_date: string;
  total_usd: number;
  outstanding_usd: number;
  status: string;
}

export interface OwnerReportReviewUnitContext {
  unit_id: string;
  unit_code: string;
  tower_block?: string;
  status: string;
  selected_by_owner: boolean;
  current_balance_usd: number;
  current_balance_ves: number;
  credit_balance_usd: number;
  open_notices: OwnerReportReviewOpenNotice[];
}

export interface OwnerReportReviewContextResponse {
  report_name: string;
  target_notice: {
    notice_id: string;
    unit_id: string;
    period_key: string;
    outstanding_usd: number;
    status: string;
  } | null;
  units: OwnerReportReviewUnitContext[];
  duplicate_hash_reports?: Array<{
    report_name: string;
    status: string;
    unit_code: string;
    approved_payment: string;
    submitted_at: string;
  }>;
  latest_exchange_rate: {
    rate_date: string;
    rate: number;
    source: string;
  } | null;
}

export interface OwnerPaymentReportsResponse {
  items: OwnerPaymentReportItem[];
  pending_count: number;
}

export type AllocationBasis =
  | "Alícuota"
  | "Partes Iguales"
  | "Por Torre (Alícuota)"
  | "Por Torre (Partes Iguales)";

export interface ExpenseInstallmentItem {
  name: string;
  installment_number: number;
  installment_total: number;
  period_key: string;
  amount_usd: number;
  settled_in?: string | null;
}

export interface ExpenseItem {
  name: string;
  period_key: string;
  expense_date: string;
  expense_type: "Común" | "Exclusivo" | "Extraordinario" | string;
  allocation_basis?: AllocationBasis | string;
  target_tower?: string;
  target_unit?: string;
  target_unit_code?: string;
  apply_reserve_fund?: number;
  category: string;
  description?: string;
  supplier_name: string;
  invoice_number?: string;
  original_currency: string;
  original_amount: number;
  exchange_rate: number;
  amount_usd: number;
  paid_usd: number;
  outstanding_usd: number;
  payment_status: "Por Pagar" | "Parcial" | "Pagado";
  fund?: string;
  fund_name?: string;
  charge_to_fund?: number;
  exclude_from_settlement?: number;
  is_deferred?: number;
  installment_count?: number;
  installments?: ExpenseInstallmentItem[];
  installment_for_period?: ExpenseInstallmentItem | null;
  is_reimbursement?: number;
  reimbursement_unit?: string;
  reimbursement_unit_code?: string;
  reimbursement_person_name?: string;
  reimbursement_mode?: "" | "Tesorería" | "Saldo a Favor" | string;
  recurring_template?: string;
  treasury_account?: string;
  payment_movement?: string;
  receipt_s3_key?: string;
  settled_in?: string;
  can_cancel?: boolean;
  docstatus: number;
}

export interface RecurringExpenseTemplateItem {
  name: string;
  template_name: string;
  status: "Activo" | "Inactivo";
  expense_type: "Común" | "Exclusivo" | "Extraordinario";
  allocation_basis: AllocationBasis;
  target_tower?: string;
  target_unit?: string;
  target_unit_code?: string;
  apply_reserve_fund: number;
  category: string;
  supplier_name: string;
  description: string;
  original_currency: "USD" | "VES";
  default_amount: number;
  is_variable_amount: number;
  default_day_of_month: number;
  fund?: string;
  fund_name?: string;
  charge_to_fund: number;
  exclude_from_settlement: number;
  default_payment_mode: "Por Pagar" | "Pagado";
  default_treasury_account?: string;
  default_treasury_account_name?: string;
}

export interface RecurringExpensePreviewItem extends RecurringExpenseTemplateItem {
  suggested_expense_date: string;
  already_generated: boolean;
  existing_expense?: string | null;
}

export interface ExpenseDisbursementItem {
  name: string;
  movement_date: string;
  movement_type: string;
  source_account: string;
  source_account_name: string;
  source_currency: "USD" | "VES";
  source_amount: number;
  exchange_rate: number;
  amount_usd: number;
  fx_gain_loss_usd?: number;
  reference_number?: string;
  receipt_s3_key?: string;
  notes?: string;
  docstatus: number;
}

export interface ExpenseDisbursementsResponse {
  expense: {
    name: string;
    period_key: string;
    expense_date: string;
    supplier_name: string;
    invoice_number?: string;
    description: string;
    original_currency: string;
    original_amount: number;
    amount_usd: number;
    paid_usd: number;
    outstanding_usd: number;
    payment_status: "Por Pagar" | "Parcial" | "Pagado";
  };
  items: ExpenseDisbursementItem[];
}

export interface SettlementPreviewResponse {
  period_key: string;
  closing_date: string;
  due_date: string;
  exchange_rate_usd_ves: string;
  exchange_rate_source: string;
  reserve_fund_percent: string;
  total_aliquot_percent: string;
  common_expenses_usd: string;
  extraordinary_expenses_usd?: string;
  reserve_eligible_base_usd?: string;
  reserve_contribution_usd: string;
  exclusive_expenses_usd: string;
  grand_total_usd: string;
  grand_total_ves: string;
  expense_count: number;
  excluded_fund_expense_count?: number;
  excluded_fund_expense_total_usd?: string;
  deferred_installments_count?: number;
  lines: Array<{
    unit_code: string;
    owner_snapshot: string;
    aliquot_percent: string;
    common_share_usd: string;
    reserve_share_usd: string;
    exclusive_charges_usd: string;
    total_usd: string;
    total_ves: string;
  }>;
}

export interface NoticeItem {
  name: string;
  is_opening_balance: number;
  settlement?: string;
  period_key: string;
  unit: string;
  unit_code?: string;
  unit_code_snapshot?: string;
  owner_snapshot: string;
  issue_date: string;
  due_date: string;
  total_usd: number;
  total_ves: number;
  outstanding_usd: number;
  status: string;
  pdf_s3_key?: string;
}

export interface TreasuryAccountItem {
  name: string;
  account_name: string;
  account_type: string;
  custodian_owner?: string;
  custodian_owner_name?: string;
  custodian_owner_cedula?: string;
  currency: "USD" | "VES";
  bank_name?: string;
  bank_code?: string;
  account_number?: string;
  holder_name?: string;
  holder_document?: string;
  pago_movil_phone?: string;
  payment_instructions?: string;
  accepts_owner_payments?: number | boolean;
  fund?: string;
  fund_name?: string;
  current_balance: number;
  status: string;
  notes?: string;
  movement_count?: number;
  pending_reports_count?: number;
  can_change_fund?: boolean;
  can_change_custodian?: boolean;
  can_close?: boolean;
  close_block_reason?: string | null;
}

export interface TreasuryMovementItem {
  name: string;
  movement_date: string;
  movement_type: string;
  movement_category?: string;
  source_account?: string;
  source_account_name?: string;
  source_currency?: string;
  source_amount: number;
  bank_fee_amount?: number;
  destination_account?: string;
  destination_account_name?: string;
  destination_currency?: string;
  destination_amount: number;
  exchange_rate: number;
  fund?: string;
  fund_name?: string;
  reference_doctype?: string;
  reference_name?: string;
  reference_number?: string;
  receipt_s3_key?: string;
  is_reconciled?: number;
  reconciled_at?: string;
  reconciled_by?: string;
  can_cancel?: boolean;
  notes?: string;
}

export interface TreasuryAccountStatementEntry {
  name: string;
  movement_date: string;
  movement_type: string;
  movement_category: string;
  direction: "in" | "out";
  currency: "USD" | "VES";
  amount: number;
  signed_amount: number;
  bank_fee_amount: number;
  running_balance: number;
  counterparty_account: string;
  counterparty_account_name: string;
  reference_doctype: string;
  reference_name: string;
  reference_number: string;
  receipt_s3_key: string;
  notes: string;
  is_reconciled: number;
  reconciled_at: string;
  reconciled_by: string;
  can_cancel: boolean;
}

export interface TreasuryAccountStatementResponse {
  account: TreasuryAccountItem;
  book_balance: number;
  reconciled_balance: number;
  unreconciled_count: number;
  total_inflows: number;
  total_outflows: number;
  movement_count: number;
  filtered_count: number;
  entries: TreasuryAccountStatementEntry[];
}

export interface TreasuryReconcileBalanceResponse {
  account_id: string;
  account_name: string;
  currency: "USD" | "VES";
  statement_date: string;
  book_balance_at_date: number;
  actual_balance: number;
  difference: number;
  balanced: boolean;
  adjustment_movement: Record<string, unknown> | null;
}

export interface PaymentItem {
  name: string;
  unit: string;
  unit_code?: string;
  payment_date: string;
  payment_method: string;
  treasury_account?: string;
  treasury_account_name?: string;
  currency: "USD" | "VES";
  amount_original: number;
  exchange_rate: number;
  amount_usd: number;
  allocation_mode: string;
  allocated_total_usd: number;
  excess_credit_usd: number;
  reference_number?: string;
  receipt_s3_key?: string;
  docstatus: number;
}

export interface UnitStatementResponse {
  unit_code: string;
  owner_name: string;
  as_of_date: string;
  exchange_rate_usd_ves: string | null;
  outstanding_usd: string;
  outstanding_ves: string | null;
  overdue_usd: string;
  credit_balance_usd: string;
  net_balance_usd: string;
  overdue_months: number;
  aging_bucket: string;
  ledger: Array<{
    date: string;
    entry_type: string;
    reference: string;
    period_key: string;
    description: string;
    debit_usd: string;
    credit_usd: string;
    running_balance_usd: string;
  }>;
}

export interface DelinquencySummaryResponse {
  as_of_date: string;
  exchange_rate_usd_ves: string | null;
  total_units: number;
  delinquent_units: number;
  total_outstanding_usd: string;
  total_outstanding_ves: string | null;
  total_overdue_usd: string;
  total_credit_balance_usd: string;
  buckets: Record<
    string,
    {
      unit_count: number;
      outstanding_usd: string;
      overdue_usd: string;
    }
  >;
  units: Array<{
    unit_code: string;
    owner_name: string;
    outstanding_usd: string;
    overdue_usd: string;
    credit_balance_usd: string;
    overdue_months: number;
    aging_bucket: string;
  }>;
}

export interface PayrollConceptItem {
  name: string;
  concept_code: string;
  concept_name: string;
  concept_type: string;
  calc_mode: string;
  default_currency: string;
  default_rate_or_amount: number;
  affects_integral_salary: number;
  is_statutory: number;
  is_active: number;
}

export interface WorkerConceptAssignment {
  name?: string;
  concept: string;
  currency: "USD" | "VES";
  rate_or_amount: number;
  prorate_by_frequency: number;
  is_active: number;
}

export interface WorkerItem {
  name: string;
  worker_code: string;
  full_name: string;
  cedula: string;
  position: string;
  status: string;
  hire_date: string;
  termination_date?: string;
  phone?: string;
  email?: string;
  bank_account_info?: string;
  pay_frequency: "Quincenal" | "Mensual" | string;
  salary_currency: "USD" | "VES";
  base_salary_monthly: number;
  cestaticket_monthly_usd: number;
  profit_sharing_days_override?: number;
  notes?: string;
  concepts?: WorkerConceptAssignment[];
  accumulated_guarantee_usd: number;
  accumulated_interest_usd: number;
  accumulated_advances_usd: number;
  accumulated_vacation_provision_usd: number;
  accumulated_profit_sharing_provision_usd: number;
}

export interface WorkerSalaryHistoryItem {
  name: string;
  worker: string;
  effective_date: string;
  salary_currency: "USD" | "VES";
  previous_salary_monthly: number;
  new_salary_monthly: number;
  exchange_rate_usd_ves: number;
  new_salary_usd?: number;
  reason: string;
  notes?: string;
}

export interface WorkerDetailResponse {
  worker: WorkerItem;
  completed_years: number;
  daily_base_salary_usd: number;
  daily_integral_salary_usd: number;
  salary_history: WorkerSalaryHistoryItem[];
}

export interface WorkerAdjustmentInput {
  days_worked?: string | number;
  overtime_hours?: string | number;
  holiday_days?: string | number;
  bonus_usd?: string | number;
  bonus_label?: string;
  deduction_usd?: string | number;
  deduction_label?: string;
}

export interface PayrollRunPreviewSlip {
  worker_code: string;
  full_name: string;
  position: string;
  completed_years: number;
  daily_base_salary_usd: string;
  daily_integral_salary_usd: string;
  gross_earnings_usd: string;
  total_deductions_usd: string;
  net_pay_usd: string;
  net_pay_ves: string;
  employer_contributions_usd: string;
  vacation_provision_usd: string;
  profit_sharing_provision_usd: string;
  items: Array<{
    concept_code: string;
    concept_name: string;
    concept_type: string;
    currency: string;
    amount_original: string;
    amount_usd: string;
    amount_ves: string;
  }>;
}

export interface PayrollRunPreviewResponse {
  period_key: string;
  pay_frequency: string;
  as_of_date: string;
  exchange_rate_usd_ves: string;
  exchange_rate_source: string;
  total_earnings_usd: string;
  total_deductions_usd: string;
  total_net_pay_usd: string;
  total_net_pay_ves: string;
  total_employer_contributions_usd: string;
  total_provisions_usd: string;
  total_condominium_cost_usd: string;
  slips: PayrollRunPreviewSlip[];
}

export interface PayrollSlipDetail {
  name: string;
  payroll_run: string;
  period_key: string;
  pay_frequency: string;
  worker: string;
  worker_code: string;
  worker_name: string;
  position_snapshot: string;
  gross_earnings_usd: number;
  total_deductions_usd: number;
  net_pay_usd: number;
  net_pay_ves: number;
  employer_contributions_usd: number;
  vacation_provision_usd: number;
  profit_sharing_provision_usd: number;
  paid_usd: number;
  outstanding_usd: number;
  payment_status: string;
  items: Array<{
    concept: string;
    concept_name: string;
    concept_type: string;
    currency: string;
    amount_original: number;
    amount_usd: number;
    amount_ves: number;
  }>;
}

export interface PayrollRunDisbursementItem {
  name: string;
  movement_date: string;
  source_account: string;
  source_account_name: string;
  source_currency: "USD" | "VES";
  source_amount: number;
  exchange_rate: number;
  amount_usd: number;
  payroll_slip?: string | null;
  statutory_entity?: string | null;
  reference_number?: string;
  notes?: string;
  docstatus: number;
}

export interface PayrollRunDetailResponse {
  payroll_run: PayrollRunItem;
  slips: PayrollSlipDetail[];
  disbursements: PayrollRunDisbursementItem[];
}

export interface StatutoryObligationsResponse {
  period_key: string | null;
  entities: Array<{
    entity: "IVSS" | "RPE" | "FAOV";
    label: string;
    employee_usd: number;
    employer_usd: number;
    accrued_usd: number;
    paid_usd: number;
    pending_usd: number;
  }>;
  totals: {
    accrued_usd: number;
    paid_usd: number;
    pending_usd: number;
  };
  payments: Array<{
    name: string;
    movement_date: string;
    statutory_entity: string;
    source_account: string;
    source_account_name: string;
    source_currency: "USD" | "VES";
    source_amount: number;
    amount_usd: number;
    reference_name?: string;
    reference_number?: string;
    notes?: string;
  }>;
}

export interface WorkerSettlementPreviewResponse {
  worker_code: string;
  full_name: string;
  termination_date: string;
  termination_reason: "Renuncia" | "Despido Justificado" | "Despido Injustificado";
  fund: string | null;
  completed_years: number;
  remaining_months: number;
  remaining_days: number;
  retroactive_years: number;
  daily_base_usd: string;
  daily_integral_usd: string;
  accumulated_guarantee_usd: string;
  retroactive_prestaciones_usd: string;
  selected_regime: string;
  applicable_prestaciones_usd: string;
  indemnification_usd: string;
  accumulated_interest_usd: string;
  fractional_vacation_usd: string;
  fractional_profit_sharing_usd: string;
  accumulated_advances_usd: string;
  gross_settlement_usd: string;
  net_settlement_usd: string;
  available_fund_cash_usd: string;
  funding_shortfall_usd: string;
  is_fully_funded: boolean;
}

export interface BatchLaborProvisionResponse {
  movement_type: string;
  movement_date: string;
  annual_interest_rate: number;
  eligible_count: number;
  total_usd: number;
  created_count?: number;
  created_movements?: string[];
  items: Array<{
    worker: string;
    worker_code: string;
    full_name: string;
    completed_years: number;
    reference_period: string;
    daily_integral_usd: number;
    days_applied: number;
    amount_usd: number;
    eligible: boolean;
    skip_reason: string;
  }>;
}

export interface PayrollRunItem {
  name: string;
  period_key: string;
  pay_frequency: string;
  period_sequence: string;
  start_date: string;
  end_date: string;
  payment_date: string;
  exchange_rate_usd_ves: number;
  total_earnings_usd: number;
  total_deductions_usd: number;
  total_net_pay_usd: number;
  total_net_pay_ves: number;
  total_employer_contributions_usd: number;
  total_provisions_usd: number;
  total_condominium_cost_usd: number;
  paid_usd: number;
  outstanding_pay_usd: number;
  payment_status: string;
  generated_expense?: string;
  docstatus: number;
}

export interface LaborLiabilityMovementItem {
  name: string;
  worker: string;
  worker_code?: string;
  worker_name?: string;
  movement_date: string;
  movement_type: string;
  reference_period?: string;
  termination_reason?: string;
  days_applied: number;
  daily_integral_salary_usd: number;
  amount_usd: number;
  indemnification_usd?: number;
  selected_regime?: string;
  funding_shortfall_usd: number;
  treasury_account?: string;
  treasury_movement?: string;
  docstatus?: number;
}

export interface AssemblyFinancialReportResponse {
  condominium_name: string;
  period_key: string | null;
  as_of_date: string;
  executive_summary: {
    total_units: number;
    delinquent_units: number;
    accounts_receivable_usd: string;
    accounts_receivable_ves: string | null;
    overdue_receivable_usd: string;
    unit_credit_balances_usd: string;
    cash_income_equiv_usd: string;
    cash_expense_equiv_usd: string;
    net_cash_flow_equiv_usd: string;
    total_treasury_equiv_usd: string;
    total_funds_accounting_usd: string;
    total_labor_liability_usd: string;
    labor_liability_coverage_percent: string;
  };
  delinquency: DelinquencySummaryResponse;
  income_vs_expense: {
    cash_basis: Record<string, string | number>;
    accrual_basis: Record<string, string | number>;
  };
  expenses_by_category: {
    expense_count: number;
    common_total_usd: string;
    exclusive_total_usd: string;
    grand_total_usd: string;
    categories: Array<{
      category: string;
      count: number;
      common_usd: string;
      exclusive_usd: string;
      total_usd: string;
      paid_usd: string;
      unpaid_usd: string;
      share_percent: string;
    }>;
    suppliers: Array<{ supplier_name: string; count: number; total_usd: string }>;
  };
  funds_reconciliation: {
    summary: Record<string, string>;
    funds: Array<{
      fund_name: string;
      fund_type: string;
      accounting_balance_usd: string;
      available_cash_usd: string;
      available_cash_ves: string;
      available_cash_equiv_usd: string;
      liquidity_variance_usd: string;
      coverage_percent: string;
    }>;
    treasury_accounts: Array<{
      account_name: string;
      account_type: string;
      currency: string;
      bank_name: string;
      fund: string;
      current_balance: string;
      equiv_usd: string;
    }>;
  };
  labor_liability: {
    active_workers_count: number;
    hide_individual_salaries: boolean;
    summary: Record<string, string | null>;
    workers: Array<Record<string, string | number | null>>;
  };
}

export interface AccountingStatusResponse {
  company: string;
  default_currency: string;
  accounting_locked_until: string | null;
  accounts_count: number;
  journal_entries_count: number;
  gl_entries_count: number;
}

export interface ChartOfAccountItem {
  name: string;
  account_number: string;
  account_name: string;
  parent_account: string;
  root_type: string;
  account_currency: "USD" | "VES" | string;
  is_group: number;
  disabled?: number;
  is_base_account?: boolean;
  is_controlled?: boolean;
  controlled_by?: string | null;
  depth?: number;
  balance_usd: number;
  balance_account_currency: number;
}

export interface TrialBalanceRow {
  account: string;
  account_number: string;
  account_name: string;
  root_type: string;
  account_currency: "USD" | "VES" | string;
  opening_debit_usd: number;
  opening_credit_usd: number;
  period_debit_usd: number;
  period_credit_usd: number;
  closing_debit_usd: number;
  closing_credit_usd: number;
  balance_account_currency: number;
}

export interface TrialBalanceResponse {
  company: string;
  currency: string;
  from_date: string;
  to_date: string;
  rows: TrialBalanceRow[];
  totals: {
    opening_debit_usd: number;
    opening_credit_usd: number;
    period_debit_usd: number;
    period_credit_usd: number;
    closing_debit_usd: number;
    closing_credit_usd: number;
    is_balanced: boolean;
  };
}

export interface BalanceSheetLine {
  account: string;
  account_number: string;
  account_name: string;
  account_currency: "USD" | "VES" | string;
  balance_usd: number;
  balance_account_currency: number;
}

export interface BalanceSheetResponse {
  company: string;
  currency: string;
  as_of_date: string;
  assets: BalanceSheetLine[];
  liabilities: BalanceSheetLine[];
  equity: BalanceSheetLine[];
  current_result_usd: number;
  totals: {
    assets_usd: number;
    liabilities_usd: number;
    equity_usd: number;
    liabilities_and_equity_usd: number;
    difference_usd: number;
    is_balanced: boolean;
  };
}

export interface IncomeStatementLine {
  account: string;
  account_number: string;
  account_name: string;
  amount_usd: number;
}

export interface IncomeStatementResponse {
  company: string;
  currency: string;
  from_date: string;
  to_date: string;
  income: IncomeStatementLine[];
  expenses: IncomeStatementLine[];
  totals: {
    income_usd: number;
    expenses_usd: number;
    net_result_usd: number;
  };
}

export interface JournalEntrySummary {
  name: string;
  posting_date: string;
  voucher_type: string;
  total_debit: number;
  total_credit: number;
  multi_currency: number;
  cheque_no?: string;
  user_remark?: string;
  docstatus: number;
  source_doctype?: string | null;
  source_name?: string | null;
  can_cancel_directly: boolean;
}

export interface JournalEntryDetail {
  name: string;
  company: string;
  posting_date: string;
  voucher_type: string;
  multi_currency: number;
  total_debit: number;
  total_credit: number;
  cheque_no: string;
  user_remark: string;
  docstatus: number;
  accounts: Array<{
    account: string;
    account_currency: "USD" | "VES" | string;
    exchange_rate: number;
    debit_in_account_currency: number;
    credit_in_account_currency: number;
    debit: number;
    credit: number;
    user_remark: string;
  }>;
}

export interface VesRevaluationPreviewResponse {
  company: string;
  as_of_date: string;
  closing_rate_ves_per_usd: number;
  items: Array<{
    account: string;
    account_name: string;
    balance_ves: number;
    book_balance_usd: number;
    fair_balance_usd: number;
    diff_usd: number;
  }>;
  total_gain_usd: number;
  total_loss_usd: number;
  net_diff_usd: number;
  has_adjustments: boolean;
  journal_entry?: string | null;
  message?: string;
}

export interface AccountLedgerRow {
  name: string;
  posting_date: string;
  voucher_type: string;
  voucher_no: string;
  against: string;
  remarks: string;
  debit_usd: number;
  credit_usd: number;
  debit_account_currency: number;
  credit_account_currency: number;
  running_balance_usd: number;
  running_balance_account_currency: number;
}

export interface AccountLedgerResponse {
  company: string;
  account: string;
  account_number: string;
  account_name: string;
  root_type: string;
  account_currency: "USD" | "VES" | string;
  from_date: string;
  to_date: string;
  opening_balance_usd: number;
  opening_balance_account_currency: number;
  total_debit_usd: number;
  total_credit_usd: number;
  total_debit_account_currency: number;
  total_credit_account_currency: number;
  closing_balance_usd: number;
  closing_balance_account_currency: number;
  rows: AccountLedgerRow[];
}

export interface AccountingReconciliationCheck {
  key: string;
  label: string;
  currency: "USD" | "VES";
  operational_balance: number;
  gl_balance: number;
  difference: number;
  is_reconciled: boolean;
}

export interface AccountingReconciliationHealthResponse {
  company: string;
  as_of_date: string;
  all_reconciled: boolean;
  discrepancy_count: number;
  ves_revaluation_pending_usd: number;
  checks: AccountingReconciliationCheck[];
}

export interface FiscalYearCloseLine {
  account: string;
  account_number: string;
  account_name: string;
  root_type: string;
  debit_usd: number;
  credit_usd: number;
}

export interface FiscalYearClosePreviewResponse {
  company: string;
  fiscal_year: number;
  closing_date: string;
  retained_earnings_account: string;
  existing_closing_entry: string | null;
  lines: FiscalYearCloseLine[];
  total_income_usd: number;
  total_expense_usd: number;
  net_result_usd: number;
  has_entries: boolean;
  journal_entry?: string | null;
  locked_until?: string | null;
  message?: string;
}

// ---------------------------------------------------------------------------
// Asistente de Inteligencia Artificial y Copiloto Lateral
// ---------------------------------------------------------------------------

export interface AiExpenseExtractionResponse {
  supplier_name: string;
  supplier_rif: string;
  invoice_number: string;
  expense_date: string;
  original_currency: "USD" | "VES";
  original_amount: number | null;
  description: string;
  suggested_category: string;
  suggested_expense_type: "Común" | "Extraordinario" | "Exclusivo";
  confidence: number;
  warnings: string[];
}

export interface AiPaymentReceiptExtractionResponse {
  payment_date: string;
  payment_method: string;
  currency: "USD" | "VES";
  amount_original: number | null;
  reference_number: string;
  bank_name: string;
  payer_name: string;
  suggested_treasury_account: string;
  confidence: number;
  warnings: string[];
}

export interface AiPaymentVerificationCheck {
  field: string;
  ok: boolean;
  reported: unknown;
  extracted: unknown;
}

export interface AiPaymentVerificationResult {
  report_name?: string;
  ai_match_status: "Sin analizar" | "Coincide" | "Revisar";
  confidence: number;
  summary: string;
  extracted: AiPaymentReceiptExtractionResponse;
  checks: AiPaymentVerificationCheck[];
  discrepancies: string[];
  duplicate_payments: string[];
  duplicate_reports: string[];
  ai_analyzed_at?: string;
}

export interface AiSuggestedJournalLine {
  account: string;
  account_number: string;
  account_name: string;
  account_currency: string;
  debit: number;
  credit: number;
  user_remark: string;
}

export interface AiJournalSuggestionResponse {
  posting_date: string;
  user_remark: string;
  total_debit: number;
  total_credit: number;
  lines: AiSuggestedJournalLine[];
  explanation: string;
  operational_module_hint: string | null;
  warnings: string[];
  bcv_rate?: number | null;
}

export interface AiAnomalyItem {
  severity: "warning" | "info";
  title: string;
  detail: string;
}

export interface AiSettlementAnalysisResponse {
  period_key: string;
  metrics: {
    current_common_usd: number;
    current_total_usd: number;
    previous_periods_count: number;
    previous_avg_total_usd: number | null;
    variation_percent: number | null;
    expenses_count: number;
    missing_receipts_count: number;
  };
  anomalies: AiAnomalyItem[];
  executive_summary: string;
  highlights: string[];
  recommendations: string[];
}

export interface AiAssemblySummaryResponse {
  headline: string;
  narrative_summary: string;
  highlights: string[];
  risks: string[];
}

export interface AiMessageDraftResponse {
  mode: "delinquency" | "announcement";
  channel: "whatsapp" | "email";
  tone: string;
  unit_code?: string;
  recipient_name?: string;
  recipient_phone?: string;
  whatsapp_phone?: string;
  recipient_email?: string;
  subject: string;
  body: string;
}

export type AiCopilotActionCardType =
  | "create_expense"
  | "create_manual_journal_entry"
  | "register_payment"
  | "review_payment_report"
  | "message_draft";

export interface AiCopilotActionCard {
  type: AiCopilotActionCardType;
  title: string;
  summary: string;
  attach_chat_file: boolean;
  payload: Record<string, unknown>;
}

export interface AiCopilotNavigationLink {
  label: string;
  path: string;
}

export interface AiCopilotChatResponse {
  reply: string;
  action_card: AiCopilotActionCard | null;
  navigation_link: AiCopilotNavigationLink | null;
  warnings: string[];
  tools_used: string[];
  billing_status?: AiBillingPeriodSnapshot | null;
}
