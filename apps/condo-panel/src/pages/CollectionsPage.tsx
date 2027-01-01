import { useCallback, useEffect, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { joiResolver } from "@hookform/resolvers/joi";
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
  MenuItem,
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
  Typography
} from "@mui/material";
import AddIcon from "@mui/icons-material/Add";
import AttachFileIcon from "@mui/icons-material/AttachFile";
import AutoAwesomeIcon from "@mui/icons-material/AutoAwesome";
import CampaignIcon from "@mui/icons-material/Campaign";
import CancelIcon from "@mui/icons-material/Cancel";
import FactCheckIcon from "@mui/icons-material/FactCheck";
import VisibilityIcon from "@mui/icons-material/Visibility";
import { condoApi } from "../api/condoApi";
import {
  AiMessageDraftDialog,
  type AiMessageDraftTarget
} from "../components/AiMessageDraftDialog";
import { useNotify } from "../components/NotificationContext";
import { ReceiptUploadField } from "../components/ReceiptUploadField";
import {
  ReceiptViewerDialog,
  type ReceiptViewerTarget
} from "../components/ReceiptViewerDialog";
import { ReviewPaymentReportDialog } from "../components/ReviewPaymentReportDialog";
import { useCondo } from "../context/CondoContext";
import {
  registerPaymentSchema,
  type RegisterPaymentFormValues
} from "../schemas/condoSchemas";
import type {
  AiPaymentReceiptExtractionResponse,
  DelinquencySummaryResponse,
  OwnerPaymentReportItem,
  PaymentItem,
  TreasuryAccountItem,
  UnitItem
} from "../types/condo";
import { formatMoney, todayIso } from "../utils/formatters";

const EMPTY_PAYMENT: RegisterPaymentFormValues = {
  unit_code: "",
  payment_date: todayIso(),
  payment_method: "Zelle",
  currency: "USD",
  treasury_account: "",
  amount_original: "",
  reference_number: "",
  notes: ""
};

export function CollectionsPage() {
  const { notify } = useNotify();
  const { aiStatus, dataRefreshTick, refreshAiStatus } = useCondo();
  const [tab, setTab] = useState(0);
  const [payments, setPayments] = useState<PaymentItem[]>([]);
  const [reports, setReports] = useState<OwnerPaymentReportItem[]>([]);
  const [pendingReportsCount, setPendingReportsCount] = useState(0);
  const [reportStatusFilter, setReportStatusFilter] = useState<string>("Pendiente");
  const [reviewReport, setReviewReport] = useState<OwnerPaymentReportItem | null>(null);
  const [delinquency, setDelinquency] = useState<DelinquencySummaryResponse | null>(null);
  const [units, setUnits] = useState<UnitItem[]>([]);
  const [accounts, setAccounts] = useState<TreasuryAccountItem[]>([]);
  const [open, setOpen] = useState(false);
  const [paymentFile, setPaymentFile] = useState<File | null>(null);
  const [extractingReceipt, setExtractingReceipt] = useState(false);
  const [receiptAiInfo, setReceiptAiInfo] = useState<AiPaymentReceiptExtractionResponse | null>(null);
  const [draftTarget, setDraftTarget] = useState<AiMessageDraftTarget | null>(null);
  const [viewerTarget, setViewerTarget] = useState<ReceiptViewerTarget | null>(null);

  const {
    control,
    handleSubmit,
    reset,
    watch,
    setValue,
    formState: { isSubmitting }
  } = useForm<RegisterPaymentFormValues>({
    resolver: joiResolver(registerPaymentSchema),
    mode: "onTouched",
    defaultValues: EMPTY_PAYMENT
  });

  const selectedCurrency = watch("currency");

  const loadData = useCallback(async () => {
    const [payRes, delRes, unitRes, accRes, repRes] = await Promise.all([
      condoApi.listPayments(),
      condoApi.getDelinquencySummary(todayIso()),
      condoApi.listUnits(),
      condoApi.listTreasuryAccounts(),
      condoApi.listOwnerPaymentReports({ status: reportStatusFilter })
    ]);
    setPayments(payRes.items);
    setDelinquency(delRes);
    setUnits(unitRes.items);
    setAccounts(accRes.items);
    setReports(repRes.items);
    setPendingReportsCount(repRes.pending_count);
  }, [reportStatusFilter]);

  useEffect(() => {
    void loadData();
  }, [loadData, dataRefreshTick]);

  const handleOpen = () => {
    reset({ ...EMPTY_PAYMENT, payment_date: todayIso() });
    setPaymentFile(null);
    setReceiptAiInfo(null);
    setOpen(true);
  };

  const handleExtractReceiptWithAi = async () => {
    if (!paymentFile) return;
    setExtractingReceipt(true);
    try {
      const res = await condoApi.aiExtractPaymentReceipt(paymentFile);
      setReceiptAiInfo(res);
      if (res.payment_date) setValue("payment_date", res.payment_date, { shouldValidate: true });
      if (res.currency) setValue("currency", res.currency, { shouldValidate: true });
      const mappedMethod =
        res.payment_method === "Efectivo"
          ? res.currency === "VES"
            ? "Efectivo VES"
            : "Efectivo USD"
          : res.payment_method === "Binance" || res.payment_method === "USDT"
            ? "Transferencia"
            : res.payment_method;
      if (
        mappedMethod === "Zelle" ||
        mappedMethod === "Transferencia" ||
        mappedMethod === "Pago Móvil" ||
        mappedMethod === "Efectivo USD" ||
        mappedMethod === "Efectivo VES"
      ) {
        setValue("payment_method", mappedMethod, { shouldValidate: true });
      }
      if (res.amount_original !== null && res.amount_original > 0) {
        setValue("amount_original", String(res.amount_original), { shouldValidate: true });
      }
      if (res.reference_number) {
        setValue("reference_number", res.reference_number, { shouldValidate: true });
      }
      if (res.suggested_treasury_account) {
        setValue("treasury_account", res.suggested_treasury_account, { shouldValidate: true });
      }
      notify("Comprobante leído con IA. Selecciona la unidad y verifica antes de confirmar.", "info");
      void refreshAiStatus();
    } finally {
      setExtractingReceipt(false);
    }
  };

  const onSubmit = async (values: RegisterPaymentFormValues) => {
    let receiptS3Key: string | undefined;
    if (paymentFile) {
      const uploaded = await condoApi.uploadAttachment(paymentFile, "payments");
      receiptS3Key = uploaded.s3_key;
    }
    await condoApi.registerPayment({
      unit_code: values.unit_code,
      payment_date: values.payment_date,
      payment_method: values.payment_method,
      currency: values.currency,
      treasury_account: values.treasury_account,
      amount_original: Number(values.amount_original),
      reference_number: values.reference_number.trim(),
      notes: values.notes.trim(),
      ...(receiptS3Key ? { receipt_s3_key: receiptS3Key } : {}),
      allocation_mode: "FIFO",
      submit: 1
    });
    notify("Pago registrado e imputado FIFO correctamente.", "success");
    setPaymentFile(null);
    setOpen(false);
    await loadData();
  };

  const handleCancelPayment = async (paymentName: string) => {
    await condoApi.cancelPayment(paymentName);
    notify(`Pago ${paymentName} revertido.`, "info");
    await loadData();
  };

  return (
    <Stack spacing={3}>
      <Stack
        direction={{ xs: "column", sm: "row" }}
        justifyContent="space-between"
        alignItems={{ xs: "flex-start", sm: "center" }}
        spacing={2}
      >
        <Box>
          <Typography variant="h5" fontWeight={700}>
            Cobranza y Morosidad
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            Registro de pagos USD/VES con imputación FIFO, saldo a favor automático y control de morosidad.
          </Typography>
        </Box>
        <Stack direction="row" spacing={1.5} flexWrap="wrap" useFlexGap>
          {aiStatus?.available && (
            <Button
              variant="outlined"
              startIcon={<CampaignIcon />}
              onClick={() => setDraftTarget({ mode: "announcement" })}
            >
              Redactar Comunicado IA
            </Button>
          )}
          <Button variant="contained" startIcon={<AddIcon />} onClick={handleOpen}>
            Registrar Pago
          </Button>
        </Stack>
      </Stack>

      <Paper variant="outlined" sx={{ borderColor: "#E1E8EC" }}>
        <Tabs
          value={tab}
          onChange={(_, v: number) => setTab(v)}
          sx={{ borderBottom: "1px solid #E1E8EC", px: 2 }}
        >
          <Tab label={`Morosidad (${delinquency?.delinquent_units ?? 0} morosas)`} />
          <Tab label={`Pagos Registrados (${payments.length})`} />
          <Tab label={`Pagos por Validar (${pendingReportsCount})`} />
        </Tabs>

        {tab === 0 && delinquency && (
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Unidad</TableCell>
                  <TableCell>Propietario</TableCell>
                  <TableCell align="right">Pendiente USD</TableCell>
                  <TableCell align="right">Vencido USD</TableCell>
                  <TableCell align="right">Saldo a Favor</TableCell>
                  <TableCell align="right">Meses</TableCell>
                  <TableCell>Tramo</TableCell>
                  <TableCell align="right">Mensaje</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {delinquency.units.map((u) => (
                  <TableRow key={u.unit_code} hover>
                    <TableCell sx={{ fontWeight: 600 }}>{u.unit_code}</TableCell>
                    <TableCell>{u.owner_name || "Sin propietario"}</TableCell>
                    <TableCell align="right">{formatMoney(u.outstanding_usd)}</TableCell>
                    <TableCell align="right">{formatMoney(u.overdue_usd)}</TableCell>
                    <TableCell align="right">{formatMoney(u.credit_balance_usd)}</TableCell>
                    <TableCell align="right">{u.overdue_months}</TableCell>
                    <TableCell>
                      <Chip
                        size="small"
                        label={u.aging_bucket}
                        color={
                          u.overdue_months === 0
                            ? "success"
                            : u.overdue_months >= 3
                              ? "error"
                              : "warning"
                        }
                        variant="outlined"
                      />
                    </TableCell>
                    <TableCell align="right">
                      {Number(u.outstanding_usd) > 0 && aiStatus?.available ? (
                        <Button
                          size="small"
                          variant="outlined"
                          startIcon={<AutoAwesomeIcon />}
                          onClick={() =>
                            setDraftTarget({
                              mode: "delinquency",
                              unitCode: u.unit_code,
                              ownerName: u.owner_name,
                              outstandingUsd: u.outstanding_usd
                            })
                          }
                        >
                          Recordatorio IA
                        </Button>
                      ) : (
                        <Typography variant="caption" color="text.secondary">
                          —
                        </Typography>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        )}

        {tab === 1 && (
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Pago</TableCell>
                  <TableCell>Fecha</TableCell>
                  <TableCell>Unidad</TableCell>
                  <TableCell>Método / Ref.</TableCell>
                  <TableCell align="right">Original</TableCell>
                  <TableCell align="right">Equiv. USD</TableCell>
                  <TableCell align="right">Excedente</TableCell>
                  <TableCell>Comprobante</TableCell>
                  <TableCell align="right">Acción</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {payments.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={9}>Sin pagos registrados.</TableCell>
                  </TableRow>
                ) : (
                  payments.map((p) => (
                    <TableRow key={p.name} hover>
                      <TableCell sx={{ fontWeight: 600 }}>{p.name}</TableCell>
                      <TableCell>{p.payment_date}</TableCell>
                      <TableCell>{p.unit_code || p.unit}</TableCell>
                      <TableCell>
                        {p.payment_method}
                        {p.reference_number ? ` · ${p.reference_number}` : ""}
                      </TableCell>
                      <TableCell align="right">{formatMoney(p.amount_original, p.currency)}</TableCell>
                      <TableCell align="right" sx={{ fontWeight: 600 }}>
                        {formatMoney(p.amount_usd)}
                      </TableCell>
                      <TableCell align="right">{formatMoney(p.excess_credit_usd)}</TableCell>
                      <TableCell>
                        <Button
                          size="small"
                          variant={p.receipt_s3_key ? "outlined" : "text"}
                          color={p.receipt_s3_key ? "primary" : "inherit"}
                          startIcon={p.receipt_s3_key ? <VisibilityIcon /> : <AttachFileIcon />}
                          onClick={() =>
                            setViewerTarget({
                              doctype: "Condominium Payment",
                              docname: p.name,
                              category: "payments",
                              title: `Comprobante de Pago — ${p.name}`,
                              subtitle: `Unidad ${p.unit_code || p.unit} · ${p.payment_method}${p.reference_number ? ` · Ref. ${p.reference_number}` : ""} · ${p.payment_date}`,
                              s3Key: p.receipt_s3_key
                            })
                          }
                        >
                          {p.receipt_s3_key ? "Ver" : "Adjuntar"}
                        </Button>
                      </TableCell>
                      <TableCell align="right">
                        {p.docstatus === 1 && (
                          <Button
                            size="small"
                            color="error"
                            startIcon={<CancelIcon />}
                            onClick={() => void handleCancelPayment(p.name)}
                          >
                            Revertir
                          </Button>
                        )}
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </TableContainer>
        )}

        {tab === 2 && (
          <Box>
            <Stack
              direction="row"
              justifyContent="space-between"
              alignItems="center"
              sx={{ px: 2, py: 1.5, borderBottom: "1px solid #EEF3F6" }}
            >
              <Typography variant="body2" color="text.secondary">
                Reportes de pago total y abonos enviados desde la App de Propietarios.
              </Typography>
              <TextField
                select
                size="small"
                label="Estado"
                value={reportStatusFilter}
                onChange={(e) => setReportStatusFilter(e.target.value)}
                sx={{ width: 170 }}
              >
                <MenuItem value="Pendiente">Pendientes ({pendingReportsCount})</MenuItem>
                <MenuItem value="Aprobado">Aprobados</MenuItem>
                <MenuItem value="Rechazado">Rechazados</MenuItem>
                <MenuItem value="Revertido">Revertidos</MenuItem>
                <MenuItem value="Anulado">Retirados (Propietario)</MenuItem>
                <MenuItem value="Todos">Todos</MenuItem>
              </TextField>
            </Stack>
            <TableContainer>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Fecha Pago</TableCell>
                    <TableCell>Unidad / Propietario</TableCell>
                    <TableCell>Tipo</TableCell>
                    <TableCell>Método / Ref.</TableCell>
                    <TableCell align="right">Original</TableCell>
                    <TableCell align="right">Equiv. USD</TableCell>
                    <TableCell>Comprobante</TableCell>
                    <TableCell>Verif. IA</TableCell>
                    <TableCell>Estado</TableCell>
                    <TableCell align="right">Acción</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {reports.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={10}>
                        Sin reportes de propietarios en estado {reportStatusFilter}.
                      </TableCell>
                    </TableRow>
                  ) : (
                    reports.map((rep) => (
                      <TableRow key={rep.name} hover>
                        <TableCell>
                          {rep.payment_date || (rep.submitted_at ? rep.submitted_at.slice(0, 10) : "—")}
                        </TableCell>
                        <TableCell>
                          <Stack direction="row" spacing={0.5} alignItems="center" flexWrap="wrap">
                            <Typography variant="body2" fontWeight={600}>
                              {rep.unit_code || rep.unit_code_snapshot || rep.unit}
                            </Typography>
                            {rep.target_units && rep.target_units.length > 1 && (
                              <Chip
                                size="small"
                                label={`${rep.target_units.length} uds.`}
                                color="primary"
                                variant="outlined"
                              />
                            )}
                          </Stack>
                          <Typography variant="caption" color="text.secondary" display="block">
                            {rep.owner_name_snapshot || "Propietario"} ({rep.submitted_by_cedula})
                          </Typography>
                          {rep.target_notice_period && (
                            <Chip
                              size="small"
                              label={`Aviso ${rep.target_notice_period}`}
                              color="secondary"
                              variant="outlined"
                              sx={{ mt: 0.25 }}
                            />
                          )}
                        </TableCell>
                        <TableCell>
                          {rep.is_receipt_only ? (
                            <Chip size="small" label="Solo comprobante" color="info" variant="outlined" />
                          ) : (
                            rep.payment_type
                          )}
                        </TableCell>
                        <TableCell>
                          {rep.is_receipt_only ? (
                            <Typography variant="caption" color="text.secondary">
                              Por leer al validar
                            </Typography>
                          ) : (
                            <>
                              {rep.payment_method || "—"}
                              {rep.reference_number ? ` · ${rep.reference_number}` : ""}
                              {rep.treasury_account_name ? (
                                <Typography variant="caption" color="text.secondary" display="block">
                                  {rep.treasury_account_name}
                                </Typography>
                              ) : null}
                            </>
                          )}
                        </TableCell>
                        <TableCell align="right">
                          {rep.is_receipt_only || !rep.amount_original
                            ? "—"
                            : formatMoney(rep.amount_original, rep.currency || "USD")}
                        </TableCell>
                        <TableCell align="right" sx={{ fontWeight: 600 }}>
                          {rep.is_receipt_only || !rep.amount_usd_estimated
                            ? "—"
                            : formatMoney(rep.amount_usd_estimated)}
                        </TableCell>
                        <TableCell>
                          {rep.receipt_s3_key ? (
                            <Button
                              size="small"
                              variant="outlined"
                              startIcon={<VisibilityIcon />}
                              onClick={() =>
                                setViewerTarget({
                                  doctype: "Owner Payment Report",
                                  docname: rep.name,
                                  category: "payments",
                                  title: `Comprobante Reportado — Unidad ${rep.unit_code || rep.unit}`,
                                  subtitle: `${rep.owner_name_snapshot || ""} (${rep.submitted_by_cedula}) · ${rep.payment_method}${rep.reference_number ? ` · Ref. ${rep.reference_number}` : ""}`,
                                  s3Key: rep.receipt_s3_key
                                })
                              }
                            >
                              Ver
                            </Button>
                          ) : (
                            <Typography variant="caption" color="text.secondary">
                              Sin adjunto
                            </Typography>
                          )}
                        </TableCell>
                        <TableCell>
                          <Chip
                            size="small"
                            label={rep.ai_match_status || "Sin analizar"}
                            color={
                              rep.ai_match_status === "Coincide"
                                ? "success"
                                : rep.ai_match_status === "Revisar"
                                  ? "warning"
                                  : "default"
                            }
                            variant="outlined"
                          />
                        </TableCell>
                        <TableCell>
                          <Chip
                            size="small"
                            label={rep.status === "Anulado" ? "Retirado" : rep.status}
                            color={
                              rep.status === "Aprobado"
                                ? "success"
                                : rep.status === "Rechazado" || rep.status === "Revertido"
                                  ? "error"
                                  : rep.status === "Pendiente"
                                    ? "warning"
                                    : "default"
                            }
                            variant="outlined"
                          />
                          {rep.approved_payments && rep.approved_payments.length > 1 ? (
                            <Typography variant="caption" color="text.secondary" display="block">
                              {rep.approved_payments.map((p) => p.payment_name).join(", ")}
                            </Typography>
                          ) : rep.approved_payment ? (
                            <Typography variant="caption" color="text.secondary" display="block">
                              {rep.approved_payment}
                            </Typography>
                          ) : null}
                          {rep.rejection_reason && (
                            <Typography variant="caption" color="error.main" display="block">
                              {rep.rejection_reason}
                            </Typography>
                          )}
                          {rep.reversal_reason && (
                            <Typography variant="caption" color="error.main" display="block">
                              {rep.reversal_reason}
                            </Typography>
                          )}
                        </TableCell>
                        <TableCell align="right">
                          {rep.status === "Pendiente" ? (
                            <Button
                              size="small"
                              variant="contained"
                              startIcon={<FactCheckIcon />}
                              onClick={() => setReviewReport(rep)}
                            >
                              Validar
                            </Button>
                          ) : (
                            <Typography variant="caption" color="text.secondary">
                              {rep.reviewed_by || "Procesado"}
                            </Typography>
                          )}
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </TableContainer>
          </Box>
        )}
      </Paper>

      <Dialog open={open} onClose={() => setOpen(false)} maxWidth="sm" fullWidth>
        <form onSubmit={(e) => void handleSubmit(onSubmit)(e)} noValidate>
          <DialogTitle>Registrar Pago de Condominio (FIFO)</DialogTitle>
          <DialogContent>
            <Stack spacing={2} sx={{ mt: 1 }}>
              <Controller
                name="unit_code"
                control={control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    select
                    label="Unidad"
                    required
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  >
                    {units.map((u) => (
                      <MenuItem key={u.name} value={u.name}>
                        {u.unit_code} — {u.owner_name || "Sin propietario"} (Debe{" "}
                        {formatMoney(u.current_balance_usd)})
                      </MenuItem>
                    ))}
                  </TextField>
                )}
              />
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="payment_date"
                  control={control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Fecha Pago"
                      type="date"
                      fullWidth
                      InputLabelProps={{ shrink: true }}
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="payment_method"
                  control={control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      select
                      label="Método"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    >
                      <MenuItem value="Zelle">Zelle</MenuItem>
                      <MenuItem value="Transferencia">Transferencia</MenuItem>
                      <MenuItem value="Pago Móvil">Pago Móvil</MenuItem>
                      <MenuItem value="Efectivo USD">Efectivo USD</MenuItem>
                      <MenuItem value="Efectivo VES">Efectivo VES</MenuItem>
                    </TextField>
                  )}
                />
              </Stack>
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="currency"
                  control={control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      select
                      label="Moneda"
                      fullWidth
                      onChange={(e) => {
                        field.onChange(e);
                        setValue("treasury_account", "", { shouldValidate: false });
                      }}
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    >
                      <MenuItem value="USD">USD</MenuItem>
                      <MenuItem value="VES">VES</MenuItem>
                    </TextField>
                  )}
                />
                <Controller
                  name="amount_original"
                  control={control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Monto Recibido"
                      type="number"
                      fullWidth
                      required
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Stack>
              <Controller
                name="treasury_account"
                control={control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    select
                    label="Cuenta Destino en Tesorería"
                    required
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  >
                    {accounts
                      .filter((a) => a.currency === selectedCurrency)
                      .map((a) => (
                        <MenuItem key={a.name} value={a.name}>
                          {a.account_name} ({a.currency})
                        </MenuItem>
                      ))}
                  </TextField>
                )}
              />
              <Controller
                name="reference_number"
                control={control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="N° de Referencia"
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
              <ReceiptUploadField
                label="Comprobante de pago (opcional)"
                file={paymentFile}
                onChange={(f) => {
                  setPaymentFile(f);
                  if (!f) setReceiptAiInfo(null);
                }}
                disabled={isSubmitting || extractingReceipt}
              />
              {paymentFile && aiStatus?.available && (
                <Box>
                  <Button
                    size="small"
                    variant="outlined"
                    startIcon={
                      extractingReceipt ? <CircularProgress size={14} /> : <AutoAwesomeIcon />
                    }
                    disabled={extractingReceipt || isSubmitting}
                    onClick={() => void handleExtractReceiptWithAi()}
                  >
                    {extractingReceipt ? "Leyendo comprobante..." : "Leer comprobante con IA"}
                  </Button>
                </Box>
              )}
              {receiptAiInfo && (
                <Alert
                  severity={receiptAiInfo.warnings.length > 0 ? "warning" : "info"}
                  variant="outlined"
                >
                  Datos pre-llenados por IA (confianza {Math.round(receiptAiInfo.confidence * 100)}%).
                  {receiptAiInfo.warnings.length > 0 && (
                    <>
                      <br />
                      {receiptAiInfo.warnings.join(" · ")}
                    </>
                  )}
                </Alert>
              )}
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setOpen(false)}>Cancelar</Button>
            <Button type="submit" variant="contained" disabled={isSubmitting}>
              Confirmar Pago
            </Button>
          </DialogActions>
        </form>
      </Dialog>

      <ReviewPaymentReportDialog
        report={reviewReport}
        accounts={accounts}
        onClose={() => setReviewReport(null)}
        onViewReceipt={(rep) =>
          setViewerTarget({
            doctype: "Owner Payment Report",
            docname: rep.name,
            category: "payments",
            title: `Comprobante Reportado — Unidad ${rep.unit_code || rep.unit}`,
            subtitle: `${rep.owner_name_snapshot || ""} (${rep.submitted_by_cedula}) · ${rep.payment_method}${rep.reference_number ? ` · Ref. ${rep.reference_number}` : ""}`,
            s3Key: rep.receipt_s3_key
          })
        }
        onProcessed={loadData}
      />

      <ReceiptViewerDialog
        target={viewerTarget}
        onClose={() => setViewerTarget(null)}
        onUpdated={loadData}
      />

      <AiMessageDraftDialog target={draftTarget} onClose={() => setDraftTarget(null)} />
    </Stack>
  );
}
