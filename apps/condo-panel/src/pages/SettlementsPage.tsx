import { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  IconButton,
  Paper,
  Stack,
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
import AutoModeIcon from "@mui/icons-material/AutoMode";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import PaymentsIcon from "@mui/icons-material/Payments";
import PictureAsPdfIcon from "@mui/icons-material/PictureAsPdf";
import PreviewIcon from "@mui/icons-material/Preview";
import VisibilityIcon from "@mui/icons-material/Visibility";
import { condoApi } from "../api/condoApi";
import { ExpenseDisbursementsDialog } from "../components/ExpenseDisbursementsDialog";
import { ExpenseFormDialog } from "../components/ExpenseFormDialog";
import { GenerateRecurringExpensesDialog } from "../components/GenerateRecurringExpensesDialog";
import { useNotify } from "../components/NotificationContext";
import {
  ReceiptViewerDialog,
  type ReceiptViewerTarget
} from "../components/ReceiptViewerDialog";
import { RecurringTemplatesTab } from "../components/RecurringTemplatesTab";
import { useCondo } from "../context/CondoContext";
import { PERIOD_KEY_REGEX } from "../schemas/common";
import type {
  AiSettlementAnalysisResponse,
  ExpenseItem,
  FundItem,
  NoticeItem,
  RecurringExpenseTemplateItem,
  SettlementPreviewResponse,
  TreasuryAccountItem,
  UnitItem
} from "../types/condo";
import { currentPeriodKey, formatMoney } from "../utils/formatters";

export function SettlementsPage() {
  const { notify } = useNotify();
  const { aiStatus, dataRefreshTick, refreshAiStatus } = useCondo();
  const [tab, setTab] = useState(0);
  const [periodKey, setPeriodKey] = useState(currentPeriodKey());
  const [expenses, setExpenses] = useState<ExpenseItem[]>([]);
  const [notices, setNotices] = useState<NoticeItem[]>([]);
  const [accounts, setAccounts] = useState<TreasuryAccountItem[]>([]);
  const [units, setUnits] = useState<UnitItem[]>([]);
  const [funds, setFunds] = useState<FundItem[]>([]);
  const [recurringTemplates, setRecurringTemplates] = useState<RecurringExpenseTemplateItem[]>([]);
  const [preview, setPreview] = useState<SettlementPreviewResponse | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [generateRecurringOpen, setGenerateRecurringOpen] = useState(false);
  const [payExp, setPayExp] = useState<ExpenseItem | null>(null);
  const [cancelTarget, setCancelTarget] = useState<ExpenseItem | null>(null);
  const [cancellingExpense, setCancellingExpense] = useState(false);
  const [analyzingSettlement, setAnalyzingSettlement] = useState(false);
  const [settlementAnalysis, setSettlementAnalysis] = useState<AiSettlementAnalysisResponse | null>(null);
  const [viewerTarget, setViewerTarget] = useState<ReceiptViewerTarget | null>(null);
  const [downloadingNoticeId, setDownloadingNoticeId] = useState<string | null>(null);
  const [generatingPdfs, setGeneratingPdfs] = useState(false);

  const periodValid = PERIOD_KEY_REGEX.test(periodKey.trim());

  const loadData = useCallback(async () => {
    if (!PERIOD_KEY_REGEX.test(periodKey.trim())) return;
    const [expRes, notRes, accRes, unitRes, fundRes, tplRes] = await Promise.all([
      condoApi.listExpenses(periodKey.trim()),
      condoApi.listNotices(periodKey.trim()),
      condoApi.listTreasuryAccounts(),
      condoApi.listUnits(),
      condoApi.listFunds(),
      condoApi.listRecurringExpenseTemplates()
    ]);
    setExpenses(expRes.items);
    setNotices(notRes.items);
    setAccounts(accRes.items);
    setUnits(unitRes.items);
    setFunds(fundRes.items);
    setRecurringTemplates(tplRes.items);
  }, [periodKey]);

  useEffect(() => {
    void loadData();
  }, [loadData, dataRefreshTick]);

  const handleOpenCreateExpense = () => {
    if (!periodValid) {
      notify("Ingresa un período válido en formato YYYY-MM (ej. 2026-12).", "warning");
      return;
    }
    setCreateOpen(true);
  };

  const handleOpenGenerateRecurring = () => {
    if (!periodValid) {
      notify("Ingresa un período válido en formato YYYY-MM (ej. 2026-12).", "warning");
      return;
    }
    setGenerateRecurringOpen(true);
  };

  const handleConfirmCancelExpense = async () => {
    if (!cancelTarget) return;
    setCancellingExpense(true);
    try {
      await condoApi.cancelExpense(cancelTarget.name);
      notify(`Gasto ${cancelTarget.name} anulado y reversado en contabilidad.`, "success");
      setCancelTarget(null);
      await loadData();
    } finally {
      setCancellingExpense(false);
    }
  };

  const handleAnalyzeSettlementWithAi = async () => {
    if (!periodValid) return;
    setAnalyzingSettlement(true);
    try {
      const res = await condoApi.aiAnalyzeSettlement({ period_key: periodKey.trim() });
      setSettlementAnalysis(res);
      void refreshAiStatus();
    } finally {
      setAnalyzingSettlement(false);
    }
  };

  const handlePreview = async () => {
    if (!periodValid) {
      notify("El período debe tener formato YYYY-MM (ej. 2026-12).", "warning");
      return;
    }
    const res = await condoApi.previewMonthlySettlement({ period_key: periodKey.trim() });
    setPreview(res);
  };

  const handleEmitSettlement = async () => {
    if (!periodValid) return;
    const key = periodKey.trim();
    await condoApi.createMonthlySettlement({ period_key: key });
    await condoApi.submitMonthlySettlement(key);
    notify(
      `Cierre mensual ${key} emitido. Los PDFs de los avisos se están generando en segundo plano.`,
      "success"
    );
    setPreview(null);
    await loadData();
    setTab(2);
  };

  const handleDownloadNoticePdf = async (noticeId: string) => {
    setDownloadingNoticeId(noticeId);
    try {
      const { blob, filename } = await condoApi.downloadNoticePdfBlob(noticeId, true);
      const url = window.URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.URL.revokeObjectURL(url);
      await loadData();
    } finally {
      setDownloadingNoticeId(null);
    }
  };

  const handleGenerateSettlementPdfs = async () => {
    if (!periodValid) return;
    setGeneratingPdfs(true);
    try {
      const res = await condoApi.generateSettlementPdfs(periodKey.trim(), false);
      notify(
        `PDFs generados: ${res.generated_count}/${res.total}${res.failed_count ? ` (${res.failed_count} fallidos)` : ""}.`,
        res.failed_count ? "warning" : "success"
      );
      await loadData();
    } finally {
      setGeneratingPdfs(false);
    }
  };

  const renderAllocationCaption = (e: ExpenseItem) => {
    const badges: Array<{ label: string; color: "default" | "primary" | "secondary" | "info" | "warning" | "success" }> = [];
    if (e.expense_type === "Extraordinario") {
      badges.push({ label: "Extraordinario", color: "secondary" });
    } else if (e.expense_type === "Exclusivo") {
      badges.push({ label: `Exclusivo · ${e.target_unit_code || e.target_unit || ""}`, color: "warning" });
    }
    if (e.expense_type !== "Exclusivo" && e.allocation_basis && e.allocation_basis !== "Alícuota") {
      const lbl = e.target_tower ? `${e.allocation_basis} · ${e.target_tower}` : e.allocation_basis;
      badges.push({ label: lbl, color: "info" });
    }
    if (e.charge_to_fund) {
      badges.push({
        label: `${e.fund_name || "Fondo"}${e.exclude_from_settlement ? " (No prorrateado)" : ""}`,
        color: "primary"
      });
    }
    if (e.is_deferred && e.installment_for_period) {
      badges.push({
        label: `Cuota ${e.installment_for_period.installment_number}/${e.installment_for_period.installment_total}`,
        color: "success"
      });
    } else if (e.is_deferred) {
      badges.push({ label: `Diferido (${e.installment_count} cuotas)`, color: "info" });
    }
    if (e.is_reimbursement) {
      badges.push({
        label: `Reembolso · ${e.reimbursement_unit_code || e.reimbursement_unit || ""} (${e.reimbursement_mode || "Tesorería"})`,
        color: "secondary"
      });
    }
    return badges;
  };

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
            Gastos y Cierre Mensual
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            Registro de egresos (al contado, inicial, fondo, diferidos, reembolsos y recurrentes), cierre y avisos.
          </Typography>
        </Box>
        <Stack direction="row" spacing={1.25} alignItems="flex-start" flexWrap="wrap" useFlexGap>
          <TextField
            size="small"
            label="Período (YYYY-MM)"
            value={periodKey}
            onChange={(e) => setPeriodKey(e.target.value)}
            error={!periodValid}
            helperText={!periodValid ? "Formato YYYY-MM" : undefined}
            sx={{ width: 150 }}
          />
          <Button
            variant="outlined"
            startIcon={<AutoModeIcon />}
            onClick={handleOpenGenerateRecurring}
          >
            Generar Recurrentes
          </Button>
          <Button variant="contained" startIcon={<AddIcon />} onClick={handleOpenCreateExpense}>
            Registrar Gasto
          </Button>
        </Stack>
      </Stack>

      <Paper variant="outlined" sx={{ borderColor: "#E1E8EC" }}>
        <Tabs
          value={tab}
          onChange={(_, v: number) => setTab(v)}
          variant="scrollable"
          scrollButtons="auto"
          sx={{ borderBottom: "1px solid #E1E8EC", px: 2 }}
        >
          <Tab label={`Gastos (${expenses.length})`} />
          <Tab label="Cierre Mensual" />
          <Tab label={`Avisos Emitidos (${notices.length})`} />
          <Tab label={`Plantillas Recurrentes (${recurringTemplates.length})`} />
        </Tabs>

        {tab === 0 && (
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Fecha</TableCell>
                  <TableCell>Categoría / Modalidad</TableCell>
                  <TableCell>Proveedor / Factura</TableCell>
                  <TableCell align="right">Original</TableCell>
                  <TableCell align="right">Equiv. USD</TableCell>
                  <TableCell>Soporte</TableCell>
                  <TableCell>Estado</TableCell>
                  <TableCell align="right">Acciones</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {expenses.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={8}>Sin gastos registrados en {periodKey}.</TableCell>
                  </TableRow>
                ) : (
                  expenses.map((e) => {
                    const badges = renderAllocationCaption(e);
                    const isCreditReimb = Boolean(e.is_reimbursement && e.reimbursement_mode === "Saldo a Favor");
                    const settledLabel =
                      e.installment_for_period?.settled_in || e.settled_in || null;
                    const cancelTooltip = e.can_cancel
                      ? "Anular gasto y reversar asiento"
                      : settledLabel
                        ? "Ya liquidado en cierre mensual"
                        : "Revierte primero los abonos de tesorería en 'Abonos / Pagar'";

                    return (
                      <TableRow key={e.name} hover>
                        <TableCell sx={{ whiteSpace: "nowrap" }}>{e.expense_date}</TableCell>
                        <TableCell>
                          <Typography variant="body2" fontWeight={600}>
                            {e.category}
                          </Typography>
                          {e.description && (
                            <Typography variant="caption" color="text.secondary" display="block">
                              {e.description}
                            </Typography>
                          )}
                          {badges.length > 0 && (
                            <Stack direction="row" spacing={0.5} flexWrap="wrap" useFlexGap sx={{ mt: 0.5 }}>
                              {badges.map((b, idx) => (
                                <Chip key={idx} size="small" label={b.label} color={b.color} variant="outlined" />
                              ))}
                            </Stack>
                          )}
                        </TableCell>
                        <TableCell>
                          {e.supplier_name}
                          {e.invoice_number ? ` · ${e.invoice_number}` : ""}
                        </TableCell>
                        <TableCell align="right" sx={{ whiteSpace: "nowrap" }}>
                          {formatMoney(e.original_amount, e.original_currency === "VES" ? "VES" : "USD")}
                        </TableCell>
                        <TableCell align="right" sx={{ fontWeight: 600, whiteSpace: "nowrap" }}>
                          {e.installment_for_period ? (
                            <Box>
                              <div>{formatMoney(e.installment_for_period.amount_usd)}</div>
                              <Typography variant="caption" color="text.secondary">
                                Total fact. {formatMoney(e.amount_usd)}
                              </Typography>
                            </Box>
                          ) : (
                            formatMoney(e.amount_usd)
                          )}
                        </TableCell>
                        <TableCell>
                          <Button
                            size="small"
                            variant={e.receipt_s3_key ? "outlined" : "text"}
                            color={e.receipt_s3_key ? "primary" : "inherit"}
                            startIcon={e.receipt_s3_key ? <VisibilityIcon /> : <AttachFileIcon />}
                            onClick={() =>
                              setViewerTarget({
                                doctype: "Condominium Expense",
                                docname: e.name,
                                category: "expenses",
                                title: `Factura — ${e.name}`,
                                subtitle: `${e.supplier_name}${e.invoice_number ? ` · Factura ${e.invoice_number}` : ""} · ${e.expense_date}`,
                                s3Key: e.receipt_s3_key
                              })
                            }
                          >
                            {e.receipt_s3_key ? "Ver" : "Adjuntar"}
                          </Button>
                        </TableCell>
                        <TableCell>
                          <Stack spacing={0.5}>
                            <Stack direction="row" spacing={0.5} flexWrap="wrap" useFlexGap>
                              {settledLabel && (
                                <Chip
                                  size="small"
                                  label={`Cierre ${settledLabel}`}
                                  color="primary"
                                  variant="outlined"
                                />
                              )}
                              <Chip
                                size="small"
                                label={
                                  isCreditReimb
                                    ? "Acreditado (Saldo a Favor)"
                                    : e.payment_status || (e.payment_movement ? "Pagado" : "Por Pagar")
                                }
                                color={
                                  e.payment_status === "Pagado"
                                    ? "success"
                                    : e.payment_status === "Parcial"
                                      ? "info"
                                      : "warning"
                                }
                                variant="outlined"
                              />
                            </Stack>
                            {e.payment_status === "Parcial" && (
                              <Typography variant="caption" color="text.secondary">
                                Pag. {formatMoney(e.paid_usd)} · Pend. {formatMoney(e.outstanding_usd)}
                              </Typography>
                            )}
                          </Stack>
                        </TableCell>
                        <TableCell align="right" sx={{ whiteSpace: "nowrap" }}>
                          <Stack direction="row" spacing={0.5} justifyContent="flex-end" alignItems="center">
                            {!isCreditReimb && (
                              <Button
                                size="small"
                                startIcon={<PaymentsIcon />}
                                onClick={() => setPayExp(e)}
                              >
                                {e.payment_status === "Pagado" ? "Abonos" : "Abonos / Pagar"}
                              </Button>
                            )}
                            <Tooltip title={cancelTooltip}>
                              <span>
                                <IconButton
                                  size="small"
                                  color="error"
                                  disabled={!e.can_cancel}
                                  onClick={() => setCancelTarget(e)}
                                >
                                  <DeleteOutlineIcon fontSize="small" />
                                </IconButton>
                              </span>
                            </Tooltip>
                          </Stack>
                        </TableCell>
                      </TableRow>
                    );
                  })
                )}
              </TableBody>
            </Table>
          </TableContainer>
        )}

        {tab === 1 && (
          <Box sx={{ p: 2.5 }}>
            <Stack spacing={2}>
              <Stack direction="row" spacing={1.5} flexWrap="wrap" useFlexGap>
                <Button
                  variant="outlined"
                  startIcon={<PreviewIcon />}
                  disabled={!periodValid}
                  onClick={() => void handlePreview()}
                >
                  Calcular Vista Previa {periodKey}
                </Button>
                {preview && (
                  <>
                    <Button
                      variant="outlined"
                      color="secondary"
                      startIcon={
                        analyzingSettlement ? <CircularProgress size={16} /> : <AutoAwesomeIcon />
                      }
                      disabled={analyzingSettlement || !aiStatus?.available}
                      onClick={() => void handleAnalyzeSettlementWithAi()}
                    >
                      {analyzingSettlement ? "Analizando..." : "Analizar cierre con IA"}
                    </Button>
                    <Button
                      variant="contained"
                      color="success"
                      startIcon={<CheckCircleIcon />}
                      onClick={() => void handleEmitSettlement()}
                    >
                      Emitir Cierre Mensual ({formatMoney(preview.grand_total_usd)})
                    </Button>
                  </>
                )}
              </Stack>

              {settlementAnalysis && settlementAnalysis.period_key === periodKey.trim() && (
                <Paper
                  variant="outlined"
                  sx={{ p: 2, bgcolor: "#FAFBFD", borderColor: "#CBDDE3", borderRadius: 2 }}
                >
                  <Stack spacing={1.5}>
                    <Stack direction="row" justifyContent="space-between" alignItems="center">
                      <Stack direction="row" spacing={1} alignItems="center">
                        <AutoAwesomeIcon color="primary" fontSize="small" />
                        <Typography variant="subtitle2" fontWeight={700}>
                          Auditoría IA del Cierre {settlementAnalysis.period_key}
                        </Typography>
                      </Stack>
                      <Button
                        size="small"
                        startIcon={<ContentCopyIcon />}
                        onClick={() => {
                          void navigator.clipboard
                            ?.writeText(settlementAnalysis.executive_summary)
                            .then(() => notify("Resumen copiado al portapapeles.", "success"));
                        }}
                      >
                        Copiar resumen
                      </Button>
                    </Stack>
                    <Typography variant="body2" sx={{ whiteSpace: "pre-wrap" }}>
                      {settlementAnalysis.executive_summary}
                    </Typography>
                    {settlementAnalysis.anomalies.length > 0 && (
                      <Stack spacing={0.75}>
                        {settlementAnalysis.anomalies.map((a, idx) => (
                          <Alert key={idx} severity={a.severity} variant="outlined" sx={{ py: 0.25 }}>
                            <strong>{a.title}:</strong> {a.detail}
                          </Alert>
                        ))}
                      </Stack>
                    )}
                    {settlementAnalysis.recommendations.length > 0 && (
                      <Box>
                        <Typography variant="caption" fontWeight={700} color="text.secondary">
                          Recomendaciones antes de emitir:
                        </Typography>
                        {settlementAnalysis.recommendations.map((rec, idx) => (
                          <Typography key={idx} variant="caption" display="block" color="text.secondary">
                            • {rec}
                          </Typography>
                        ))}
                      </Box>
                    )}
                  </Stack>
                </Paper>
              )}

              {preview && (
                <>
                  <Alert severity="info" variant="outlined">
                    Prorrateables: <strong>{formatMoney(preview.common_expenses_usd)}</strong>
                    {Number(preview.extraordinary_expenses_usd || 0) > 0
                      ? ` (incl. ${formatMoney(preview.extraordinary_expenses_usd || 0)} Extraordinario)`
                      : ""}
                    {" · "}Reserva ({preview.reserve_fund_percent}%):{" "}
                    <strong>{formatMoney(preview.reserve_contribution_usd)}</strong> · Exclusivos:{" "}
                    <strong>{formatMoney(preview.exclusive_expenses_usd)}</strong> · Total:{" "}
                    <strong>{formatMoney(preview.grand_total_usd)}</strong> (
                    {formatMoney(preview.grand_total_ves, "VES")} a tasa {preview.exchange_rate_usd_ves})
                    {Number(preview.excluded_fund_expense_count || 0) > 0 && (
                      <>
                        <br />
                        Excluidos del recibo por cargo a Fondo:{" "}
                        <strong>
                          {preview.excluded_fund_expense_count} gasto(s) por{" "}
                          {formatMoney(preview.excluded_fund_expense_total_usd || 0)}
                        </strong>{" "}
                        (aparecerán de forma informativa en el PDF).
                      </>
                    )}
                    {Number(preview.deferred_installments_count || 0) > 0 && (
                      <>
                        <br />
                        Incluye <strong>{preview.deferred_installments_count} cuota(s) diferida(s)</strong>{" "}
                        correspondientes a este período.
                      </>
                    )}
                  </Alert>
                  <Table size="small">
                    <TableHead>
                      <TableRow>
                        <TableCell>Unidad</TableCell>
                        <TableCell>Propietario</TableCell>
                        <TableCell align="right">Alícuota</TableCell>
                        <TableCell align="right">Común / Extr.</TableCell>
                        <TableCell align="right">Reserva</TableCell>
                        <TableCell align="right">Exclusivo</TableCell>
                        <TableCell align="right">Total USD</TableCell>
                        <TableCell align="right">Total VES</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {preview.lines.map((l) => (
                        <TableRow key={l.unit_code}>
                          <TableCell sx={{ fontWeight: 600 }}>{l.unit_code}</TableCell>
                          <TableCell>{l.owner_snapshot || "Sin propietario"}</TableCell>
                          <TableCell align="right">{l.aliquot_percent}%</TableCell>
                          <TableCell align="right">{formatMoney(l.common_share_usd)}</TableCell>
                          <TableCell align="right">{formatMoney(l.reserve_share_usd)}</TableCell>
                          <TableCell align="right">{formatMoney(l.exclusive_charges_usd)}</TableCell>
                          <TableCell align="right" sx={{ fontWeight: 600 }}>
                            {formatMoney(l.total_usd)}
                          </TableCell>
                          <TableCell align="right">{formatMoney(l.total_ves, "VES")}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </>
              )}
            </Stack>
          </Box>
        )}

        {tab === 2 && (
          <Box>
            {notices.length > 0 && (
              <Stack
                direction="row"
                justifyContent="space-between"
                alignItems="center"
                sx={{ px: 2, py: 1.25, borderBottom: "1px solid #EEF3F6" }}
              >
                <Typography variant="caption" color="text.secondary">
                  Los PDFs permanentes se guardan en MinIO sin envío de correo y quedan disponibles
                  para descarga desde la app de propietarios.
                </Typography>
                <Button
                  size="small"
                  variant="outlined"
                  startIcon={<PictureAsPdfIcon />}
                  disabled={generatingPdfs}
                  onClick={() => void handleGenerateSettlementPdfs()}
                >
                  {generatingPdfs ? "Generando PDFs..." : "Generar PDFs del período"}
                </Button>
              </Stack>
            )}
            <TableContainer>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Aviso</TableCell>
                    <TableCell>Unidad</TableCell>
                    <TableCell>Vencimiento</TableCell>
                    <TableCell align="right">Total USD</TableCell>
                    <TableCell align="right">Pendiente USD</TableCell>
                    <TableCell>Estado</TableCell>
                    <TableCell align="right">PDF</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {notices.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={7}>Sin avisos emitidos en {periodKey}.</TableCell>
                    </TableRow>
                  ) : (
                    notices.map((n) => (
                      <TableRow key={n.name} hover>
                        <TableCell sx={{ fontWeight: 600 }}>
                          {n.period_key} · {n.unit_code || n.unit_code_snapshot || n.unit}
                        </TableCell>
                        <TableCell>{n.unit_code || n.unit_code_snapshot || n.unit}</TableCell>
                        <TableCell>{n.due_date}</TableCell>
                        <TableCell align="right">{formatMoney(n.total_usd)}</TableCell>
                        <TableCell align="right">{formatMoney(n.outstanding_usd)}</TableCell>
                        <TableCell>
                          <Chip
                            size="small"
                            label={n.status}
                            color={
                              n.status === "Pagado"
                                ? "success"
                                : n.status === "Parcial"
                                  ? "warning"
                                  : "default"
                            }
                            variant="outlined"
                          />
                        </TableCell>
                        <TableCell align="right">
                          <Button
                            size="small"
                            variant={n.pdf_s3_key ? "outlined" : "text"}
                            startIcon={<PictureAsPdfIcon />}
                            disabled={downloadingNoticeId === n.name}
                            onClick={() => void handleDownloadNoticePdf(n.name)}
                          >
                            {downloadingNoticeId === n.name ? "Generando..." : "PDF"}
                          </Button>
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </TableContainer>
          </Box>
        )}

        {tab === 3 && (
          <RecurringTemplatesTab
            templates={recurringTemplates}
            units={units}
            accounts={accounts}
            funds={funds}
            onChanged={loadData}
          />
        )}
      </Paper>

      <ExpenseFormDialog
        open={createOpen}
        periodKey={periodKey}
        units={units}
        accounts={accounts}
        funds={funds}
        onClose={() => setCreateOpen(false)}
        onCreated={loadData}
      />

      <GenerateRecurringExpensesDialog
        open={generateRecurringOpen}
        periodKey={periodKey}
        accounts={accounts}
        onClose={() => setGenerateRecurringOpen(false)}
        onGenerated={loadData}
      />

      <ExpenseDisbursementsDialog
        expense={payExp}
        accounts={accounts}
        onClose={() => setPayExp(null)}
        onUpdated={loadData}
      />

      <ReceiptViewerDialog
        target={viewerTarget}
        onClose={() => setViewerTarget(null)}
        onUpdated={loadData}
      />

      <Dialog open={Boolean(cancelTarget)} onClose={() => setCancelTarget(null)} maxWidth="xs" fullWidth>
        <DialogTitle>Anular Gasto</DialogTitle>
        <DialogContent>
          <Typography variant="body2">
            ¿Deseas anular el gasto <strong>{cancelTarget?.name}</strong> ({cancelTarget?.supplier_name},{" "}
            {cancelTarget ? formatMoney(cancelTarget.amount_usd) : ""})?
          </Typography>
          <Typography variant="caption" color="text.secondary" sx={{ mt: 1, display: "block" }}>
            Se reversará su asiento contable en ERPNext
            {cancelTarget?.charge_to_fund && cancelTarget?.exclude_from_settlement
              ? " y se restituirá el saldo contable del fondo."
              : cancelTarget?.is_reimbursement && cancelTarget?.reimbursement_mode === "Saldo a Favor"
                ? " y se descontará el Saldo a Favor acreditado a la unidad."
                : "."}
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setCancelTarget(null)} disabled={cancellingExpense}>
            Volver
          </Button>
          <Button
            color="error"
            variant="contained"
            disabled={cancellingExpense}
            onClick={() => void handleConfirmCancelExpense()}
          >
            {cancellingExpense ? "Anulando..." : "Confirmar Anulación"}
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
