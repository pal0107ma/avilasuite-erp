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
}

export interface OwnerDetailResponse extends OwnerItem {
  active_units: OwnerUnitLink[];
  historic_units: OwnerUnitLink[];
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
  fund_type: string;
  status: string;
  is_default_reserve: number;
  accounting_balance_usd: number;
  available_cash_usd: number;
  available_cash_ves: number;
}

export interface ExpenseItem {
  name: string;
  period_key: string;
  expense_date: string;
  expense_type: string;
  target_unit?: string;
  target_unit_code?: string;
  category: string;
  supplier_name: string;
  invoice_number?: string;
  original_currency: string;
  original_amount: number;
  exchange_rate: number;
  amount_usd: number;
  treasury_account?: string;
  payment_movement?: string;
  settled_in?: string;
  docstatus: number;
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
  reserve_contribution_usd: string;
  exclusive_expenses_usd: string;
  grand_total_usd: string;
  grand_total_ves: string;
  expense_count: number;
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
}

export interface TreasuryAccountItem {
  name: string;
  account_name: string;
  account_type: string;
  currency: "USD" | "VES";
  bank_name?: string;
  account_number?: string;
  holder_name?: string;
  fund?: string;
  fund_name?: string;
  current_balance: number;
  status: string;
}

export interface TreasuryMovementItem {
  name: string;
  movement_date: string;
  movement_type: string;
  source_account?: string;
  source_account_name?: string;
  source_currency?: string;
  source_amount: number;
  destination_account?: string;
  destination_account_name?: string;
  destination_currency?: string;
  destination_amount: number;
  exchange_rate: number;
  fund?: string;
  fund_name?: string;
  reference_number?: string;
  notes?: string;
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

export interface WorkerItem {
  name: string;
  worker_code: string;
  full_name: string;
  cedula: string;
  position: string;
  status: string;
  hire_date: string;
  termination_date?: string;
  pay_frequency: string;
  salary_currency: "USD" | "VES";
  base_salary_monthly: number;
  cestaticket_monthly_usd: number;
  accumulated_guarantee_usd: number;
  accumulated_interest_usd: number;
  accumulated_advances_usd: number;
  accumulated_vacation_provision_usd: number;
  accumulated_profit_sharing_provision_usd: number;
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
  days_applied: number;
  daily_integral_salary_usd: number;
  amount_usd: number;
  selected_regime?: string;
  funding_shortfall_usd: number;
  treasury_account?: string;
  treasury_movement?: string;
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
