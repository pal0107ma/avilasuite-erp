import type {
  AccountLedgerResponse,
  AccountingReconciliationHealthResponse,
  AccountingStatusResponse,
  AiAssemblySummaryResponse,
  AiBillingPeriodSnapshot,
  AiBillingSummaryResponse,
  AiCopilotChatResponse,
  AiExpenseExtractionResponse,
  AiJournalSuggestionResponse,
  AiMessageDraftResponse,
  AiPaymentReceiptExtractionResponse,
  AiPaymentVerificationResult,
  AiSettlementAnalysisResponse,
  AiStatusResponse,
  AssemblyFinancialReportResponse,
  AttachmentCategory,
  AttachmentDoctype,
  BalanceSheetResponse,
  BatchLaborProvisionResponse,
  ChartOfAccountItem,
  CondominiumSettingsData,
  DelinquencySummaryResponse,
  ExchangeRateItem,
  ExpenseDisbursementsResponse,
  ExpenseItem,
  FiscalYearClosePreviewResponse,
  FundItem,
  IncomeStatementResponse,
  JournalEntryDetail,
  JournalEntrySummary,
  LaborLiabilityMovementItem,
  NoticeItem,
  OwnerDetailResponse,
  OwnerItem,
  OwnerPaymentReportItem,
  OwnerPaymentReportsResponse,
  OwnerReportReviewContextResponse,
  OwnershipHistoryItem,
  PaymentItem,
  PayrollConceptItem,
  PayrollRunDetailResponse,
  PayrollRunItem,
  PayrollRunPreviewResponse,
  RecurringExpensePreviewItem,
  RecurringExpenseTemplateItem,
  SessionContextResponse,
  SettlementPreviewResponse,
  StatutoryObligationsResponse,
  SyncBcvExchangeRateResponse,
  TreasuryAccountItem,
  TreasuryAccountStatementResponse,
  TreasuryMovementItem,
  TreasuryReconcileBalanceResponse,
  TrialBalanceResponse,
  UnitDetailResponse,
  UnitItem,
  UnitOwnershipRecord,
  UnitsListResponse,
  UnitStatementResponse,
  UploadAttachmentResponse,
  VesRevaluationPreviewResponse,
  WorkerDetailResponse,
  WorkerItem,
  WorkerSettlementPreviewResponse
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
  createFund: (payload: {
    fund_name: string;
    fund_type: string;
    is_default_reserve?: number;
    accounting_balance_usd?: number | string;
    description?: string;
  }) => callPost<FundItem>("create_fund", payload),
  updateFund: (payload: {
    fund_id: string;
    fund_name?: string;
    description?: string;
    is_default_reserve?: number;
    status?: string;
    accounting_balance_usd?: number | string;
  }) => callPost<FundItem>("update_fund", payload),
  listTreasuryAccounts: (status = "Activa") =>
    callGet<{ items: TreasuryAccountItem[] }>("list_treasury_accounts", { status }),
  createTreasuryAccount: (payload: Record<string, unknown>) =>
    callPost<TreasuryAccountItem>("create_treasury_account", payload),
  updateTreasuryAccount: (payload: Record<string, unknown>) =>
    callPost<TreasuryAccountItem>("update_treasury_account", payload),
  listTreasuryMovements: (
    params?:
      | number
      | {
          account?: string;
          movement_type?: string;
          from_date?: string;
          to_date?: string;
          reconciled?: string;
          limit?: number;
        }
  ) => {
    const query =
      typeof params === "number"
        ? { limit: params }
        : {
            limit: params?.limit ?? 150,
            ...(params?.account ? { account: params.account } : {}),
            ...(params?.movement_type ? { movement_type: params.movement_type } : {}),
            ...(params?.from_date ? { from_date: params.from_date } : {}),
            ...(params?.to_date ? { to_date: params.to_date } : {}),
            ...(params?.reconciled !== undefined && params.reconciled !== ""
              ? { reconciled: params.reconciled }
              : {})
          };
    return callGet<{ items: TreasuryMovementItem[] }>("list_treasury_movements", query);
  },
  createTreasuryMovement: (payload: Record<string, unknown>) =>
    callPost<TreasuryMovementItem>("create_treasury_movement", payload),
  cancelTreasuryMovement: (movementName: string) =>
    callPost<{ cancelled: boolean; expense_summary: Record<string, unknown> | null }>(
      "cancel_treasury_movement",
      { movement_name: movementName }
    ),
  handoverCustodyAccount: (payload: {
    source_account_id: string;
    new_custodian_owner: string;
    new_account_name?: string;
    handover_date?: string;
    reference_number?: string;
    notes?: string;
    receipt_s3_key?: string;
  }) =>
    callPost<{
      closed_account: TreasuryAccountItem;
      new_account: TreasuryAccountItem;
      transfer_movement: TreasuryMovementItem | null;
      transferred_amount: number;
      currency: "USD" | "VES";
    }>("handover_custody_account", payload),
  getTreasuryAccountStatement: (params: {
    account_id: string;
    movement_type?: string;
    from_date?: string;
    to_date?: string;
    reconciled?: string;
    limit?: number;
  }) => callGet<TreasuryAccountStatementResponse>("get_treasury_account_statement", params),
  toggleTreasuryMovementReconciled: (movementName: string, isReconciled: boolean) =>
    callPost<{ name: string; is_reconciled: number; reconciled_at: string; reconciled_by: string }>(
      "toggle_treasury_movement_reconciled",
      { movement_name: movementName, is_reconciled: isReconciled ? 1 : 0 }
    ),
  reconcileTreasuryAccountBalance: (payload: {
    account_id: string;
    statement_date: string;
    actual_balance: number | string;
    create_adjustment?: number;
    adjustment_category?: string;
    exchange_rate?: number | string;
    reference_number?: string;
    notes?: string;
  }) => callPost<TreasuryReconcileBalanceResponse>("reconcile_treasury_account_balance", payload),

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
    amount?: number | string;
    movement_date?: string;
    exchange_rate?: number | string;
    reference_number?: string;
    receipt_s3_key?: string;
    notes?: string;
    settle_in_ves_full?: number;
  }) => callPost<Record<string, unknown>>("pay_expense", payload),
  listExpenseDisbursements: (expenseName: string) =>
    callGet<ExpenseDisbursementsResponse>("list_expense_disbursements", {
      expense_name: expenseName
    }),

  // Plantillas de Gastos Recurrentes Mensuales
  listRecurringExpenseTemplates: (status?: string) =>
    callGet<{ items: RecurringExpenseTemplateItem[] }>(
      "list_recurring_expense_templates",
      status ? { status } : undefined
    ),
  createRecurringExpenseTemplate: (payload: Record<string, unknown>) =>
    callPost<RecurringExpenseTemplateItem>("create_recurring_expense_template", payload),
  updateRecurringExpenseTemplate: (payload: Record<string, unknown>) =>
    callPost<RecurringExpenseTemplateItem>("update_recurring_expense_template", payload),
  deleteRecurringExpenseTemplate: (templateId: string) =>
    callPost<{ deleted: boolean; deactivated: boolean; template_id: string }>(
      "delete_recurring_expense_template",
      { template_id: templateId }
    ),
  previewRecurringExpensesForPeriod: (periodKey: string) =>
    callGet<{ period_key: string; items: RecurringExpensePreviewItem[] }>(
      "preview_recurring_expenses_for_period",
      { period_key: periodKey }
    ),
  generateRecurringExpenses: (periodKey: string, items: Array<Record<string, unknown>>) =>
    callPost<{
      period_key: string;
      created_count: number;
      skipped_count: number;
      created: ExpenseItem[];
      skipped: Array<{ template_id: string; reason: string }>;
    }>("generate_recurring_expenses", { period_key: periodKey, items }),

  // Facturas y Comprobantes (MinIO / S3 privado vía proxy autenticado)
  uploadAttachment: async (
    file: File,
    category: AttachmentCategory,
    target?: { doctype: AttachmentDoctype; docname: string; periodOrDate?: string }
  ): Promise<UploadAttachmentResponse> => {
    const formData = new FormData();
    formData.append("file", file);
    formData.append("category", category);
    if (target?.doctype) formData.append("doctype", target.doctype);
    if (target?.docname) formData.append("docname", target.docname);
    if (target?.periodOrDate) formData.append("period_or_date", target.periodOrDate);

    const { data } = await getErpClient().post<FrappeEnvelope<UploadAttachmentResponse>>(
      "/upload_attachment",
      formData,
      { timeout: 60000 }
    );
    return data.message;
  },
  downloadAttachmentBlob: async (
    s3Key: string,
    download = false
  ): Promise<{ blob: Blob; contentType: string; filename: string }> => {
    const response = await getErpClient().get<Blob>("/download_attachment", {
      params: { s3_key: s3Key, download: download ? 1 : 0 },
      responseType: "blob",
      timeout: 60000
    });
    const contentType =
      String(response.headers["content-type"] || response.data.type || "application/octet-stream");
    const disposition = String(response.headers["content-disposition"] || "");
    const match = disposition.match(/filename="?([^";]+)"?/i);
    const fallbackName = s3Key.split("/").pop() || "comprobante";
    return {
      blob: response.data,
      contentType,
      filename: match?.[1] || fallbackName
    };
  },
  deleteDocumentAttachment: (doctype: AttachmentDoctype, docname: string) =>
    callPost<{ deleted: boolean; removed_from_minio: boolean }>("delete_document_attachment", {
      doctype,
      docname
    }),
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
  downloadNoticePdfBlob: async (
    noticeId: string,
    download = true
  ): Promise<{ blob: Blob; filename: string }> => {
    const response = await getErpClient().get<Blob>("/download_notice_pdf", {
      params: { notice_id: noticeId, download: download ? 1 : 0 },
      responseType: "blob",
      timeout: 60000
    });
    const disposition = String(response.headers["content-disposition"] || "");
    const match = disposition.match(/filename="?([^";]+)"?/i);
    return {
      blob: response.data,
      filename: match?.[1] || `Aviso_${noticeId}.pdf`
    };
  },
  generateSettlementPdfs: (periodKey: string, forceRegenerate = false) =>
    callPost<{
      settlement: string;
      total: number;
      generated_count: number;
      failed_count: number;
      failed: Array<{ notice: string; error: string }>;
    }>("generate_settlement_pdfs", {
      period_key: periodKey,
      force_regenerate: forceRegenerate ? 1 : 0
    }),

  // Validación de reportes de pago / comprobantes enviados por propietarios
  listOwnerPaymentReports: (params?: {
    status?: string;
    unit?: string;
    owner_id?: string;
    limit?: number;
  }) =>
    callGet<OwnerPaymentReportsResponse>("list_owner_payment_reports", {
      ...(params?.status ? { status: params.status } : {}),
      ...(params?.unit ? { unit: params.unit } : {}),
      ...(params?.owner_id ? { owner_id: params.owner_id } : {}),
      ...(params?.limit ? { limit: params.limit } : {})
    }),
  getOwnerReportReviewContext: (reportName: string) =>
    callGet<OwnerReportReviewContextResponse>("get_owner_report_review_context", {
      report_name: reportName
    }),
  getExchangeRateForDate: (targetDate: string) =>
    callGet<{
      target_date: string;
      exchange_rate: { rate_date: string; rate: number; source: string } | null;
    }>("get_exchange_rate_for_date", { target_date: targetDate }),
  approveOwnerPaymentReport: (payload: {
    report_name: string;
    treasury_account?: string;
    payment_date?: string;
    payment_method?: string;
    currency?: "USD" | "VES";
    amount_original?: number | string;
    reference_number?: string;
    exchange_rate?: number | string;
    allocation_mode?: "FIFO" | "Manual";
    target_notice?: string;
    manual_allocations?: Array<{ notice: string; allocated_usd: number }>;
    unit_splits?: Array<{
      unit_id: string;
      amount_original: number;
      allocation_mode?: "FIFO" | "Manual";
      manual_allocations?: Array<{ notice: string; allocated_usd: number }>;
    }>;
    review_notes?: string;
  }) =>
    callPost<{ report: OwnerPaymentReportItem; payment: PaymentItem; payments?: PaymentItem[] }>(
      "approve_owner_payment_report",
      {
        ...payload,
        ...(payload.manual_allocations
          ? { manual_allocations: JSON.stringify(payload.manual_allocations) }
          : {}),
        ...(payload.unit_splits ? { unit_splits: JSON.stringify(payload.unit_splits) } : {})
      }
    ),
  rejectOwnerPaymentReport: (reportName: string, rejectionReason: string) =>
    callPost<OwnerPaymentReportItem>("reject_owner_payment_report", {
      report_name: reportName,
      rejection_reason: rejectionReason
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
  listPayrollConcepts: (onlyActive = 1) =>
    callGet<{ items: PayrollConceptItem[] }>("list_payroll_concepts", { only_active: onlyActive }),
  createPayrollConcept: (payload: Record<string, unknown>) =>
    callPost<PayrollConceptItem>("create_payroll_concept", payload),
  togglePayrollConceptActive: (conceptCode: string, isActive: boolean) =>
    callPost<{ concept_code: string; is_active: number }>("toggle_payroll_concept_active", {
      concept_code: conceptCode,
      is_active: isActive ? 1 : 0
    }),
  listWorkers: (status?: string) =>
    callGet<{ items: WorkerItem[] }>("list_workers", status ? { status } : undefined),
  getWorkerDetail: (workerCode: string) =>
    callGet<WorkerDetailResponse>("get_worker_detail", { worker_code: workerCode }),
  createWorker: (payload: Record<string, unknown>) =>
    callPost<WorkerItem>("create_worker", payload),
  updateWorker: (payload: Record<string, unknown>) =>
    callPost<WorkerItem>("update_worker", payload),
  updateWorkerSalary: (payload: Record<string, unknown>) =>
    callPost<Record<string, unknown>>("update_worker_salary", payload),
  listWorkerSalaryHistory: (workerCode: string) =>
    callGet<{ items: Array<Record<string, unknown>> }>("list_worker_salary_history", {
      worker_code: workerCode
    }),
  previewPayrollRun: (payload: Record<string, unknown>) =>
    callPost<PayrollRunPreviewResponse>("preview_payroll_run", payload),
  createPayrollRun: (payload: Record<string, unknown>) =>
    callPost<PayrollRunItem>("create_payroll_run", payload),
  getPayrollRunDetail: (payrollRunName: string) =>
    callGet<PayrollRunDetailResponse>("get_payroll_run_detail", {
      payroll_run_name: payrollRunName
    }),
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
  cancelPayrollDisbursement: (movementName: string) =>
    callPost<{ cancelled: boolean; name: string }>("cancel_payroll_disbursement", {
      movement_name: movementName
    }),
  downloadPayrollSlipPdf: async (slipName: string): Promise<void> => {
    const resp = await getErpClient().get<Blob>("/download_payroll_slip_pdf", {
      params: { slip_name: slipName },
      responseType: "blob"
    });
    const disposition = String(resp.headers["content-disposition"] || "");
    const match = disposition.match(/filename=([^;]+)/i);
    const filename = match ? match[1].replace(/["']/g, "").trim() : `recibo_nomina_${slipName}.pdf`;
    const url = window.URL.createObjectURL(resp.data);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.URL.revokeObjectURL(url);
  },
  getStatutoryObligationsSummary: (periodKey?: string) =>
    callGet<StatutoryObligationsResponse>(
      "get_statutory_obligations_summary",
      periodKey ? { period_key: periodKey } : undefined
    ),
  payStatutoryObligation: (payload: Record<string, unknown>) =>
    callPost<Record<string, unknown>>("pay_statutory_obligation", payload),
  listLaborLiabilityMovements: (workerCode?: string) =>
    callGet<{ items: LaborLiabilityMovementItem[] }>(
      "list_labor_liability_movements",
      workerCode ? { worker_code: workerCode } : undefined
    ),
  createLaborLiabilityMovement: (payload: Record<string, unknown>) =>
    callPost<LaborLiabilityMovementItem>("create_labor_liability_movement", payload),
  payLaborLiabilityMovement: (payload: {
    movement_name: string;
    treasury_account: string;
    movement_date?: string;
    reference_number?: string;
  }) => callPost<Record<string, unknown>>("pay_labor_liability_movement", payload),
  cancelLaborLiabilityMovement: (movementName: string) =>
    callPost<{ cancelled: boolean; name: string }>("cancel_labor_liability_movement", {
      movement_name: movementName
    }),
  previewBatchLaborProvision: (params: {
    movement_type: string;
    movement_date?: string;
    reference_period?: string;
    annual_interest_rate?: number;
  }) => callGet<BatchLaborProvisionResponse>("preview_batch_labor_provision", params),
  runBatchLaborProvision: (payload: {
    movement_type: string;
    movement_date?: string;
    reference_period?: string;
    annual_interest_rate?: number;
    notes?: string;
  }) => callPost<BatchLaborProvisionResponse>("run_batch_labor_provision", payload),
  previewWorkerSettlement: (
    workerCode: string,
    terminationDate?: string,
    terminationReason?: string
  ) =>
    callGet<WorkerSettlementPreviewResponse>("preview_worker_settlement", {
      worker_code: workerCode,
      ...(terminationDate ? { termination_date: terminationDate } : {}),
      ...(terminationReason ? { termination_reason: terminationReason } : {})
    }),
  settleWorkerLiquidation: (payload: Record<string, unknown>) =>
    callPost<LaborLiabilityMovementItem>("settle_worker_liquidation", payload),
  downloadLaborSettlementPdf: async (movementName: string): Promise<void> => {
    const resp = await getErpClient().get<Blob>("/download_labor_settlement_pdf", {
      params: { movement_name: movementName },
      responseType: "blob"
    });
    const disposition = String(resp.headers["content-disposition"] || "");
    const match = disposition.match(/filename=([^;]+)/i);
    const filename = match
      ? match[1].replace(/["']/g, "").trim()
      : `liquidacion_lottt_${movementName}.pdf`;
    const url = window.URL.createObjectURL(resp.data);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.URL.revokeObjectURL(url);
  },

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
  },

  // Contabilidad General ERPNext (Libro Mayor USD + Multi-Moneda VES)
  getAccountingStatus: () => callGet<AccountingStatusResponse>("get_accounting_status"),
  getAccountingReconciliationHealth: (asOfDate?: string) =>
    callGet<AccountingReconciliationHealthResponse>(
      "get_accounting_reconciliation_health",
      asOfDate ? { as_of_date: asOfDate } : undefined
    ),
  setAccountingLockDate: (lockDate: string) =>
    callPost<{ accounting_locked_until: string | null; warnings?: string[]; message: string }>(
      "set_accounting_lock_date",
      { lock_date: lockDate }
    ),
  listChartOfAccounts: (asOfDate?: string) =>
    callGet<{ company: string; as_of_date: string; items: ChartOfAccountItem[] }>(
      "list_chart_of_accounts",
      asOfDate ? { as_of_date: asOfDate } : undefined
    ),
  createAccountingAccount: (payload: {
    parent_account: string;
    account_name: string;
    account_currency?: "USD" | "VES";
    account_number?: string;
  }) => callPost<ChartOfAccountItem>("create_accounting_account", payload),
  toggleAccountingAccountDisabled: (accountName: string, disabled: boolean) =>
    callPost<{ name: string; disabled: number; message: string }>(
      "toggle_accounting_account_disabled",
      { account_name: accountName, disabled: disabled ? 1 : 0 }
    ),
  getAccountLedger: (account: string, fromDate?: string, toDate?: string) =>
    callGet<AccountLedgerResponse>("get_account_ledger", {
      account,
      ...(fromDate ? { from_date: fromDate } : {}),
      ...(toDate ? { to_date: toDate } : {})
    }),
  getTrialBalance: (fromDate?: string, toDate?: string) =>
    callGet<TrialBalanceResponse>("get_trial_balance", {
      ...(fromDate ? { from_date: fromDate } : {}),
      ...(toDate ? { to_date: toDate } : {})
    }),
  getBalanceSheet: (asOfDate?: string) =>
    callGet<BalanceSheetResponse>(
      "get_balance_sheet",
      asOfDate ? { as_of_date: asOfDate } : undefined
    ),
  getIncomeStatement: (fromDate?: string, toDate?: string) =>
    callGet<IncomeStatementResponse>("get_income_statement", {
      ...(fromDate ? { from_date: fromDate } : {}),
      ...(toDate ? { to_date: toDate } : {})
    }),
  listJournalEntries: (params?: {
    from_date?: string;
    to_date?: string;
    voucher_type?: string;
    search?: string;
    source_module?: string;
    include_cancelled?: number;
    limit?: number;
    offset?: number;
  }) =>
    callGet<{
      company: string;
      total_count: number;
      limit: number;
      offset: number;
      items: JournalEntrySummary[];
    }>("list_journal_entries", params),
  getJournalEntry: (entryName: string) =>
    callGet<JournalEntryDetail>("get_journal_entry", { entry_name: entryName }),
  createManualJournalEntry: (payload: {
    posting_date: string;
    user_remark: string;
    lines: Array<{
      account: string;
      debit: number;
      credit: number;
      debit_in_account_currency?: number;
      credit_in_account_currency?: number;
      user_remark?: string;
    }>;
    exchange_rate_ves_per_usd?: number;
    allow_controlled_accounts?: number;
  }) =>
    callPost<{
      name: string;
      posting_date: string;
      total_debit_usd: number;
      total_credit_usd: number;
      multi_currency: boolean;
      touched_controlled_accounts?: string[];
    }>("create_manual_journal_entry", payload),
  cancelJournalEntry: (entryName: string) =>
    callPost<{ cancelled: boolean; name: string }>("cancel_journal_entry", {
      entry_name: entryName
    }),
  previewVesRevaluation: (asOfDate?: string, exchangeRateVesPerUsd?: number) =>
    callGet<VesRevaluationPreviewResponse>("preview_ves_revaluation", {
      ...(asOfDate ? { as_of_date: asOfDate } : {}),
      ...(exchangeRateVesPerUsd ? { exchange_rate_ves_per_usd: exchangeRateVesPerUsd } : {})
    }),
  postVesRevaluation: (asOfDate?: string, exchangeRateVesPerUsd?: number) =>
    callPost<VesRevaluationPreviewResponse & { message: string }>("post_ves_revaluation", {
      ...(asOfDate ? { as_of_date: asOfDate } : {}),
      ...(exchangeRateVesPerUsd ? { exchange_rate_ves_per_usd: exchangeRateVesPerUsd } : {})
    }),
  previewFiscalYearClose: (fiscalYear: number) =>
    callGet<FiscalYearClosePreviewResponse>("preview_fiscal_year_close", {
      fiscal_year: fiscalYear
    }),
  postFiscalYearClose: (fiscalYear: number, lockPeriod = true) =>
    callPost<FiscalYearClosePreviewResponse>("post_fiscal_year_close", {
      fiscal_year: fiscalYear,
      lock_period: lockPeriod ? 1 : 0
    }),
  downloadAccountingReport: async (params: {
    report_type:
      | "financial_statements"
      | "trial_balance"
      | "balance_sheet"
      | "income_statement"
      | "journal_entries"
      | "account_ledger";
    file_format: "xlsx" | "csv";
    from_date?: string;
    to_date?: string;
    account?: string;
    search?: string;
    source_module?: string;
    include_cancelled?: number;
  }): Promise<void> => {
    const resp = await getErpClient().get<Blob>("/export_accounting_report", {
      params,
      responseType: "blob"
    });
    const disposition = String(resp.headers["content-disposition"] || "");
    const match = disposition.match(/filename=([^;]+)/i);
    const filename = match
      ? match[1].replace(/["']/g, "").trim()
      : `contabilidad_${params.report_type}.${params.file_format}`;
    const url = window.URL.createObjectURL(resp.data);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.URL.revokeObjectURL(url);
  },

  // Asistente de Inteligencia Artificial y Copiloto Lateral (solo managers)
  getAiStatus: () => callGet<AiStatusResponse>("get_ai_status"),
  getAiBillingSummary: (period_key?: string, limit = 30) =>
    callGet<AiBillingSummaryResponse>("get_ai_billing_summary", {
      ...(period_key ? { period_key } : {}),
      limit
    }),
  listAiBillingPeriods: () => callGet<{ items: AiBillingPeriodSnapshot[] }>("list_ai_billing_periods"),

  aiExtractExpenseInvoice: async (file: File): Promise<AiExpenseExtractionResponse> => {
    const formData = new FormData();
    formData.append("file", file);
    const { data } = await getErpClient().post<FrappeEnvelope<AiExpenseExtractionResponse>>(
      "/ai_extract_expense_invoice",
      formData,
      { headers: { "Content-Type": "multipart/form-data" }, timeout: 65000 }
    );
    return data.message;
  },

  aiExtractPaymentReceipt: async (file: File): Promise<AiPaymentReceiptExtractionResponse> => {
    const formData = new FormData();
    formData.append("file", file);
    const { data } = await getErpClient().post<FrappeEnvelope<AiPaymentReceiptExtractionResponse>>(
      "/ai_extract_payment_receipt",
      formData,
      { headers: { "Content-Type": "multipart/form-data" }, timeout: 65000 }
    );
    return data.message;
  },

  aiVerifyPaymentReport: async (
    reportName: string,
    force = false
  ): Promise<AiPaymentVerificationResult> => {
    const { data } = await getErpClient().post<FrappeEnvelope<AiPaymentVerificationResult>>(
      "/ai_verify_payment_report",
      { report_name: reportName, force: force ? 1 : 0 },
      { timeout: 65000 }
    );
    return data.message;
  },

  aiSuggestManualJournalEntry: async (payload: {
    instruction: string;
    posting_date?: string;
    file?: File | null;
  }): Promise<AiJournalSuggestionResponse> => {
    if (payload.file) {
      const formData = new FormData();
      formData.append("instruction", payload.instruction);
      if (payload.posting_date) formData.append("posting_date", payload.posting_date);
      formData.append("file", payload.file);
      const { data } = await getErpClient().post<FrappeEnvelope<AiJournalSuggestionResponse>>(
        "/ai_suggest_manual_journal_entry",
        formData,
        { headers: { "Content-Type": "multipart/form-data" }, timeout: 65000 }
      );
      return data.message;
    }
    const { data } = await getErpClient().post<FrappeEnvelope<AiJournalSuggestionResponse>>(
      "/ai_suggest_manual_journal_entry",
      {
        instruction: payload.instruction,
        ...(payload.posting_date ? { posting_date: payload.posting_date } : {})
      },
      { timeout: 65000 }
    );
    return data.message;
  },

  aiAnalyzeSettlement: async (params: {
    period_key: string;
    exchange_rate_usd_ves?: number;
    reserve_fund_percent?: number;
  }): Promise<AiSettlementAnalysisResponse> => {
    const { data } = await getErpClient().post<FrappeEnvelope<AiSettlementAnalysisResponse>>(
      "/ai_analyze_settlement",
      params,
      { timeout: 65000 }
    );
    return data.message;
  },

  aiSummarizeAssemblyReport: async (params?: {
    period_key?: string;
    as_of_date?: string;
    hide_individual_salaries?: number;
  }): Promise<AiAssemblySummaryResponse> => {
    const { data } = await getErpClient().post<FrappeEnvelope<AiAssemblySummaryResponse>>(
      "/ai_summarize_assembly_report",
      params || {},
      { timeout: 65000 }
    );
    return data.message;
  },

  aiDraftDelinquencyMessage: async (params: {
    unit_code: string;
    channel: "whatsapp" | "email";
    tone: "cordial" | "formal" | "firme";
    custom_notes?: string;
  }): Promise<AiMessageDraftResponse> => {
    const { data } = await getErpClient().post<FrappeEnvelope<AiMessageDraftResponse>>(
      "/ai_draft_delinquency_message",
      params,
      { timeout: 65000 }
    );
    return data.message;
  },

  aiDraftAnnouncement: async (params: {
    topic: string;
    details?: string;
    channel: "whatsapp" | "email";
    tone: "informativo" | "urgente" | "formal" | "cordial";
    event_date?: string;
  }): Promise<AiMessageDraftResponse> => {
    const { data } = await getErpClient().post<FrappeEnvelope<AiMessageDraftResponse>>(
      "/ai_draft_announcement",
      params,
      { timeout: 65000 }
    );
    return data.message;
  },

  aiCopilotChat: async (params: {
    messages: Array<{ role: "user" | "assistant"; content: string }>;
    current_route: string;
    period_key?: string;
    file?: File | null;
    signal?: AbortSignal;
  }): Promise<AiCopilotChatResponse> => {
    if (params.file) {
      const formData = new FormData();
      formData.append("messages", JSON.stringify(params.messages));
      formData.append("current_route", params.current_route);
      if (params.period_key) formData.append("period_key", params.period_key);
      formData.append("file", params.file);
      const { data } = await getErpClient().post<FrappeEnvelope<AiCopilotChatResponse>>(
        "/ai_copilot_chat",
        formData,
        {
          headers: { "Content-Type": "multipart/form-data" },
          timeout: 90000,
          signal: params.signal
        }
      );
      return data.message;
    }
    const { data } = await getErpClient().post<FrappeEnvelope<AiCopilotChatResponse>>(
      "/ai_copilot_chat",
      {
        messages: params.messages,
        current_route: params.current_route,
        ...(params.period_key ? { period_key: params.period_key } : {})
      },
      { timeout: 90000, signal: params.signal }
    );
    return data.message;
  }
};
