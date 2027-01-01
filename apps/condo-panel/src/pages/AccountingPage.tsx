import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Checkbox,
  Chip,
  CircularProgress,
  Collapse,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  FormControlLabel,
  IconButton,
  Link,
  MenuItem,
  Paper,
  Stack,
  Switch,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tabs,
  TextField,
  Tooltip,
  Typography
} from "@mui/material";
import AddIcon from "@mui/icons-material/Add";
import AttachFileIcon from "@mui/icons-material/AttachFile";
import AutoAwesomeIcon from "@mui/icons-material/AutoAwesome";
import BlockIcon from "@mui/icons-material/Block";
import CancelIcon from "@mui/icons-material/Cancel";
import CheckCircleOutlineIcon from "@mui/icons-material/CheckCircleOutline";
import CurrencyExchangeIcon from "@mui/icons-material/CurrencyExchange";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import DownloadIcon from "@mui/icons-material/Download";
import EventAvailableIcon from "@mui/icons-material/EventAvailable";
import ExpandLessIcon from "@mui/icons-material/ExpandLess";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import LockIcon from "@mui/icons-material/Lock";
import LockOpenIcon from "@mui/icons-material/LockOpen";
import MenuBookIcon from "@mui/icons-material/MenuBook";
import RefreshIcon from "@mui/icons-material/Refresh";
import VisibilityIcon from "@mui/icons-material/Visibility";
import { condoApi } from "../api/condoApi";
import { AccountLedgerDialog } from "../components/AccountLedgerDialog";
import { FiscalYearCloseDialog } from "../components/FiscalYearCloseDialog";
import { useNotify } from "../components/NotificationContext";
import { useCondo } from "../context/CondoContext";
import type {
  AccountingReconciliationHealthResponse,
  AccountingStatusResponse,
  AiJournalSuggestionResponse,
  BalanceSheetResponse,
  ChartOfAccountItem,
  IncomeStatementResponse,
  JournalEntryDetail,
  JournalEntrySummary,
  TrialBalanceResponse,
  VesRevaluationPreviewResponse
} from "../types/condo";
import { formatMoney, todayIso } from "../utils/formatters";

interface ManualLineDraft {
  account: string;
  debit: string;
  credit: string;
  nativeDebitVes: string;
  nativeCreditVes: string;
  user_remark: string;
}

const EMPTY_MANUAL_LINES = (): ManualLineDraft[] => [
  { account: "", debit: "", credit: "", nativeDebitVes: "", nativeCreditVes: "", user_remark: "" },
  { account: "", debit: "", credit: "", nativeDebitVes: "", nativeCreditVes: "", user_remark: "" }
];

const JE_PAGE_SIZE = 50;

const SOURCE_MODULE_OPTIONS = [
  { value: "", label: "Todos los orígenes" },
  { value: "Manual", label: "Asientos Manuales" },
  { value: "Condominium Expense", label: "Gastos y Proveedores" },
  { value: "Monthly Settlement", label: "Cierres Mensuales" },
  { value: "Condominium Payment", label: "Cobranzas" },
  { value: "Treasury Movement", label: "Tesorería / Bancos" },
  { value: "Condominium Payroll Run", label: "Provisiones Nómina" },
  { value: "Labor Liability Movement", label: "Pasivo Laboral LOTTT" },
  { value: "Opening Balance Batch", label: "Saldos Iniciales" },
  { value: "Exchange Gain Or Loss", label: "Revaluación VES (NIC 21)" },
  { value: "Closing Entry", label: "Cierre Fiscal" }
];

function startOfYearIso(): string {
  return `${todayIso().slice(0, 4)}-01-01`;
}

export function AccountingPage() {
  const { notify } = useNotify();
  const { context, aiStatus, dataRefreshTick, refreshAiStatus } = useCondo();
  const bcvRate = context?.latest_exchange_rate?.rate ?? 0;

  const [tab, setTab] = useState(0);
  const [fromDate, setFromDate] = useState(startOfYearIso());
  const [toDate, setToDate] = useState(todayIso());
  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState(false);

  const [status, setStatus] = useState<AccountingStatusResponse | null>(null);
  const [health, setHealth] = useState<AccountingReconciliationHealthResponse | null>(null);
  const [healthExpanded, setHealthExpanded] = useState(false);
  const [trialBalance, setTrialBalance] = useState<TrialBalanceResponse | null>(null);
  const [balanceSheet, setBalanceSheet] = useState<BalanceSheetResponse | null>(null);
  const [incomeStmt, setIncomeStmt] = useState<IncomeStatementResponse | null>(null);
  const [accounts, setAccounts] = useState<ChartOfAccountItem[]>([]);

  // Libro Diario: filtros y paginación
  const [entries, setEntries] = useState<JournalEntrySummary[]>([]);
  const [entriesTotal, setEntriesTotal] = useState(0);
  const [jeSearch, setJeSearch] = useState("");
  const [jeSourceModule, setJeSourceModule] = useState("");
  const [jeIncludeCancelled, setJeIncludeCancelled] = useState(true);
  const [jePage, setJePage] = useState(0);
  const [jeLoading, setJeLoading] = useState(false);

  // Detalle de asiento y Mayor Analítico
  const [detailEntry, setDetailEntry] = useState<JournalEntryDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [ledgerAccount, setLedgerAccount] = useState<string | null>(null);

  // Modal Asiento Manual
  const [manualOpen, setManualOpen] = useState(false);
  const [manualDate, setManualDate] = useState(todayIso());
  const [manualRemark, setManualRemark] = useState("");
  const [manualRate, setManualRate] = useState("");
  const [manualLines, setManualLines] = useState<ManualLineDraft[]>(EMPTY_MANUAL_LINES);
  const [allowControlled, setAllowControlled] = useState(false);
  const [manualSubmitting, setManualSubmitting] = useState(false);

  // Asistente IA para Asientos Manuales
  const [aiInstruction, setAiInstruction] = useState("");
  const [aiSupportFile, setAiSupportFile] = useState<File | null>(null);
  const [aiSuggesting, setAiSuggesting] = useState(false);
  const [aiSuggestion, setAiSuggestion] = useState<AiJournalSuggestionResponse | null>(null);

  // Modal Revaluación VES (NIC 21) y Cierre Fiscal
  const [revalOpen, setRevalOpen] = useState(false);
  const [revalDate, setRevalDate] = useState(todayIso());
  const [revalRate, setRevalRate] = useState("");
  const [revalPreview, setRevalPreview] = useState<VesRevaluationPreviewResponse | null>(null);
  const [revalLoading, setRevalLoading] = useState(false);
  const [fiscalCloseOpen, setFiscalCloseOpen] = useState(false);

  // Gestión de Plan de Cuentas (nueva subcuenta)
  const [newAccOpen, setNewAccOpen] = useState(false);
  const [newAccParent, setNewAccParent] = useState("");
  const [newAccName, setNewAccName] = useState("");
  const [newAccCurrency, setNewAccCurrency] = useState<"USD" | "VES">("USD");
  const [newAccNumber, setNewAccNumber] = useState("");
  const [newAccSaving, setNewAccSaving] = useState(false);

  // Bloqueo de Período
  const [lockInput, setLockInput] = useState("");
  const [lockSaving, setLockSaving] = useState(false);
  const [lockWarnings, setLockWarnings] = useState<string[]>([]);

  const loadJournalEntries = useCallback(
    async (pageIndex = jePage) => {
      setJeLoading(true);
      try {
        const res = await condoApi.listJournalEntries({
          from_date: fromDate,
          to_date: toDate,
          ...(jeSearch.trim() ? { search: jeSearch.trim() } : {}),
          ...(jeSourceModule ? { source_module: jeSourceModule } : {}),
          include_cancelled: jeIncludeCancelled ? 1 : 0,
          limit: JE_PAGE_SIZE,
          offset: pageIndex * JE_PAGE_SIZE
        });
        setEntries(res.items);
        setEntriesTotal(res.total_count ?? res.items.length);
      } finally {
        setJeLoading(false);
      }
    },
    [fromDate, toDate, jeSearch, jeSourceModule, jeIncludeCancelled, jePage]
  );

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [st, hl, tb, bs, isRes, coaRes] = await Promise.all([
        condoApi.getAccountingStatus(),
        condoApi.getAccountingReconciliationHealth(toDate),
        condoApi.getTrialBalance(fromDate, toDate),
        condoApi.getBalanceSheet(toDate),
        condoApi.getIncomeStatement(fromDate, toDate),
        condoApi.listChartOfAccounts(toDate)
      ]);
      setStatus(st);
      setHealth(hl);
      setLockInput(st.accounting_locked_until || "");
      setTrialBalance(tb);
      setBalanceSheet(bs);
      setIncomeStmt(isRes);
      setAccounts(coaRes.items);
    } finally {
      setLoading(false);
    }
  }, [fromDate, toDate]);

  useEffect(() => {
    void loadAll();
  }, [loadAll, dataRefreshTick]);

  useEffect(() => {
    void loadJournalEntries(jePage);
  }, [loadJournalEntries, jePage, dataRefreshTick]);

  const accountsByName = useMemo(() => {
    const map = new Map<string, ChartOfAccountItem>();
    for (const a of accounts) map.set(a.name, a);
    return map;
  }, [accounts]);

  const leafAccounts = useMemo(
    () => accounts.filter((a) => !a.is_group && !a.disabled),
    [accounts]
  );

  const groupAccounts = useMemo(() => accounts.filter((a) => Boolean(a.is_group)), [accounts]);

  const manualEffectiveRate = Number(manualRate) > 0 ? Number(manualRate) : bcvRate;

  const touchedControlledAccounts = useMemo(() => {
    const found: Array<{ name: string; label: string }> = [];
    const seen = new Set<string>();
    for (const line of manualLines) {
      if (!line.account || seen.has(line.account)) continue;
      const acc = accountsByName.get(line.account);
      if (acc?.is_controlled) {
        seen.add(line.account);
        found.push({
          name: `${acc.account_number ? `${acc.account_number} · ` : ""}${acc.account_name}`,
          label: acc.controlled_by || "Módulo operativo"
        });
      }
    }
    return found;
  }, [manualLines, accountsByName]);

  const manualTotals = useMemo(() => {
    const debit = manualLines.reduce((acc, l) => acc + (Number(l.debit) || 0), 0);
    const credit = manualLines.reduce((acc, l) => acc + (Number(l.credit) || 0), 0);
    const diff = Math.round((debit - credit) * 100) / 100;
    return { debit, credit, diff, balanced: debit > 0 && Math.abs(diff) < 0.005 };
  }, [manualLines]);

  const handleSuggestManualJeWithAi = async () => {
    if (aiInstruction.trim().length < 5 && !aiSupportFile) {
      notify("Describe la operación contable o adjunta un soporte para que la IA proponga el asiento.", "warning");
      return;
    }
    setAiSuggesting(true);
    try {
      const res = await condoApi.aiSuggestManualJournalEntry({
        instruction: aiInstruction.trim(),
        posting_date: manualDate,
        file: aiSupportFile
      });
      setAiSuggestion(res);
      void refreshAiStatus();
    } finally {
      setAiSuggesting(false);
    }
  };

  const handleApplyAiJournalSuggestion = () => {
    if (!aiSuggestion) return;
    setManualDate(aiSuggestion.posting_date || manualDate);
    setManualRemark(aiSuggestion.user_remark || "");
    setAllowControlled(false);
    setManualLines(
      aiSuggestion.lines.map((l) => ({
        account: l.account,
        debit: l.debit > 0 ? String(l.debit) : "",
        credit: l.credit > 0 ? String(l.credit) : "",
        nativeDebitVes: "",
        nativeCreditVes: "",
        user_remark: l.user_remark || ""
      }))
    );
    notify("Asiento sugerido aplicado al formulario. Revisa y confirma para contabilizar.", "info");
  };

  const handleViewEntry = async (name: string) => {
    setDetailLoading(true);
    try {
      const res = await condoApi.getJournalEntry(name);
      setDetailEntry(res);
    } finally {
      setDetailLoading(false);
    }
  };

  const handleCancelEntry = async (name: string) => {
    if (!window.confirm(`¿Revertir el asiento contable ${name}?`)) return;
    await condoApi.cancelJournalEntry(name);
    notify(`Asiento ${name} revertido en ERPNext.`, "info");
    await Promise.all([loadAll(), loadJournalEntries(jePage)]);
  };

  const handleOpenManual = () => {
    setManualDate(todayIso());
    setManualRemark("");
    setManualRate("");
    setAllowControlled(false);
    setManualLines(EMPTY_MANUAL_LINES());
    setManualOpen(true);
  };

  const handleNativeVesChange = (
    idx: number,
    side: "debit" | "credit",
    vesValue: string
  ) => {
    setManualLines((prev) =>
      prev.map((row, i) => {
        if (i !== idx) return row;
        const vesNum = Number(vesValue);
        const computedUsd =
          vesValue && Number.isFinite(vesNum) && vesNum > 0 && manualEffectiveRate > 0
            ? (vesNum / manualEffectiveRate).toFixed(2)
            : "";
        if (side === "debit") {
          return {
            ...row,
            nativeDebitVes: vesValue,
            nativeCreditVes: vesValue ? "" : row.nativeCreditVes,
            debit: computedUsd || row.debit,
            credit: vesValue ? "" : row.credit
          };
        }
        return {
          ...row,
          nativeCreditVes: vesValue,
          nativeDebitVes: vesValue ? "" : row.nativeDebitVes,
          credit: computedUsd || row.credit,
          debit: vesValue ? "" : row.debit
        };
      })
    );
  };

  const handleSubmitManual = async () => {
    if (!manualRemark.trim()) {
      notify("Ingresa una descripción para el asiento manual.", "warning");
      return;
    }
    if (!manualTotals.balanced) {
      notify("El asiento debe estar cuadrado (Total Debe = Total Haber > 0).", "warning");
      return;
    }
    if (touchedControlledAccounts.length > 0 && !allowControlled) {
      notify(
        "Marca la confirmación explícita antes de contabilizar un asiento manual sobre cuentas controladas.",
        "warning"
      );
      return;
    }
    setManualSubmitting(true);
    try {
      const res = await condoApi.createManualJournalEntry({
        posting_date: manualDate,
        user_remark: manualRemark.trim(),
        lines: manualLines.map((l) => ({
          account: l.account,
          debit: Number(l.debit) || 0,
          credit: Number(l.credit) || 0,
          ...(Number(l.nativeDebitVes) > 0
            ? { debit_in_account_currency: Number(l.nativeDebitVes) }
            : {}),
          ...(Number(l.nativeCreditVes) > 0
            ? { credit_in_account_currency: Number(l.nativeCreditVes) }
            : {}),
          user_remark: l.user_remark.trim()
        })),
        ...(manualRate ? { exchange_rate_ves_per_usd: Number(manualRate) } : {}),
        ...(allowControlled ? { allow_controlled_accounts: 1 } : {})
      });
      notify(`Asiento manual ${res.name} contabilizado (${formatMoney(res.total_debit_usd)}).`, "success");
      setManualOpen(false);
      await Promise.all([loadAll(), loadJournalEntries(0)]);
      setJePage(0);
    } finally {
      setManualSubmitting(false);
    }
  };

  const handleOpenReval = async () => {
    setRevalDate(toDate);
    setRevalRate(bcvRate > 0 ? String(bcvRate) : "");
    setRevalPreview(null);
    setRevalOpen(true);
  };

  const handlePreviewReval = async () => {
    setRevalLoading(true);
    try {
      const res = await condoApi.previewVesRevaluation(
        revalDate,
        revalRate ? Number(revalRate) : undefined
      );
      setRevalPreview(res);
    } finally {
      setRevalLoading(false);
    }
  };

  const handlePostReval = async () => {
    setRevalLoading(true);
    try {
      const res = await condoApi.postVesRevaluation(
        revalDate,
        revalRate ? Number(revalRate) : undefined
      );
      notify(res.message, res.journal_entry ? "success" : "info");
      setRevalOpen(false);
      await Promise.all([loadAll(), loadJournalEntries(0)]);
    } finally {
      setRevalLoading(false);
    }
  };

  const handleSaveLockDate = async (newDate: string) => {
    setLockSaving(true);
    try {
      const res = await condoApi.setAccountingLockDate(newDate);
      setLockWarnings(res.warnings || []);
      notify(res.message, res.warnings && res.warnings.length > 0 ? "warning" : "success");
      await loadAll();
    } finally {
      setLockSaving(false);
    }
  };

  const handleExportStatements = async (
    reportType: "financial_statements" | "trial_balance" | "balance_sheet" | "income_statement" | "journal_entries",
    fmt: "xlsx" | "csv"
  ) => {
    setExporting(true);
    try {
      await condoApi.downloadAccountingReport({
        report_type: reportType,
        file_format: fmt,
        from_date: fromDate,
        to_date: toDate,
        ...(reportType === "journal_entries"
          ? {
              ...(jeSearch.trim() ? { search: jeSearch.trim() } : {}),
              ...(jeSourceModule ? { source_module: jeSourceModule } : {}),
              include_cancelled: jeIncludeCancelled ? 1 : 0
            }
          : {})
      });
    } finally {
      setExporting(false);
    }
  };

  const handleCreateAccount = async () => {
    if (!newAccParent || newAccName.trim().length < 2) {
      notify("Selecciona una cuenta grupo padre e ingresa el nombre de la nueva subcuenta.", "warning");
      return;
    }
    setNewAccSaving(true);
    try {
      const created = await condoApi.createAccountingAccount({
        parent_account: newAccParent,
        account_name: newAccName.trim(),
        account_currency: newAccCurrency,
        ...(newAccNumber.trim() ? { account_number: newAccNumber.trim() } : {})
      });
      notify(`Subcuenta ${created.account_number} · ${created.account_name} creada.`, "success");
      setNewAccOpen(false);
      setNewAccName("");
      setNewAccNumber("");
      await loadAll();
    } finally {
      setNewAccSaving(false);
    }
  };

  const handleToggleAccountDisabled = async (acc: ChartOfAccountItem) => {
    const nextDisabled = !acc.disabled;
    const actionLabel = nextDisabled ? "desactivar" : "reactivar";
    if (!window.confirm(`¿Deseas ${actionLabel} la cuenta ${acc.account_number} · ${acc.account_name}?`)) {
      return;
    }
    const res = await condoApi.toggleAccountingAccountDisabled(acc.name, nextDisabled);
    notify(res.message, "info");
    await loadAll();
  };

  const totalJePages = Math.max(1, Math.ceil(entriesTotal / JE_PAGE_SIZE));

  return (
    <Stack spacing={3}>
      <Stack
        direction={{ xs: "column", md: "row" }}
        justifyContent="space-between"
        alignItems={{ xs: "flex-start", md: "center" }}
        spacing={2}
      >
        <Box>
          <Typography variant="h5" fontWeight={700}>
            Contabilidad General (ERPNext · USD / Multi-Moneda VES)
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            Libro Mayor de partida doble bajo Devengo LPH (VEN-NIF), diferencial cambiario NIC 21,
            Mayor Analítico y control de cierre fiscal.
          </Typography>
        </Box>
        <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
          <Button
            variant="outlined"
            startIcon={<DownloadIcon />}
            disabled={exporting}
            onClick={() => void handleExportStatements("financial_statements", "xlsx")}
          >
            Exportar Estados (XLSX)
          </Button>
          <Button
            variant="outlined"
            startIcon={<EventAvailableIcon />}
            onClick={() => setFiscalCloseOpen(true)}
          >
            Cierre Fiscal
          </Button>
          <Button
            variant="outlined"
            startIcon={<CurrencyExchangeIcon />}
            onClick={() => void handleOpenReval()}
          >
            Revaluar VES
          </Button>
          <Button variant="contained" startIcon={<AddIcon />} onClick={handleOpenManual}>
            Nuevo Asiento Manual
          </Button>
        </Stack>
      </Stack>

      {/* Banner / Panel de Conciliación Operativo vs. Libro Mayor */}
      {health && (
        <Paper
          variant="outlined"
          sx={{
            p: 1.75,
            borderColor: health.all_reconciled ? "#B7DFD4" : "#F5C28B",
            bgcolor: health.all_reconciled ? "#F4FAF8" : "#FFFBF4"
          }}
        >
          <Stack spacing={1.5}>
            <Stack
              direction={{ xs: "column", sm: "row" }}
              justifyContent="space-between"
              alignItems={{ xs: "flex-start", sm: "center" }}
              spacing={1}
            >
              <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
                <Chip
                  size="small"
                  color={health.all_reconciled ? "success" : "warning"}
                  icon={health.all_reconciled ? <CheckCircleOutlineIcon /> : undefined}
                  label={
                    health.all_reconciled
                      ? "Submayores Operativos Conciliados con Libro Mayor (6/6)"
                      : `${health.discrepancy_count} discrepancia(s) entre Operación y Libro Mayor`
                  }
                />
                {Math.abs(health.ves_revaluation_pending_usd) >= 0.01 && (
                  <Chip
                    size="small"
                    color="info"
                    variant="outlined"
                    label={`Revaluación VES pendiente: ${formatMoney(health.ves_revaluation_pending_usd)}`}
                    onClick={() => void handleOpenReval()}
                  />
                )}
              </Stack>
              <Button
                size="small"
                endIcon={healthExpanded ? <ExpandLessIcon /> : <ExpandMoreIcon />}
                onClick={() => setHealthExpanded((prev) => !prev)}
              >
                {healthExpanded ? "Ocultar detalle" : "Ver conciliación Operativo vs. GL"}
              </Button>
            </Stack>

            <Collapse in={healthExpanded}>
              <TableContainer sx={{ bgcolor: "#FFFFFF", border: "1px solid #E1E8EC", borderRadius: 1 }}>
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      <TableCell>Submayor / Control</TableCell>
                      <TableCell align="right">Saldo Operativo</TableCell>
                      <TableCell align="right">Saldo Libro Mayor (GL)</TableCell>
                      <TableCell align="right">Diferencia</TableCell>
                      <TableCell>Estado</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {health.checks.map((c) => (
                      <TableRow key={c.key}>
                        <TableCell sx={{ fontWeight: 600 }}>{c.label}</TableCell>
                        <TableCell align="right">
                          {formatMoney(c.operational_balance, c.currency)}
                        </TableCell>
                        <TableCell align="right">
                          {formatMoney(c.gl_balance, c.currency)}
                        </TableCell>
                        <TableCell
                          align="right"
                          sx={{
                            fontWeight: 700,
                            color: c.is_reconciled ? "success.main" : "error.main"
                          }}
                        >
                          {formatMoney(c.difference, c.currency)}
                        </TableCell>
                        <TableCell>
                          <Chip
                            size="small"
                            label={c.is_reconciled ? "Cuadrado" : "Revisar"}
                            color={c.is_reconciled ? "success" : "error"}
                            variant="outlined"
                          />
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableContainer>
            </Collapse>
          </Stack>
        </Paper>
      )}

      <Paper variant="outlined" sx={{ p: 2, borderColor: "#E1E8EC" }}>
        <Stack
          direction={{ xs: "column", md: "row" }}
          spacing={2}
          alignItems={{ xs: "stretch", md: "center" }}
          justifyContent="space-between"
        >
          <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap alignItems="center">
            {status && (
              <>
                <Chip size="small" color="primary" label={`Compañía: ${status.company} (${status.default_currency})`} />
                <Chip size="small" variant="outlined" label={`${status.accounts_count} cuentas`} />
                <Chip size="small" variant="outlined" label={`${status.journal_entries_count} asientos`} />
                {status.accounting_locked_until && (
                  <Chip
                    size="small"
                    color="warning"
                    icon={<LockIcon />}
                    label={`Cerrado hasta ${status.accounting_locked_until}`}
                  />
                )}
              </>
            )}
          </Stack>
          <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} alignItems="center">
            <TextField
              size="small"
              label="Desde"
              type="date"
              value={fromDate}
              onChange={(e) => {
                setFromDate(e.target.value);
                setJePage(0);
              }}
              InputLabelProps={{ shrink: true }}
            />
            <TextField
              size="small"
              label="Hasta / Corte"
              type="date"
              value={toDate}
              onChange={(e) => {
                setToDate(e.target.value);
                setJePage(0);
              }}
              InputLabelProps={{ shrink: true }}
            />
            <Button
              size="small"
              variant="outlined"
              startIcon={loading ? <CircularProgress size={16} /> : <RefreshIcon />}
              disabled={loading}
              onClick={() => void Promise.all([loadAll(), loadJournalEntries(jePage)])}
            >
              Actualizar
            </Button>
          </Stack>
        </Stack>
      </Paper>

      <Paper variant="outlined" sx={{ borderColor: "#E1E8EC" }}>
        <Tabs
          value={tab}
          onChange={(_, v: number) => setTab(v)}
          variant="scrollable"
          scrollButtons="auto"
          sx={{ borderBottom: "1px solid #E1E8EC", px: 2 }}
        >
          <Tab label="Balance de Comprobación" />
          <Tab label="Balance General" />
          <Tab label="Estado de Resultados" />
          <Tab label={`Libro Diario (${entriesTotal})`} />
          <Tab label="Plan de Cuentas y Cierre" />
        </Tabs>

        {/* Tab 0: Balance de Comprobación */}
        {tab === 0 && trialBalance && (
          <Box sx={{ p: 2 }}>
            <Stack
              direction={{ xs: "column", sm: "row" }}
              justifyContent="space-between"
              alignItems={{ xs: "flex-start", sm: "center" }}
              spacing={1}
              sx={{ mb: 1.5 }}
            >
              <Typography variant="subtitle2" color="text.secondary">
                Período {trialBalance.from_date} a {trialBalance.to_date} (Moneda Funcional USD · clic en una cuenta para ver su Mayor Analítico)
              </Typography>
              <Stack direction="row" spacing={1} alignItems="center">
                <Chip
                  size="small"
                  color={trialBalance.totals.is_balanced ? "success" : "error"}
                  label={
                    trialBalance.totals.is_balanced
                      ? "Cuadrado (Debe = Haber)"
                      : "Descuadrado"
                  }
                />
                <Button
                  size="small"
                  variant="text"
                  startIcon={<DownloadIcon />}
                  disabled={exporting}
                  onClick={() => void handleExportStatements("trial_balance", "csv")}
                >
                  CSV
                </Button>
              </Stack>
            </Stack>
            <TableContainer>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Cuenta</TableCell>
                    <TableCell>Moneda</TableCell>
                    <TableCell align="right">Debe Período (USD)</TableCell>
                    <TableCell align="right">Haber Período (USD)</TableCell>
                    <TableCell align="right">Saldo Deudor (USD)</TableCell>
                    <TableCell align="right">Saldo Acreedor (USD)</TableCell>
                    <TableCell align="right">Saldo Nativo VES</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {trialBalance.rows.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={7}>Sin movimientos contables en el período.</TableCell>
                    </TableRow>
                  ) : (
                    <>
                      {trialBalance.rows.map((r) => (
                        <TableRow key={r.account} hover>
                          <TableCell>
                            <Link
                              component="button"
                              underline="hover"
                              textAlign="left"
                              onClick={() => setLedgerAccount(r.account)}
                              sx={{ fontWeight: 600 }}
                            >
                              {r.account_number ? `${r.account_number} · ` : ""}
                              {r.account_name}
                            </Link>
                          </TableCell>
                          <TableCell>
                            <Chip
                              size="small"
                              label={r.account_currency}
                              color={r.account_currency === "VES" ? "secondary" : "default"}
                              variant="outlined"
                            />
                          </TableCell>
                          <TableCell align="right">{formatMoney(r.period_debit_usd)}</TableCell>
                          <TableCell align="right">{formatMoney(r.period_credit_usd)}</TableCell>
                          <TableCell align="right">{formatMoney(r.closing_debit_usd)}</TableCell>
                          <TableCell align="right">{formatMoney(r.closing_credit_usd)}</TableCell>
                          <TableCell align="right">
                            {r.account_currency === "VES"
                              ? formatMoney(r.balance_account_currency, "VES")
                              : "—"}
                          </TableCell>
                        </TableRow>
                      ))}
                      <TableRow sx={{ bgcolor: "#F4F7F9" }}>
                        <TableCell colSpan={2} sx={{ fontWeight: 700 }}>
                          TOTALES
                        </TableCell>
                        <TableCell align="right" sx={{ fontWeight: 700 }}>
                          {formatMoney(trialBalance.totals.period_debit_usd)}
                        </TableCell>
                        <TableCell align="right" sx={{ fontWeight: 700 }}>
                          {formatMoney(trialBalance.totals.period_credit_usd)}
                        </TableCell>
                        <TableCell align="right" sx={{ fontWeight: 700 }}>
                          {formatMoney(trialBalance.totals.closing_debit_usd)}
                        </TableCell>
                        <TableCell align="right" sx={{ fontWeight: 700 }}>
                          {formatMoney(trialBalance.totals.closing_credit_usd)}
                        </TableCell>
                        <TableCell />
                      </TableRow>
                    </>
                  )}
                </TableBody>
              </Table>
            </TableContainer>
          </Box>
        )}

        {/* Tab 1: Balance General */}
        {tab === 1 && balanceSheet && (
          <Box sx={{ p: 2.5 }}>
            <Stack spacing={2.5}>
              <Stack
                direction={{ xs: "column", sm: "row" }}
                spacing={1.5}
                justifyContent="space-between"
                alignItems={{ xs: "stretch", sm: "center" }}
              >
                <Alert
                  severity={balanceSheet.totals.is_balanced ? "success" : "error"}
                  variant="outlined"
                  sx={{ flex: 1 }}
                >
                  Corte al <strong>{balanceSheet.as_of_date}</strong> · Total Activo:{" "}
                  <strong>{formatMoney(balanceSheet.totals.assets_usd)}</strong> = Pasivo (
                  <strong>{formatMoney(balanceSheet.totals.liabilities_usd)}</strong>) + Patrimonio y
                  Fondos (<strong>{formatMoney(balanceSheet.totals.equity_usd)}</strong>)
                </Alert>
                <Button
                  size="small"
                  variant="outlined"
                  startIcon={<DownloadIcon />}
                  disabled={exporting}
                  onClick={() => void handleExportStatements("balance_sheet", "csv")}
                >
                  CSV
                </Button>
              </Stack>

              <Stack direction={{ xs: "column", md: "row" }} spacing={3} alignItems="flex-start">
                <Box sx={{ flex: 1, width: "100%" }}>
                  <Typography variant="subtitle1" fontWeight={700} sx={{ mb: 1 }}>
                    Activos
                  </Typography>
                  <Table size="small">
                    <TableBody>
                      {balanceSheet.assets.length === 0 ? (
                        <TableRow>
                          <TableCell>Sin saldos de activo.</TableCell>
                        </TableRow>
                      ) : (
                        balanceSheet.assets.map((a) => (
                          <TableRow key={a.account} hover>
                            <TableCell>
                              <Link
                                component="button"
                                underline="hover"
                                textAlign="left"
                                onClick={() => setLedgerAccount(a.account)}
                              >
                                {a.account_number ? `${a.account_number} · ` : ""}
                                {a.account_name}
                              </Link>
                              {a.account_currency === "VES" && (
                                <Typography variant="caption" color="text.secondary" display="block">
                                  Saldo nativo: {formatMoney(a.balance_account_currency, "VES")}
                                </Typography>
                              )}
                            </TableCell>
                            <TableCell align="right" sx={{ fontWeight: 600 }}>
                              {formatMoney(a.balance_usd)}
                            </TableCell>
                          </TableRow>
                        ))
                      )}
                      <TableRow sx={{ bgcolor: "#F4F7F9" }}>
                        <TableCell sx={{ fontWeight: 700 }}>TOTAL ACTIVO</TableCell>
                        <TableCell align="right" sx={{ fontWeight: 700 }}>
                          {formatMoney(balanceSheet.totals.assets_usd)}
                        </TableCell>
                      </TableRow>
                    </TableBody>
                  </Table>
                </Box>

                <Box sx={{ flex: 1, width: "100%" }}>
                  <Typography variant="subtitle1" fontWeight={700} sx={{ mb: 1 }}>
                    Pasivos
                  </Typography>
                  <Table size="small" sx={{ mb: 2.5 }}>
                    <TableBody>
                      {balanceSheet.liabilities.length === 0 ? (
                        <TableRow>
                          <TableCell>Sin saldos de pasivo.</TableCell>
                        </TableRow>
                      ) : (
                        balanceSheet.liabilities.map((l) => (
                          <TableRow key={l.account} hover>
                            <TableCell>
                              <Link
                                component="button"
                                underline="hover"
                                textAlign="left"
                                onClick={() => setLedgerAccount(l.account)}
                              >
                                {l.account_number ? `${l.account_number} · ` : ""}
                                {l.account_name}
                              </Link>
                            </TableCell>
                            <TableCell align="right" sx={{ fontWeight: 600 }}>
                              {formatMoney(l.balance_usd)}
                            </TableCell>
                          </TableRow>
                        ))
                      )}
                      <TableRow sx={{ bgcolor: "#F4F7F9" }}>
                        <TableCell sx={{ fontWeight: 700 }}>TOTAL PASIVO</TableCell>
                        <TableCell align="right" sx={{ fontWeight: 700 }}>
                          {formatMoney(balanceSheet.totals.liabilities_usd)}
                        </TableCell>
                      </TableRow>
                    </TableBody>
                  </Table>

                  <Typography variant="subtitle1" fontWeight={700} sx={{ mb: 1 }}>
                    Patrimonio y Fondos LPH
                  </Typography>
                  <Table size="small">
                    <TableBody>
                      {balanceSheet.equity.map((eq) => (
                        <TableRow key={eq.account} hover>
                          <TableCell>
                            <Link
                              component="button"
                              underline="hover"
                              textAlign="left"
                              onClick={() => setLedgerAccount(eq.account)}
                            >
                              {eq.account_number ? `${eq.account_number} · ` : ""}
                              {eq.account_name}
                            </Link>
                          </TableCell>
                          <TableCell align="right" sx={{ fontWeight: 600 }}>
                            {formatMoney(eq.balance_usd)}
                          </TableCell>
                        </TableRow>
                      ))}
                      <TableRow>
                        <TableCell>Resultado Acumulado del Ejercicio</TableCell>
                        <TableCell align="right" sx={{ fontWeight: 600 }}>
                          {formatMoney(balanceSheet.current_result_usd)}
                        </TableCell>
                      </TableRow>
                      <TableRow sx={{ bgcolor: "#F4F7F9" }}>
                        <TableCell sx={{ fontWeight: 700 }}>TOTAL PASIVO + PATRIMONIO</TableCell>
                        <TableCell align="right" sx={{ fontWeight: 700 }}>
                          {formatMoney(balanceSheet.totals.liabilities_and_equity_usd)}
                        </TableCell>
                      </TableRow>
                    </TableBody>
                  </Table>
                </Box>
              </Stack>
            </Stack>
          </Box>
        )}

        {/* Tab 2: Estado de Resultados */}
        {tab === 2 && incomeStmt && (
          <Box sx={{ p: 2.5 }}>
            <Stack spacing={2.5}>
              <Stack
                direction={{ xs: "column", sm: "row" }}
                spacing={1.5}
                justifyContent="space-between"
                alignItems={{ xs: "stretch", sm: "center" }}
              >
                <Alert severity="info" variant="outlined" sx={{ flex: 1 }}>
                  Ingresos ({incomeStmt.from_date} a {incomeStmt.to_date}):{" "}
                  <strong>{formatMoney(incomeStmt.totals.income_usd)}</strong> · Gastos:{" "}
                  <strong>{formatMoney(incomeStmt.totals.expenses_usd)}</strong> · Resultado Neto:{" "}
                  <strong>{formatMoney(incomeStmt.totals.net_result_usd)}</strong>
                </Alert>
                <Button
                  size="small"
                  variant="outlined"
                  startIcon={<DownloadIcon />}
                  disabled={exporting}
                  onClick={() => void handleExportStatements("income_statement", "csv")}
                >
                  CSV
                </Button>
              </Stack>
              <Stack direction={{ xs: "column", md: "row" }} spacing={3}>
                <Box sx={{ flex: 1 }}>
                  <Typography variant="subtitle1" fontWeight={700} sx={{ mb: 1 }}>
                    Ingresos
                  </Typography>
                  <Table size="small">
                    <TableBody>
                      {incomeStmt.income.length === 0 ? (
                        <TableRow>
                          <TableCell>Sin ingresos en el período.</TableCell>
                        </TableRow>
                      ) : (
                        incomeStmt.income.map((i) => (
                          <TableRow key={i.account} hover>
                            <TableCell>
                              <Link
                                component="button"
                                underline="hover"
                                textAlign="left"
                                onClick={() => setLedgerAccount(i.account)}
                              >
                                {i.account_number ? `${i.account_number} · ` : ""}
                                {i.account_name}
                              </Link>
                            </TableCell>
                            <TableCell align="right" sx={{ fontWeight: 600 }}>
                              {formatMoney(i.amount_usd)}
                            </TableCell>
                          </TableRow>
                        ))
                      )}
                      <TableRow sx={{ bgcolor: "#F4F7F9" }}>
                        <TableCell sx={{ fontWeight: 700 }}>TOTAL INGRESOS</TableCell>
                        <TableCell align="right" sx={{ fontWeight: 700 }}>
                          {formatMoney(incomeStmt.totals.income_usd)}
                        </TableCell>
                      </TableRow>
                    </TableBody>
                  </Table>
                </Box>
                <Box sx={{ flex: 1 }}>
                  <Typography variant="subtitle1" fontWeight={700} sx={{ mb: 1 }}>
                    Gastos
                  </Typography>
                  <Table size="small">
                    <TableBody>
                      {incomeStmt.expenses.length === 0 ? (
                        <TableRow>
                          <TableCell>Sin gastos en el período.</TableCell>
                        </TableRow>
                      ) : (
                        incomeStmt.expenses.map((ex) => (
                          <TableRow key={ex.account} hover>
                            <TableCell>
                              <Link
                                component="button"
                                underline="hover"
                                textAlign="left"
                                onClick={() => setLedgerAccount(ex.account)}
                              >
                                {ex.account_number ? `${ex.account_number} · ` : ""}
                                {ex.account_name}
                              </Link>
                            </TableCell>
                            <TableCell align="right" sx={{ fontWeight: 600 }}>
                              {formatMoney(ex.amount_usd)}
                            </TableCell>
                          </TableRow>
                        ))
                      )}
                      <TableRow sx={{ bgcolor: "#F4F7F9" }}>
                        <TableCell sx={{ fontWeight: 700 }}>TOTAL GASTOS</TableCell>
                        <TableCell align="right" sx={{ fontWeight: 700 }}>
                          {formatMoney(incomeStmt.totals.expenses_usd)}
                        </TableCell>
                      </TableRow>
                    </TableBody>
                  </Table>
                </Box>
              </Stack>
            </Stack>
          </Box>
        )}

        {/* Tab 3: Libro Diario / Asientos con filtros y paginación */}
        {tab === 3 && (
          <Box sx={{ p: 2 }}>
            <Stack
              direction={{ xs: "column", md: "row" }}
              spacing={1.5}
              alignItems={{ xs: "stretch", md: "center" }}
              justifyContent="space-between"
              sx={{ mb: 2 }}
            >
              <Stack
                direction={{ xs: "column", sm: "row" }}
                spacing={1.5}
                alignItems={{ xs: "stretch", sm: "center" }}
                sx={{ flex: 1 }}
              >
                <TextField
                  size="small"
                  label="Buscar asiento, concepto o referencia"
                  value={jeSearch}
                  onChange={(e) => {
                    setJeSearch(e.target.value);
                    setJePage(0);
                  }}
                  sx={{ minWidth: 240, flex: 1 }}
                />
                <TextField
                  select
                  size="small"
                  label="Módulo / Tipo"
                  value={jeSourceModule}
                  onChange={(e) => {
                    setJeSourceModule(e.target.value);
                    setJePage(0);
                  }}
                  sx={{ minWidth: 210 }}
                >
                  {SOURCE_MODULE_OPTIONS.map((opt) => (
                    <MenuItem key={opt.value} value={opt.value}>
                      {opt.label}
                    </MenuItem>
                  ))}
                </TextField>
                <FormControlLabel
                  control={
                    <Switch
                      size="small"
                      checked={jeIncludeCancelled}
                      onChange={(e) => {
                        setJeIncludeCancelled(e.target.checked);
                        setJePage(0);
                      }}
                    />
                  }
                  label="Revertidos"
                />
              </Stack>
              <Stack direction="row" spacing={1}>
                <Button
                  size="small"
                  variant="outlined"
                  startIcon={<DownloadIcon />}
                  disabled={exporting}
                  onClick={() => void handleExportStatements("journal_entries", "xlsx")}
                >
                  XLSX
                </Button>
                <Button
                  size="small"
                  variant="outlined"
                  startIcon={<DownloadIcon />}
                  disabled={exporting}
                  onClick={() => void handleExportStatements("journal_entries", "csv")}
                >
                  CSV
                </Button>
              </Stack>
            </Stack>

            <TableContainer sx={{ border: "1px solid #E1E8EC", borderRadius: 1.5 }}>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Asiento</TableCell>
                    <TableCell>Fecha</TableCell>
                    <TableCell>Concepto / Origen</TableCell>
                    <TableCell align="right">Total USD</TableCell>
                    <TableCell>Estado</TableCell>
                    <TableCell align="right">Acciones</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {jeLoading ? (
                    <TableRow>
                      <TableCell colSpan={6} align="center" sx={{ py: 3 }}>
                        <CircularProgress size={22} />
                      </TableCell>
                    </TableRow>
                  ) : entries.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={6}>Sin asientos contables para los filtros seleccionados.</TableCell>
                    </TableRow>
                  ) : (
                    entries.map((je) => (
                      <TableRow key={je.name} hover sx={{ opacity: je.docstatus === 2 ? 0.55 : 1 }}>
                        <TableCell>
                          <Typography variant="body2" fontWeight={600}>
                            {je.name}
                          </Typography>
                          <Typography variant="caption" color="text.secondary">
                            {je.voucher_type}
                            {je.multi_currency ? " · Multi-moneda" : ""}
                          </Typography>
                        </TableCell>
                        <TableCell>{je.posting_date}</TableCell>
                        <TableCell>
                          <Typography variant="body2">{je.user_remark || "—"}</Typography>
                          {je.source_doctype && (
                            <Typography variant="caption" color="text.secondary">
                              Origen: {je.source_doctype} ({je.source_name})
                            </Typography>
                          )}
                        </TableCell>
                        <TableCell align="right" sx={{ fontWeight: 600 }}>
                          {formatMoney(je.total_debit)}
                        </TableCell>
                        <TableCell>
                          <Chip
                            size="small"
                            label={je.docstatus === 1 ? "Contabilizado" : je.docstatus === 2 ? "Revertido" : "Borrador"}
                            color={je.docstatus === 1 ? "success" : "default"}
                            variant="outlined"
                          />
                        </TableCell>
                        <TableCell align="right">
                          <Stack direction="row" spacing={0.5} justifyContent="flex-end">
                            <Button
                              size="small"
                              startIcon={<VisibilityIcon />}
                              onClick={() => void handleViewEntry(je.name)}
                            >
                              Detalle
                            </Button>
                            {je.can_cancel_directly && (
                              <Button
                                size="small"
                                color="error"
                                startIcon={<CancelIcon />}
                                onClick={() => void handleCancelEntry(je.name)}
                              >
                                Revertir
                              </Button>
                            )}
                          </Stack>
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </TableContainer>

            {entriesTotal > JE_PAGE_SIZE && (
              <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mt: 1.5 }}>
                <Typography variant="caption" color="text.secondary">
                  Mostrando {jePage * JE_PAGE_SIZE + 1}–
                  {Math.min((jePage + 1) * JE_PAGE_SIZE, entriesTotal)} de {entriesTotal} asientos
                </Typography>
                <Stack direction="row" spacing={1}>
                  <Button
                    size="small"
                    variant="outlined"
                    disabled={jePage === 0 || jeLoading}
                    onClick={() => setJePage((p) => Math.max(0, p - 1))}
                  >
                    Anterior
                  </Button>
                  <Button
                    size="small"
                    variant="outlined"
                    disabled={jePage + 1 >= totalJePages || jeLoading}
                    onClick={() => setJePage((p) => p + 1)}
                  >
                    Siguiente
                  </Button>
                </Stack>
              </Stack>
            )}
          </Box>
        )}

        {/* Tab 4: Plan de Cuentas y Cierre de Período */}
        {tab === 4 && (
          <Box sx={{ p: 2.5 }}>
            <Stack spacing={3}>
              <Paper variant="outlined" sx={{ p: 2, bgcolor: "#FAFBFD", borderColor: "#E1E8EC" }}>
                <Stack spacing={1.5}>
                  <Typography variant="subtitle1" fontWeight={700}>
                    Bloqueo de Período Contable
                  </Typography>
                  <Typography variant="body2" color="text.secondary">
                    Ningún gasto, cobro, nómina, lote de apertura, movimiento de tesorería, cierre
                    mensual ni asiento manual podrá crearse, aprobarse o revertirse con fecha igual
                    o anterior a la fecha de bloqueo.
                  </Typography>
                  <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} alignItems="center">
                    <TextField
                      size="small"
                      label="Bloquear hasta la fecha"
                      type="date"
                      value={lockInput}
                      onChange={(e) => setLockInput(e.target.value)}
                      InputLabelProps={{ shrink: true }}
                    />
                    <Button
                      variant="contained"
                      size="small"
                      startIcon={<LockIcon />}
                      disabled={lockSaving || !lockInput}
                      onClick={() => void handleSaveLockDate(lockInput)}
                    >
                      Bloquear Período
                    </Button>
                    {status?.accounting_locked_until && (
                      <Button
                        variant="outlined"
                        color="warning"
                        size="small"
                        startIcon={<LockOpenIcon />}
                        disabled={lockSaving}
                        onClick={() => void handleSaveLockDate("")}
                      >
                        Liberar Bloqueo
                      </Button>
                    )}
                  </Stack>
                  {lockWarnings.length > 0 && (
                    <Alert severity="warning" variant="outlined">
                      {lockWarnings.join(" ")}
                    </Alert>
                  )}
                </Stack>
              </Paper>

              <Box>
                <Stack
                  direction={{ xs: "column", sm: "row" }}
                  justifyContent="space-between"
                  alignItems={{ xs: "flex-start", sm: "center" }}
                  spacing={1}
                  sx={{ mb: 1.5 }}
                >
                  <Typography variant="subtitle1" fontWeight={700}>
                    Plan de Cuentas Venezolano ({accounts.length} cuentas)
                  </Typography>
                  <Button
                    size="small"
                    variant="contained"
                    startIcon={<AddIcon />}
                    onClick={() => {
                      setNewAccParent(groupAccounts.find((g) => g.account_number === "5.1")?.name || groupAccounts[0]?.name || "");
                      setNewAccName("");
                      setNewAccCurrency("USD");
                      setNewAccNumber("");
                      setNewAccOpen(true);
                    }}
                  >
                    Nueva Subcuenta
                  </Button>
                </Stack>
                <TableContainer sx={{ border: "1px solid #E1E8EC", borderRadius: 1.5 }}>
                  <Table size="small">
                    <TableHead>
                      <TableRow>
                        <TableCell>Código</TableCell>
                        <TableCell>Cuenta</TableCell>
                        <TableCell>Tipo</TableCell>
                        <TableCell>Moneda</TableCell>
                        <TableCell align="right">Saldo USD</TableCell>
                        <TableCell align="right">Saldo Nativo VES</TableCell>
                        <TableCell align="right">Acciones</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {accounts.map((a) => (
                        <TableRow
                          key={a.name}
                          sx={{
                            bgcolor: a.is_group ? "#F7FAFC" : undefined,
                            opacity: a.disabled ? 0.55 : 1
                          }}
                        >
                          <TableCell sx={{ fontFamily: "monospace", fontWeight: a.is_group ? 700 : 400 }}>
                            {a.account_number || "—"}
                          </TableCell>
                          <TableCell
                            sx={{
                              fontWeight: a.is_group ? 700 : 400,
                              pl: 2 + (a.depth ?? 0) * 2.5
                            }}
                          >
                            <Stack direction="row" spacing={0.75} alignItems="center" flexWrap="wrap" useFlexGap>
                              <span>{a.account_name}</span>
                              {a.is_controlled && (
                                <Tooltip title={`Controlada por ${a.controlled_by || "módulo operativo"}`}>
                                  <Chip size="small" label="Controlada" variant="outlined" color="info" />
                                </Tooltip>
                              )}
                              {Boolean(a.disabled) && (
                                <Chip size="small" label="Inactiva" variant="outlined" />
                              )}
                            </Stack>
                          </TableCell>
                          <TableCell>{a.root_type}</TableCell>
                          <TableCell>
                            <Chip
                              size="small"
                              label={a.account_currency}
                              color={a.account_currency === "VES" ? "secondary" : "default"}
                              variant="outlined"
                            />
                          </TableCell>
                          <TableCell align="right" sx={{ fontWeight: a.is_group ? 700 : 500 }}>
                            {formatMoney(a.balance_usd)}
                          </TableCell>
                          <TableCell align="right" sx={{ fontWeight: a.is_group ? 700 : 400 }}>
                            {a.account_currency === "VES"
                              ? formatMoney(a.balance_account_currency, "VES")
                              : "—"}
                          </TableCell>
                          <TableCell align="right">
                            {!a.is_group && (
                              <Stack direction="row" spacing={0.5} justifyContent="flex-end">
                                <Button
                                  size="small"
                                  startIcon={<MenuBookIcon />}
                                  onClick={() => setLedgerAccount(a.name)}
                                >
                                  Mayor
                                </Button>
                                {!a.is_base_account && !a.is_controlled && (
                                  <Button
                                    size="small"
                                    color={a.disabled ? "success" : "warning"}
                                    startIcon={<BlockIcon />}
                                    onClick={() => void handleToggleAccountDisabled(a)}
                                  >
                                    {a.disabled ? "Activar" : "Desactivar"}
                                  </Button>
                                )}
                              </Stack>
                            )}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </TableContainer>
              </Box>
            </Stack>
          </Box>
        )}
      </Paper>

      {/* Dialog: Mayor Analítico */}
      <AccountLedgerDialog
        accountName={ledgerAccount}
        initialFromDate={fromDate}
        initialToDate={toDate}
        onClose={() => setLedgerAccount(null)}
        onInspectJournalEntry={(jeName) => void handleViewEntry(jeName)}
      />

      {/* Dialog: Cierre de Ejercicio Fiscal */}
      <FiscalYearCloseDialog
        open={fiscalCloseOpen}
        onClose={() => setFiscalCloseOpen(false)}
        onCompleted={async () => {
          await Promise.all([loadAll(), loadJournalEntries(0)]);
          setJePage(0);
        }}
      />

      {/* Dialog: Nueva Subcuenta */}
      <Dialog open={newAccOpen} onClose={() => setNewAccOpen(false)} maxWidth="sm" fullWidth>
        <DialogTitle>Nueva Subcuenta Contable</DialogTitle>
        <DialogContent dividers>
          <Stack spacing={2} sx={{ mt: 0.5 }}>
            <TextField
              select
              label="Cuenta Grupo Padre"
              value={newAccParent}
              onChange={(e) => setNewAccParent(e.target.value)}
              fullWidth
              required
            >
              {groupAccounts.map((g) => (
                <MenuItem key={g.name} value={g.name}>
                  {g.account_number ? `${g.account_number} · ` : ""}
                  {g.account_name} ({g.root_type})
                </MenuItem>
              ))}
            </TextField>
            <TextField
              label="Nombre de la Subcuenta"
              value={newAccName}
              onChange={(e) => setNewAccName(e.target.value)}
              placeholder="Ej. Mantenimiento Planta Eléctrica"
              fullWidth
              required
            />
            <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
              <TextField
                select
                label="Moneda"
                value={newAccCurrency}
                onChange={(e) => setNewAccCurrency(e.target.value as "USD" | "VES")}
                sx={{ minWidth: 140 }}
              >
                <MenuItem value="USD">USD</MenuItem>
                <MenuItem value="VES">VES</MenuItem>
              </TextField>
              <TextField
                label="Código Contable (opcional)"
                value={newAccNumber}
                onChange={(e) => setNewAccNumber(e.target.value)}
                placeholder="Se asigna correlativo automático si se deja vacío"
                fullWidth
              />
            </Stack>
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setNewAccOpen(false)}>Cancelar</Button>
          <Button variant="contained" disabled={newAccSaving} onClick={() => void handleCreateAccount()}>
            {newAccSaving ? "Creando..." : "Crear Subcuenta"}
          </Button>
        </DialogActions>
      </Dialog>

      {/* Dialog: Detalle de Asiento */}
      <Dialog
        open={Boolean(detailEntry) || detailLoading}
        onClose={() => setDetailEntry(null)}
        maxWidth="md"
        fullWidth
      >
        <DialogTitle>Asiento Contable {detailEntry?.name}</DialogTitle>
        <DialogContent dividers>
          {detailLoading || !detailEntry ? (
            <Stack alignItems="center" sx={{ py: 4 }}>
              <CircularProgress />
            </Stack>
          ) : (
            <Stack spacing={2}>
              <Typography variant="body2" color="text.secondary">
                Fecha: <strong>{detailEntry.posting_date}</strong> · Tipo:{" "}
                <strong>{detailEntry.voucher_type}</strong> · Concepto:{" "}
                <strong>{detailEntry.user_remark || "—"}</strong>
              </Typography>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Cuenta</TableCell>
                    <TableCell>Mon.</TableCell>
                    <TableCell align="right">Debe (USD)</TableCell>
                    <TableCell align="right">Haber (USD)</TableCell>
                    <TableCell align="right">Monto Nativo</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {detailEntry.accounts.map((row, idx) => (
                    <TableRow key={`${row.account}-${idx}`}>
                      <TableCell>
                        <Typography variant="body2" fontWeight={600}>
                          {row.account}
                        </Typography>
                        {row.user_remark && (
                          <Typography variant="caption" color="text.secondary">
                            {row.user_remark}
                          </Typography>
                        )}
                      </TableCell>
                      <TableCell>{row.account_currency}</TableCell>
                      <TableCell align="right">{formatMoney(row.debit)}</TableCell>
                      <TableCell align="right">{formatMoney(row.credit)}</TableCell>
                      <TableCell align="right">
                        {row.account_currency === "VES"
                          ? formatMoney(
                              row.debit_in_account_currency || row.credit_in_account_currency,
                              "VES"
                            )
                          : "—"}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </Stack>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDetailEntry(null)}>Cerrar</Button>
        </DialogActions>
      </Dialog>

      {/* Dialog: Nuevo Asiento Manual */}
      <Dialog open={manualOpen} onClose={() => setManualOpen(false)} maxWidth="md" fullWidth>
        <DialogTitle>Nuevo Asiento Contable Manual (Debe = Haber en USD)</DialogTitle>
        <DialogContent dividers>
          <Stack spacing={2} sx={{ mt: 0.5 }}>
            {aiStatus?.available && (
              <Paper
                variant="outlined"
                sx={{ p: 2, bgcolor: "#F7FAFC", borderColor: "#CBDDE3", borderRadius: 2 }}
              >
                <Stack spacing={1.5}>
                  <Stack direction="row" spacing={1} alignItems="center">
                    <AutoAwesomeIcon color="primary" fontSize="small" />
                    <Typography variant="subtitle2" fontWeight={700}>
                      Asistente Contable IA (propone líneas cuadradas usando tu Plan de Cuentas)
                    </Typography>
                  </Stack>
                  <TextField
                    size="small"
                    multiline
                    minRows={2}
                    placeholder="Ej. Reclasificar $120 de Otros Gastos Operativos a Mantenimiento y Reparaciones."
                    value={aiInstruction}
                    onChange={(e) => setAiInstruction(e.target.value)}
                    disabled={aiSuggesting}
                    fullWidth
                  />
                  <Stack direction="row" spacing={1.5} alignItems="center" flexWrap="wrap" useFlexGap>
                    <Button
                      size="small"
                      component="label"
                      variant="outlined"
                      startIcon={<AttachFileIcon />}
                      disabled={aiSuggesting}
                    >
                      {aiSupportFile ? aiSupportFile.name : "Adjuntar soporte (opcional)"}
                      <input
                        type="file"
                        hidden
                        accept="application/pdf,image/jpeg,image/png,image/webp"
                        onChange={(e) => {
                          setAiSupportFile(e.target.files?.[0] ?? null);
                          e.target.value = "";
                        }}
                      />
                    </Button>
                    {aiSupportFile && (
                      <Button
                        size="small"
                        color="inherit"
                        onClick={() => setAiSupportFile(null)}
                        disabled={aiSuggesting}
                      >
                        Quitar archivo
                      </Button>
                    )}
                    <Button
                      size="small"
                      variant="contained"
                      startIcon={
                        aiSuggesting ? (
                          <CircularProgress size={14} color="inherit" />
                        ) : (
                          <AutoAwesomeIcon />
                        )
                      }
                      disabled={aiSuggesting}
                      onClick={() => void handleSuggestManualJeWithAi()}
                    >
                      {aiSuggesting ? "Analizando..." : "Proponer Asiento"}
                    </Button>
                  </Stack>

                  {aiSuggestion && (
                    <Paper variant="outlined" sx={{ p: 1.5, bgcolor: "#FFFFFF", borderRadius: 1.5 }}>
                      <Stack spacing={1}>
                        {aiSuggestion.explanation && (
                          <Typography variant="body2">{aiSuggestion.explanation}</Typography>
                        )}
                        {aiSuggestion.operational_module_hint && (
                          <Alert severity="info" variant="outlined" sx={{ py: 0.25 }}>
                            <strong>Sugerencia operativa:</strong> {aiSuggestion.operational_module_hint}
                          </Alert>
                        )}
                        {aiSuggestion.warnings.length > 0 && (
                          <Alert severity="warning" variant="outlined" sx={{ py: 0.25 }}>
                            {aiSuggestion.warnings.join(" · ")}
                          </Alert>
                        )}
                        <Table size="small">
                          <TableHead>
                            <TableRow>
                              <TableCell>Cuenta</TableCell>
                              <TableCell align="right">Debe (USD)</TableCell>
                              <TableCell align="right">Haber (USD)</TableCell>
                            </TableRow>
                          </TableHead>
                          <TableBody>
                            {aiSuggestion.lines.map((l, idx) => (
                              <TableRow key={`${l.account}-${idx}`}>
                                <TableCell>
                                  {l.account_number} · {l.account_name} ({l.account_currency})
                                </TableCell>
                                <TableCell align="right">
                                  {l.debit > 0 ? formatMoney(l.debit) : "—"}
                                </TableCell>
                                <TableCell align="right">
                                  {l.credit > 0 ? formatMoney(l.credit) : "—"}
                                </TableCell>
                              </TableRow>
                            ))}
                          </TableBody>
                        </Table>
                        <Box>
                          <Button
                            size="small"
                            variant="contained"
                            color="success"
                            onClick={handleApplyAiJournalSuggestion}
                          >
                            Aplicar al formulario
                          </Button>
                        </Box>
                      </Stack>
                    </Paper>
                  )}
                </Stack>
              </Paper>
            )}

            <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
              <TextField
                label="Fecha Contable"
                type="date"
                value={manualDate}
                onChange={(e) => setManualDate(e.target.value)}
                InputLabelProps={{ shrink: true }}
                sx={{ minWidth: 170 }}
              />
              <TextField
                label="Concepto / Descripción"
                value={manualRemark}
                onChange={(e) => setManualRemark(e.target.value)}
                fullWidth
                required
                placeholder="Ej. Reclasificación contable o ajuste de auditoría"
              />
              <TextField
                label="Tasa VES/USD (si usa cuentas VES)"
                type="number"
                value={manualRate}
                onChange={(e) => setManualRate(e.target.value)}
                placeholder={bcvRate > 0 ? String(bcvRate) : ""}
                sx={{ minWidth: 190 }}
              />
            </Stack>

            <Divider />

            <Stack spacing={1.5}>
              {manualLines.map((line, idx) => {
                const selectedAcc = accountsByName.get(line.account);
                const isVesLine = selectedAcc?.account_currency === "VES";
                return (
                  <Stack key={idx} spacing={1}>
                    <Stack
                      direction={{ xs: "column", sm: "row" }}
                      spacing={1}
                      alignItems="center"
                    >
                      <TextField
                        select
                        size="small"
                        label={`Cuenta #${idx + 1}`}
                        value={line.account}
                        onChange={(e) =>
                          setManualLines((prev) =>
                            prev.map((row, i) =>
                              i === idx
                                ? { ...row, account: e.target.value, nativeDebitVes: "", nativeCreditVes: "" }
                                : row
                            )
                          )
                        }
                        sx={{ flex: 2, width: "100%" }}
                      >
                        {leafAccounts.map((a) => (
                          <MenuItem key={a.name} value={a.name}>
                            {a.account_number ? `${a.account_number} · ` : ""}
                            {a.account_name} ({a.account_currency})
                            {a.is_controlled ? " [Controlada]" : ""}
                          </MenuItem>
                        ))}
                      </TextField>
                      <TextField
                        size="small"
                        label="Debe (USD)"
                        type="number"
                        value={line.debit}
                        onChange={(e) =>
                          setManualLines((prev) =>
                            prev.map((row, i) =>
                              i === idx
                                ? {
                                    ...row,
                                    debit: e.target.value,
                                    credit: e.target.value ? "" : row.credit,
                                    nativeCreditVes: e.target.value ? "" : row.nativeCreditVes
                                  }
                                : row
                            )
                          )
                        }
                        sx={{ width: { xs: "100%", sm: 130 } }}
                      />
                      <TextField
                        size="small"
                        label="Haber (USD)"
                        type="number"
                        value={line.credit}
                        onChange={(e) =>
                          setManualLines((prev) =>
                            prev.map((row, i) =>
                              i === idx
                                ? {
                                    ...row,
                                    credit: e.target.value,
                                    debit: e.target.value ? "" : row.debit,
                                    nativeDebitVes: e.target.value ? "" : row.nativeDebitVes
                                  }
                                : row
                            )
                          )
                        }
                        sx={{ width: { xs: "100%", sm: 130 } }}
                      />
                      <IconButton
                        size="small"
                        color="error"
                        disabled={manualLines.length <= 2}
                        onClick={() =>
                          setManualLines((prev) => prev.filter((_, i) => i !== idx))
                        }
                      >
                        <DeleteOutlineIcon fontSize="small" />
                      </IconButton>
                    </Stack>

                    {isVesLine && (
                      <Stack direction={{ xs: "column", sm: "row" }} spacing={1} sx={{ pl: { sm: 2 } }}>
                        <TextField
                          size="small"
                          label="Monto Nativo Debe (VES, opcional)"
                          type="number"
                          value={line.nativeDebitVes}
                          onChange={(e) => handleNativeVesChange(idx, "debit", e.target.value)}
                          helperText="Ingresa el monto exacto en Bs para evitar diferencias de centavos"
                          sx={{ flex: 1 }}
                        />
                        <TextField
                          size="small"
                          label="Monto Nativo Haber (VES, opcional)"
                          type="number"
                          value={line.nativeCreditVes}
                          onChange={(e) => handleNativeVesChange(idx, "credit", e.target.value)}
                          sx={{ flex: 1 }}
                        />
                      </Stack>
                    )}
                  </Stack>
                );
              })}
              <Box>
                <Button
                  size="small"
                  startIcon={<AddIcon />}
                  onClick={() =>
                    setManualLines((prev) => [
                      ...prev,
                      {
                        account: "",
                        debit: "",
                        credit: "",
                        nativeDebitVes: "",
                        nativeCreditVes: "",
                        user_remark: ""
                      }
                    ])
                  }
                >
                  Añadir Línea
                </Button>
              </Box>
            </Stack>

            {touchedControlledAccounts.length > 0 && (
              <Alert severity="warning" variant="outlined">
                <Stack spacing={0.5}>
                  <Typography variant="body2" fontWeight={700}>
                    Atención: estás afectando cuenta(s) controlada(s) por módulos operativos:
                  </Typography>
                  {touchedControlledAccounts.map((c) => (
                    <Typography key={c.name} variant="caption">
                      • {c.name} — controlada por {c.label}
                    </Typography>
                  ))}
                  <FormControlLabel
                    control={
                      <Checkbox
                        size="small"
                        checked={allowControlled}
                        onChange={(e) => setAllowControlled(e.target.checked)}
                      />
                    }
                    label="Entiendo que un asiento manual sobre estas cuentas no modifica saldos operativos y confirmo este ajuste excepcional."
                  />
                </Stack>
              </Alert>
            )}

            <Alert severity={manualTotals.balanced ? "success" : "warning"} variant="outlined">
              Total Debe: <strong>{formatMoney(manualTotals.debit)}</strong> · Total Haber:{" "}
              <strong>{formatMoney(manualTotals.credit)}</strong> · Diferencia:{" "}
              <strong>{formatMoney(Math.abs(manualTotals.diff))}</strong>
            </Alert>
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setManualOpen(false)}>Cancelar</Button>
          <Button
            variant="contained"
            disabled={
              manualSubmitting ||
              !manualTotals.balanced ||
              (touchedControlledAccounts.length > 0 && !allowControlled)
            }
            onClick={() => void handleSubmitManual()}
          >
            {manualSubmitting ? "Contabilizando..." : "Contabilizar Asiento"}
          </Button>
        </DialogActions>
      </Dialog>

      {/* Dialog: Revaluación Cambiaria VES (NIC 21) */}
      <Dialog open={revalOpen} onClose={() => setRevalOpen(false)} maxWidth="md" fullWidth>
        <DialogTitle>Revaluación Cambiaria de Cuentas en VES (NIC 21)</DialogTitle>
        <DialogContent dividers>
          <Stack spacing={2} sx={{ mt: 0.5 }}>
            <Typography variant="body2" color="text.secondary">
              Ajusta el saldo en libros (USD) de todas las cuentas bancarias y cajas en Bolívares
              (VES) a la tasa BCV oficial de cierre, contabilizando la diferencia en Ganancia o
              Pérdida por Diferencial Cambiario.
            </Typography>
            <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} alignItems="center">
              <TextField
                size="small"
                label="Fecha de Cierre"
                type="date"
                value={revalDate}
                onChange={(e) => setRevalDate(e.target.value)}
                InputLabelProps={{ shrink: true }}
              />
              <TextField
                size="small"
                label="Tasa BCV Cierre (VES/USD)"
                type="number"
                value={revalRate}
                onChange={(e) => setRevalRate(e.target.value)}
                placeholder={bcvRate > 0 ? String(bcvRate) : "Ej. 940.7704"}
              />
              <Button
                variant="outlined"
                disabled={revalLoading}
                onClick={() => void handlePreviewReval()}
              >
                Calcular Vista Previa
              </Button>
            </Stack>

            {revalPreview && (
              <>
                <Alert severity={revalPreview.has_adjustments ? "info" : "success"} variant="outlined">
                  Tasa aplicada: <strong>{revalPreview.closing_rate_ves_per_usd} VES/USD</strong> ·
                  Ganancia: <strong>{formatMoney(revalPreview.total_gain_usd)}</strong> · Pérdida:{" "}
                  <strong>{formatMoney(revalPreview.total_loss_usd)}</strong> · Neto:{" "}
                  <strong>{formatMoney(revalPreview.net_diff_usd)}</strong>
                </Alert>
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      <TableCell>Cuenta VES</TableCell>
                      <TableCell align="right">Saldo Nativo VES</TableCell>
                      <TableCell align="right">Saldo Libros USD</TableCell>
                      <TableCell align="right">Valor Cierre USD</TableCell>
                      <TableCell align="right">Ajuste USD</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {revalPreview.items.length === 0 ? (
                      <TableRow>
                        <TableCell colSpan={5}>Sin saldos en cuentas VES al corte.</TableCell>
                      </TableRow>
                    ) : (
                      revalPreview.items.map((item) => (
                        <TableRow key={item.account}>
                          <TableCell>{item.account_name}</TableCell>
                          <TableCell align="right">{formatMoney(item.balance_ves, "VES")}</TableCell>
                          <TableCell align="right">{formatMoney(item.book_balance_usd)}</TableCell>
                          <TableCell align="right">{formatMoney(item.fair_balance_usd)}</TableCell>
                          <TableCell
                            align="right"
                            sx={{
                              fontWeight: 700,
                              color:
                                item.diff_usd > 0
                                  ? "success.main"
                                  : item.diff_usd < 0
                                    ? "error.main"
                                    : "text.secondary"
                            }}
                          >
                            {formatMoney(item.diff_usd)}
                          </TableCell>
                        </TableRow>
                      ))
                    )}
                  </TableBody>
                </Table>
              </>
            )}
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setRevalOpen(false)}>Cerrar</Button>
          <Button
            variant="contained"
            disabled={revalLoading || !revalPreview?.has_adjustments}
            onClick={() => void handlePostReval()}
          >
            Contabilizar Revaluación
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
