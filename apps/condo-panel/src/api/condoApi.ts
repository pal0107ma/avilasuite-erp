import type {
  AssemblyFinancialReportResponse,
  CondominiumSettingsData,
  DelinquencySummaryResponse,
  ExchangeRateItem,
  ExpenseItem,
  FundItem,
  LaborLiabilityMovementItem,
  NoticeItem,
  OwnerDetailResponse,
  OwnerItem,
  OwnershipHistoryItem,
  PaymentItem,
  PayrollConceptItem,
  PayrollRunItem,
  SessionContextResponse,
  SettlementPreviewResponse,
  SyncBcvExchangeRateResponse,
  TreasuryAccountItem,
  TreasuryMovementItem,
  UnitDetailResponse,
  UnitItem,
  UnitOwnershipRecord,
  UnitsListResponse,
  UnitStatementResponse,
  WorkerItem
} from "../types/condo";
import { getErpClient } from "./httpClient";

interface FrappeEnvelope<T> {
  message: T;
}

async function callGet<T>(
  method: string,
  params?: Record<string, string | number | undefined>,
  options?: { suppressGlobalError?: boolean }
): Promise<T> {
  const { data } = await getErpClient().get<FrappeEnvelope<T>>(`/${method}`, {
    params,
    suppressGlobalError: options?.suppressGlobalError
  });
  return data.message;
}

async function callPost<T>(
  method: string,
  payload?: Record<string, unknown>,
  options?: { suppressGlobalError?: boolean }
): Promise<T> {
  const { data } = await getErpClient().post<FrappeEnvelope<T>>(`/${method}`, payload ?? {}, {
    suppressGlobalError: options?.suppressGlobalError
  });
  return data.message;
}

async function callPut<T>(
  path: string,
  payload?: Record<string, unknown>,
  options?: { suppressGlobalError?: boolean }
): Promise<T> {
  const { data } = await getErpClient().put<FrappeEnvelope<T>>(path, payload ?? {}, {
    suppressGlobalError: options?.suppressGlobalError
  });
  return data.message;
}

async function callDelete<T>(
  path: string,
  options?: { suppressGlobalError?: boolean }
): Promise<T> {
  const { data } = await getErpClient().delete<FrappeEnvelope<T>>(path, {
    suppressGlobalError: options?.suppressGlobalError
  });
  return data.message;
}

export const condoApi = {
  // Contexto y configuración
  getSessionContext: (opts?: { suppressGlobalError?: boolean }) =>
    callGet<SessionContextResponse>("get_session_context", undefined, opts),
  getSettings: () => callGet<CondominiumSettingsData>("get_settings"),
  updateSettings: (payload: Partial<CondominiumSettingsData>) =>
    callPost<CondominiumSettingsData>("update_settings", payload as Record<string, unknown>),

  // Tasas de cambio
  listExchangeRates: (limit = 30) =>
    callGet<{ items: ExchangeRateItem[] }>("list_exchange_rates", { limit }),
  createExchangeRate: (payload: {
    rate_date: string;
    rate: number | string;
    source: string;
    notes?: string;
  }) => callPost<ExchangeRateItem>("create_exchange_rate", payload),
  syncBcvExchangeRate: (forceRefresh = true) =>
    callPost<SyncBcvExchangeRateResponse>("sync_bcv_exchange_rate", {
      force_refresh: forceRefresh ? 1 : 0
    }),

  // Propietarios (registro independiente + REST /:id)
  listOwners: (params?: { status?: string; search?: string }) =>
    callGet<{ items: OwnerItem[] }>("list_owners", {
      ...(params?.status ? { status: params.status } : {}),
      ...(params?.search ? { search: params.search } : {})
    }),
  getOwner: (ownerId: string, opts?: { suppressGlobalError?: boolean }) =>
    callGet<OwnerDetailResponse>(`owners/${encodeURIComponent(ownerId)}`, undefined, opts),
  createOwner: (payload: Record<string, unknown>) => callPost<OwnerItem>("create_owner", payload),
  updateOwner: (payload: Record<string, unknown>) => callPost<OwnerItem>("update_owner", payload),
  updateOwnerById: (ownerId: string, payload: Record<string, unknown>) =>
    callPut<OwnerItem>(`/owners/${encodeURIComponent(ownerId)}`, payload),
  deleteOwner: (ownerId: string) =>
    callDelete<{ deleted: boolean; owner_id: string }>(`/owners/${encodeURIComponent(ownerId)}`),

  // Unidades y Vínculo N:M (Unit Ownership + REST /:id por UUID)
  listUnits: (status?: string) =>
    callGet<UnitsListResponse>("list_units", status ? { status } : undefined),
  getUnit: (unitId: string, asOfDate?: string, opts?: { suppressGlobalError?: boolean }) =>
    callGet<UnitDetailResponse>(
      `units/${encodeURIComponent(unitId)}`,
      asOfDate ? { as_of_date: asOfDate } : undefined,
      opts
    ),
  createUnit: (payload: Record<string, unknown>) => callPost<UnitItem>("create_unit", payload),
  updateUnit: (payload: Record<string, unknown>) => callPost<UnitItem>("update_unit", payload),
  updateUnitById: (unitId: string, payload: Record<string, unknown>) =>
    callPut<UnitItem>(`/units/${encodeURIComponent(unitId)}`, payload),
  deleteUnit: (unitId: string) =>
    callDelete<{ deleted: boolean; unit_id: string; unit_code: string; removed_active_links: number }>(
      `/units/${encodeURIComponent(unitId)}`
    ),
  listUnitOwnerships: (params?: { unit_code?: string; owner_id?: string; status?: string }) =>
    callGet<{ items: UnitOwnershipRecord[] }>("list_unit_ownerships", {
      ...(params?.unit_code ? { unit_code: params.unit_code } : {}),
      ...(params?.owner_id ? { owner_id: params.owner_id } : {}),
      ...(params?.status ? { status: params.status } : {})
    }),
  assignUnitOwner: (payload: {
    unit_code: string;
    owner_id: string;
    ownership_percent?: number;
    is_primary?: number;
    start_date?: string;
    notes?: string;
  }) => callPost<Record<string, unknown>>("assign_unit_owner", payload),
  updateUnitOwnership: (payload: {
    ownership_name: string;
    ownership_percent?: number;
    is_primary?: number;
    notes?: string;
  }) => callPost<Record<string, unknown>>("update_unit_ownership", payload),
  removeUnitOwner: (payload: { ownership_name: string; end_date?: string; notes?: string }) =>
    callPost<Record<string, unknown>>("remove_unit_owner", payload),
  transferOwnership: (payload: Record<string, unknown>) =>
    callPost<{
      unit: UnitItem;
      ownership_links: Array<Record<string, unknown>>;
      ownership_history: OwnershipHistoryItem;
    }>("transfer_ownership", payload),
  listOwnershipHistory: (unitCode?: string) =>
    callGet<{ items: OwnershipHistoryItem[] }>(
      "list_ownership_history",
      unitCode ? { unit_code: unitCode } : undefined
    ),

  // Fondos y Tesorería
  listFunds: () => callGet<{ items: FundItem[] }>("list_funds"),
  createFund: (payload: Record<string, unknown>) => callPost<FundItem>("create_fund", payload),
  listTreasuryAccounts: (status = "Activa") =>
    callGet<{ items: TreasuryAccountItem[] }>("list_treasury_accounts", { status }),
  createTreasuryAccount: (payload: Record<string, unknown>) =>
    callPost<TreasuryAccountItem>("create_treasury_account", payload),
  listTreasuryMovements: (limit = 100) =>
    callGet<{ items: TreasuryMovementItem[] }>("list_treasury_movements", { limit }),
  createTreasuryMovement: (payload: Record<string, unknown>) =>
    callPost<TreasuryMovementItem>("create_treasury_movement", payload),

  // Gastos, Cierres Mensuales y Avisos
  listExpenses: (periodKey?: string) =>
    callGet<{ items: ExpenseItem[] }>(
      "list_expenses",
      periodKey ? { period_key: periodKey } : undefined
    ),
  createExpense: (payload: Record<string, unknown>) =>
    callPost<ExpenseItem>("create_expense", payload),
  cancelExpense: (expenseName: string) =>
    callPost<ExpenseItem>("cancel_expense", { expense_name: expenseName }),
  payExpense: (payload: {
    expense_name: string;
    treasury_account: string;
    movement_date?: string;
    reference_number?: string;
  }) => callPost<Record<string, unknown>>("pay_expense", payload),
  previewMonthlySettlement: (payload: {
    period_key: string;
    exchange_rate_usd_ves?: string | number;
  }) => callPost<SettlementPreviewResponse>("preview_monthly_settlement", payload),
  createMonthlySettlement: (payload: Record<string, unknown>) =>
    callPost<Record<string, unknown>>("create_monthly_settlement", payload),
  submitMonthlySettlement: (periodKey: string) =>
    callPost<Record<string, unknown>>("submit_monthly_settlement", { period_key: periodKey }),
  listNotices: (periodKey?: string, unit?: string) =>
    callGet<{ items: NoticeItem[] }>("list_notices", {
      ...(periodKey ? { period_key: periodKey } : {}),
      ...(unit ? { unit } : {})
    }),

  // Cobranza, Estado de Cuenta y Morosidad
  previewPaymentAllocation: (payload: { unit_code: string; payment_amount_usd: string | number }) =>
    callPost<{
      allocated_total_usd: string;
      excess_credit_usd: string;
      allocations: Array<{
        notice: string;
        period_key: string;
        allocated_usd: string;
        outstanding_after_usd: string;
      }>;
    }>("preview_payment_allocation", payload),
  registerPayment: (payload: Record<string, unknown>) =>
    callPost<PaymentItem>("register_payment", payload),
  cancelPayment: (paymentName: string) =>
    callPost<PaymentItem>("cancel_payment", { payment_name: paymentName }),
  listPayments: (unitCode?: string, limit = 100) =>
    callGet<{ items: PaymentItem[] }>("list_payments", {
      ...(unitCode ? { unit_code: unitCode } : {}),
      limit
    }),
  getUnitStatement: (unitCode: string, asOfDate?: string) =>
    callGet<UnitStatementResponse>("get_unit_statement", {
      unit_code: unitCode,
      ...(asOfDate ? { as_of_date: asOfDate } : {})
    }),
  getDelinquencySummary: (asOfDate?: string) =>
    callGet<DelinquencySummaryResponse>(
      "get_delinquency_summary",
      asOfDate ? { as_of_date: asOfDate } : undefined
    ),

  // Saldos iniciales
  validateOpeningBalances: (payload: Record<string, unknown>) =>
    callPost<{
      valid: boolean;
      errors: string[];
      unit_count: number;
      account_count: number;
      fund_count: number;
      total_aliquot_percent: string;
      total_units_receivable_usd: string;
      total_units_credit_usd: string;
      total_treasury_usd: string;
      total_treasury_ves: string;
    }>("validate_opening_balances", payload),
  importOpeningBalances: (payload: Record<string, unknown>) =>
    callPost<{ idempotent_hit: boolean; batch: Record<string, unknown> }>(
      "import_opening_balances",
      payload
    ),

  // Nómina y Pasivo Laboral LOTTT
  seedPayrollConcepts: () =>
    callPost<{ created: string[]; existing: string[] }>("seed_payroll_concepts"),
  listPayrollConcepts: () => callGet<{ items: PayrollConceptItem[] }>("list_payroll_concepts"),
  listWorkers: (status?: string) =>
    callGet<{ items: WorkerItem[] }>("list_workers", status ? { status } : undefined),
  createWorker: (payload: Record<string, unknown>) =>
    callPost<WorkerItem>("create_worker", payload),
  updateWorkerSalary: (payload: Record<string, unknown>) =>
    callPost<Record<string, unknown>>("update_worker_salary", payload),
  listWorkerSalaryHistory: (workerCode: string) =>
    callGet<{ items: Array<Record<string, unknown>> }>("list_worker_salary_history", {
      worker_code: workerCode
    }),
  previewPayrollRun: (payload: Record<string, unknown>) =>
    callPost<Record<string, unknown>>("preview_payroll_run", payload),
  createPayrollRun: (payload: Record<string, unknown>) =>
    callPost<PayrollRunItem>("create_payroll_run", payload),
  submitPayrollRun: (payrollRunName: string) =>
    callPost<PayrollRunItem>("submit_payroll_run", { payroll_run_name: payrollRunName }),
  cancelPayrollRun: (payrollRunName: string) =>
    callPost<PayrollRunItem>("cancel_payroll_run", { payroll_run_name: payrollRunName }),
  listPayrollRuns: (periodKey?: string) =>
    callGet<{ items: PayrollRunItem[] }>(
      "list_payroll_runs",
      periodKey ? { period_key: periodKey } : undefined
    ),
  payPayrollRun: (payload: Record<string, unknown>) =>
    callPost<Record<string, unknown>>("pay_payroll_run", payload),
  listLaborLiabilityMovements: (workerCode?: string) =>
    callGet<{ items: LaborLiabilityMovementItem[] }>(
      "list_labor_liability_movements",
      workerCode ? { worker_code: workerCode } : undefined
    ),
  createLaborLiabilityMovement: (payload: Record<string, unknown>) =>
    callPost<LaborLiabilityMovementItem>("create_labor_liability_movement", payload),
  previewWorkerSettlement: (workerCode: string, terminationDate?: string) =>
    callGet<Record<string, unknown>>("preview_worker_settlement", {
      worker_code: workerCode,
      ...(terminationDate ? { termination_date: terminationDate } : {})
    }),
  settleWorkerLiquidation: (payload: Record<string, unknown>) =>
    callPost<LaborLiabilityMovementItem>("settle_worker_liquidation", payload),

  // Reportes y Exportación CSV / XLSX (sin PDFs)
  getAssemblyFinancialReport: (params?: {
    period_key?: string;
    as_of_date?: string;
    hide_individual_salaries?: number;
  }) => callGet<AssemblyFinancialReportResponse>("get_assembly_financial_report", params),

  downloadFinancialReport: async (params: {
    report_type: string;
    file_format: "xlsx" | "csv";
    period_key?: string;
    as_of_date?: string;
    unit_code?: string;
    hide_individual_salaries?: number;
  }): Promise<void> => {
    const resp = await getErpClient().get<Blob>("/export_financial_report", {
      params,
      responseType: "blob"
    });
    const disposition = String(resp.headers["content-disposition"] || "");
    const match = disposition.match(/filename=([^;]+)/i);
    const filename = match
      ? match[1].replace(/["']/g, "").trim()
      : `${params.report_type}.${params.file_format}`;
    const url = window.URL.createObjectURL(resp.data);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.URL.revokeObjectURL(url);
  }
};
