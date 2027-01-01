import { useEffect, useMemo, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Checkbox,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  Grid,
  MenuItem,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography
} from "@mui/material";
import AutoAwesomeIcon from "@mui/icons-material/AutoAwesome";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import HighlightOffIcon from "@mui/icons-material/HighlightOff";
import OpenInNewIcon from "@mui/icons-material/OpenInNew";
import ReceiptLongIcon from "@mui/icons-material/ReceiptLong";
import VisibilityIcon from "@mui/icons-material/Visibility";
import { condoApi } from "../api/condoApi";
import { useCondo } from "../context/CondoContext";
import type {
  AiPaymentVerificationResult,
  OwnerPaymentReportItem,
  OwnerReportReviewContextResponse,
  TreasuryAccountItem
} from "../types/condo";
import { formatMoney, todayIso } from "../utils/formatters";
import { useNotify } from "./NotificationContext";

const PAYMENT_METHODS = [
  "Pago Móvil",
  "Transferencia",
  "Zelle",
  "Binance",
  "USDT",
  "Efectivo"
] as const;

interface ReviewPaymentReportDialogProps {
  report: OwnerPaymentReportItem | null;
  accounts: TreasuryAccountItem[];
  onClose: () => void;
  onViewReceipt: (report: OwnerPaymentReportItem) => void;
  onProcessed: () => Promise<void> | void;
}

interface UnitSplitDraft {
  unit_id: string;
  unit_code: string;
  balance_usd: number;
  selected: boolean;
  amount_original: string;
}

export function ReviewPaymentReportDialog({
  report,
  accounts,
  onClose,
  onViewReceipt,
  onProcessed
}: ReviewPaymentReportDialogProps) {
  const { notify } = useNotify();
  const { aiStatus, refreshAiStatus } = useCondo();

  const [mode, setMode] = useState<"approve" | "reject">("approve");
  const [context, setContext] = useState<OwnerReportReviewContextResponse | null>(null);
  const [loadingContext, setLoadingContext] = useState(false);

  // Comprobante embebido en vivo (split-view)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewType, setPreviewType] = useState<string>("");
  const [loadingPreview, setLoadingPreview] = useState(false);

  // Formulario financiero
  const [paymentDate, setPaymentDate] = useState(todayIso());
  const [paymentMethod, setPaymentMethod] = useState<string>("Pago Móvil");
  const [currency, setCurrency] = useState<"USD" | "VES">("VES");
  const [treasuryAccount, setTreasuryAccount] = useState("");
  const [amountOriginal, setAmountOriginal] = useState("");
  const [exchangeRate, setExchangeRate] = useState("");
  const [referenceNumber, setReferenceNumber] = useState("");
  const [reviewNotes, setReviewNotes] = useState("");
  const [rejectionReason, setRejectionReason] = useState("");

  // Imputación (1 unidad) y splits (multipropiedad)
  const [allocationMode, setAllocationMode] = useState<"FIFO" | "Manual">("FIFO");
  const [manualNoticeAmounts, setManualNoticeAmounts] = useState<Record<string, string>>({});
  const [unitSplits, setUnitSplits] = useState<UnitSplitDraft[]>([]);

  const [submitting, setSubmitting] = useState(false);
  const [verifyingAi, setVerifyingAi] = useState(false);
  const [aiResult, setAiResult] = useState<AiPaymentVerificationResult | null>(null);

  const activeAccounts = useMemo(
    () => accounts.filter((a) => a.status === "Activa"),
    [accounts]
  );

  // Cargar contexto (unidades, deudas, avisos abiertos, tasa BCV)
  useEffect(() => {
    if (!report) {
      setContext(null);
      return;
    }

    setMode("approve");
    const defaultCur: "USD" | "VES" =
      report.currency === "USD" || report.currency === "VES"
        ? report.currency
        : (activeAccounts[0]?.currency as "USD" | "VES") || "USD";
    const defaultAcc =
      report.treasury_account ||
      activeAccounts.find((a) => a.currency === defaultCur)?.name ||
      "";

    setPaymentDate(report.payment_date || todayIso());
    setPaymentMethod(
      report.payment_method || (defaultCur === "VES" ? "Pago Móvil" : "Zelle")
    );
    setCurrency(defaultCur);
    setTreasuryAccount(defaultAcc);
    setAmountOriginal(report.amount_original > 0 ? String(report.amount_original) : "");
    setExchangeRate(report.exchange_rate > 0 ? String(report.exchange_rate) : "");
    setReferenceNumber(report.reference_number || "");
    setReviewNotes("");
    setRejectionReason("");
    setAllocationMode("FIFO");
    setManualNoticeAmounts({});
    setAiResult(report.ai_verification || null);

    let cancelled = false;
    setLoadingContext(true);
    void condoApi
      .getOwnerReportReviewContext(report.name)
      .then((ctx) => {
        if (cancelled) return;
        setContext(ctx);
        if (!report.exchange_rate && ctx.latest_exchange_rate?.rate) {
          setExchangeRate(String(ctx.latest_exchange_rate.rate));
        }
        const drafts: UnitSplitDraft[] = ctx.units.map((u) => ({
          unit_id: u.unit_id,
          unit_code: u.unit_code,
          balance_usd: u.current_balance_usd,
          selected: u.selected_by_owner,
          amount_original: ""
        }));
        setUnitSplits(drafts);
      })
      .finally(() => {
        if (!cancelled) setLoadingContext(false);
      });

    return () => {
      cancelled = true;
    };
  }, [report, activeAccounts]);

  // Cargar imagen/PDF embebido del comprobante
  useEffect(() => {
    if (!report?.receipt_s3_key) {
      setPreviewUrl(null);
      setPreviewType("");
      return;
    }

    let cancelled = false;
    let objectUrl: string | null = null;
    setLoadingPreview(true);
    void condoApi
      .downloadAttachmentBlob(report.receipt_s3_key, false)
      .then(({ blob, contentType }) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setPreviewUrl(objectUrl);
        setPreviewType(contentType || blob.type || "");
      })
      .catch(() => {
        if (!cancelled) {
          setPreviewUrl(null);
          setPreviewType("");
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingPreview(false);
      });

    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [report?.receipt_s3_key]);

  const matchingAccounts = useMemo(
    () => activeAccounts.filter((a) => a.currency === currency),
    [activeAccounts, currency]
  );

  const selectedSplits = useMemo(
    () => unitSplits.filter((s) => s.selected),
    [unitSplits]
  );
  const isMultiproperty = selectedSplits.length > 1;
  const primaryUnitContext = useMemo(() => {
    if (!context) return null;
    const targetId = selectedSplits[0]?.unit_id || report?.unit;
    return context.units.find((u) => u.unit_id === targetId) || context.units[0] || null;
  }, [context, selectedSplits, report?.unit]);

  const estimatedUsd = useMemo(() => {
    const amt = Number(amountOriginal);
    if (!Number.isFinite(amt) || amt <= 0) return 0;
    if (currency === "USD") return amt;
    const r = Number(exchangeRate);
    if (!Number.isFinite(r) || r <= 0) return 0;
    return Number((amt / r).toFixed(2));
  }, [amountOriginal, currency, exchangeRate]);

  const splitsSum = useMemo(
    () =>
      Number(
        selectedSplits
          .reduce((acc, s) => acc + (Number(s.amount_original) || 0), 0)
          .toFixed(2)
      ),
    [selectedSplits]
  );
  const totalAmountNum = Number(amountOriginal) || 0;
  const splitsBalanced =
    !isMultiproperty ||
    (totalAmountNum > 0 && Math.abs(splitsSum - totalAmountNum) <= 0.01);

  if (!report) return null;

  const applyAiExtractionToForm = (res: AiPaymentVerificationResult) => {
    const ext = res.extracted;
    if (!ext) return;
    if (ext.payment_date) setPaymentDate(ext.payment_date);
    if (ext.currency === "USD" || ext.currency === "VES") {
      setCurrency(ext.currency);
      const suggested =
        ext.suggested_treasury_account ||
        activeAccounts.find((a) => a.currency === ext.currency)?.name ||
        "";
      if (suggested) setTreasuryAccount(suggested);
    } else if (ext.suggested_treasury_account) {
      setTreasuryAccount(ext.suggested_treasury_account);
    }
    if (ext.payment_method && PAYMENT_METHODS.includes(ext.payment_method as (typeof PAYMENT_METHODS)[number])) {
      setPaymentMethod(ext.payment_method);
    }
    if (ext.amount_original !== null && ext.amount_original > 0) {
      setAmountOriginal(String(ext.amount_original));
    }
    if (ext.reference_number) {
      setReferenceNumber(ext.reference_number);
    }
  };

  const handleVerifyWithAi = async (force = false) => {
    setVerifyingAi(true);
    try {
      const res = await condoApi.aiVerifyPaymentReport(report.name, force);
      setAiResult(res);
      applyAiExtractionToForm(res);
      notify(
        res.ai_match_status === "Coincide"
          ? "Datos extraídos del comprobante con IA. Revisa y confirma antes de contabilizar."
          : "Lectura IA completada con alertas por revisar.",
        res.ai_match_status === "Coincide" ? "success" : "warning"
      );
      void refreshAiStatus();
      await onProcessed();
    } finally {
      setVerifyingAi(false);
    }
  };

  const distributeProportionalToDebt = () => {
    if (totalAmountNum <= 0 || selectedSplits.length < 2) return;
    const totalDebt = selectedSplits.reduce((acc, s) => acc + Math.max(0, s.balance_usd), 0);
    if (totalDebt <= 0) {
      distributeEqual();
      return;
    }
    let allocated = 0;
    const selectedIds = selectedSplits.map((s) => s.unit_id);
    setUnitSplits((prev) =>
      prev.map((row) => {
        if (!row.selected) return row;
        const idx = selectedIds.indexOf(row.unit_id);
        if (idx === selectedIds.length - 1) {
          const rem = Math.max(0, Number((totalAmountNum - allocated).toFixed(2)));
          return { ...row, amount_original: rem.toFixed(2) };
        }
        const share = Number(((Math.max(0, row.balance_usd) / totalDebt) * totalAmountNum).toFixed(2));
        allocated = Number((allocated + share).toFixed(2));
        return { ...row, amount_original: share.toFixed(2) };
      })
    );
  };

  const distributeEqual = () => {
    if (totalAmountNum <= 0 || selectedSplits.length < 2) return;
    const count = selectedSplits.length;
    const base = Number((totalAmountNum / count).toFixed(2));
    const selectedIds = selectedSplits.map((s) => s.unit_id);
    setUnitSplits((prev) =>
      prev.map((row) => {
        if (!row.selected) return row;
        const idx = selectedIds.indexOf(row.unit_id);
        const val =
          idx === count - 1
            ? Number((totalAmountNum - base * (count - 1)).toFixed(2))
            : base;
        return { ...row, amount_original: val.toFixed(2) };
      })
    );
  };

  const applySuggestedTargetNotice = () => {
    const tn = context?.target_notice;
    if (!tn) return;
    setAllocationMode("Manual");
    const suggestedAmt =
      estimatedUsd > 0 ? Math.min(estimatedUsd, tn.outstanding_usd) : tn.outstanding_usd;
    setManualNoticeAmounts({ [tn.notice_id]: suggestedAmt.toFixed(2) });
  };

  const handleApprove = async () => {
    if (!treasuryAccount) {
      notify("Selecciona la cuenta destino en Tesorería.", "warning");
      return;
    }
    if (!Number.isFinite(totalAmountNum) || totalAmountNum <= 0) {
      notify("Ingresa un monto recibido mayor a cero.", "warning");
      return;
    }
    if (paymentMethod !== "Efectivo" && !referenceNumber.trim()) {
      notify("Ingresa el número de referencia del comprobante.", "warning");
      return;
    }
    if (currency === "VES" && (!Number(exchangeRate) || Number(exchangeRate) <= 0)) {
      notify("Ingresa una tasa USD/VES válida para pagos en bolívares.", "warning");
      return;
    }
    if (isMultiproperty && !splitsBalanced) {
      notify(
        `La suma distribuida (${splitsSum.toFixed(2)}) debe coincidir con el monto total (${totalAmountNum.toFixed(2)}).`,
        "warning"
      );
      return;
    }

    let manualAllocationsPayload: Array<{ notice: string; allocated_usd: number }> | undefined;
    if (!isMultiproperty && allocationMode === "Manual") {
      manualAllocationsPayload = Object.entries(manualNoticeAmounts)
        .map(([notice, raw]) => ({ notice, allocated_usd: Number(raw) }))
        .filter((x) => Number.isFinite(x.allocated_usd) && x.allocated_usd > 0);
      if (manualAllocationsPayload.length === 0) {
        notify("En modo Manual debes indicar el monto USD a imputar en al menos un aviso.", "warning");
        return;
      }
    }

    setSubmitting(true);
    try {
      const res = await condoApi.approveOwnerPaymentReport({
        report_name: report.name,
        treasury_account: treasuryAccount,
        payment_date: paymentDate,
        payment_method: paymentMethod,
        currency,
        amount_original: totalAmountNum,
        reference_number: referenceNumber.trim(),
        ...(currency === "VES" && exchangeRate ? { exchange_rate: Number(exchangeRate) } : {}),
        allocation_mode: isMultiproperty ? "FIFO" : allocationMode,
        ...(manualAllocationsPayload ? { manual_allocations: manualAllocationsPayload } : {}),
        ...(isMultiproperty
          ? {
              unit_splits: selectedSplits.map((s) => ({
                unit_id: s.unit_id,
                amount_original: Number(s.amount_original),
                allocation_mode: "FIFO" as const
              }))
            }
          : selectedSplits.length === 1 && selectedSplits[0].unit_id !== report.unit
            ? {
                unit_splits: [
                  {
                    unit_id: selectedSplits[0].unit_id,
                    amount_original: totalAmountNum,
                    allocation_mode: allocationMode,
                    ...(manualAllocationsPayload ? { manual_allocations: manualAllocationsPayload } : {})
                  }
                ]
              }
            : {}),
        review_notes: reviewNotes.trim()
      });
      const count = res.payments?.length || 1;
      notify(
        count > 1
          ? `Comprobante aprobado y distribuido en ${count} pagos contabilizados.`
          : `Comprobante aprobado y contabilizado como pago ${res.payment.name}.`,
        "success"
      );
      await onProcessed();
      onClose();
    } finally {
      setSubmitting(false);
    }
  };

  const handleReject = async () => {
    if (rejectionReason.trim().length < 5) {
      notify("Indica un motivo de rechazo de al menos 5 caracteres.", "warning");
      return;
    }
    setSubmitting(true);
    try {
      await condoApi.rejectOwnerPaymentReport(report.name, rejectionReason.trim());
      notify("Comprobante rechazado. El propietario verá el motivo para reenviar.", "info");
      await onProcessed();
      onClose();
    } finally {
      setSubmitting(false);
    }
  };

  const isPreviewImage = previewType.startsWith("image/");
  const isPreviewPdf = previewType === "application/pdf";

  return (
    <Dialog open={Boolean(report)} onClose={submitting ? undefined : onClose} maxWidth="lg" fullWidth>
      <DialogTitle>
        Validar Comprobante — {report.unit_code || report.unit_code_snapshot || report.unit}
      </DialogTitle>
      <DialogContent dividers>
        <Grid container spacing={2.5}>
          {/* Columna izquierda: Visor embebido + metadatos + IA */}
          <Grid size={{ xs: 12, md: 5 }}>
            <Stack spacing={1.75}>
              <Box sx={{ p: 1.5, borderRadius: 1.5, bgcolor: "#F5F7F8", border: "1px solid #E1E8EC" }}>
                <Stack direction="row" justifyContent="space-between" alignItems="center" spacing={1}>
                  <Typography variant="subtitle2" fontWeight={700}>
                    {report.owner_name_snapshot || "Propietario"}
                  </Typography>
                  <Chip size="small" label={report.submitted_by_cedula} variant="outlined" />
                </Stack>
                <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 0.5 }}>
                  Enviado: {report.submitted_at ? report.submitted_at.slice(0, 16) : report.payment_date || "—"}
                </Typography>
                {report.owner_notes && (
                  <Alert severity="info" variant="outlined" sx={{ mt: 1, py: 0.25 }}>
                    <Typography variant="caption">
                      <strong>Nota del propietario:</strong> {report.owner_notes}
                    </Typography>
                  </Alert>
                )}
                {context?.target_notice && (
                  <Stack
                    direction="row"
                    spacing={1}
                    alignItems="center"
                    justifyContent="space-between"
                    sx={{ mt: 1 }}
                  >
                    <Chip
                      size="small"
                      icon={<ReceiptLongIcon />}
                      color="secondary"
                      variant="outlined"
                      label={`Aviso sugerido: ${context.target_notice.period_key} (${formatMoney(
                        context.target_notice.outstanding_usd
                      )})`}
                    />
                    {!isMultiproperty && context.target_notice.outstanding_usd > 0 && (
                      <Button size="small" onClick={applySuggestedTargetNotice}>
                        Imputar aquí
                      </Button>
                    )}
                  </Stack>
                )}
              </Box>

              {/* Visor embebido */}
              <Box
                sx={{
                  borderRadius: 1.5,
                  border: "1px solid #DDE6EA",
                  bgcolor: "#FAFDFE",
                  minHeight: 300,
                  display: "flex",
                  flexDirection: "column",
                  overflow: "hidden"
                }}
              >
                <Stack
                  direction="row"
                  justifyContent="space-between"
                  alignItems="center"
                  sx={{ px: 1.5, py: 1, borderBottom: "1px solid #E5EDF1", bgcolor: "#FFFFFF" }}
                >
                  <Typography variant="caption" fontWeight={700} color="text.secondary">
                    COMPROBANTE ADJUNTO
                  </Typography>
                  <Stack direction="row" spacing={0.75}>
                    {report.receipt_s3_key && aiStatus?.available && (
                      <Button
                        size="small"
                        variant="contained"
                        color="secondary"
                        startIcon={verifyingAi ? <CircularProgress size={14} color="inherit" /> : <AutoAwesomeIcon />}
                        disabled={verifyingAi || submitting}
                        onClick={() => void handleVerifyWithAi(Boolean(aiResult))}
                      >
                        {verifyingAi
                          ? "Leyendo..."
                          : aiResult
                            ? "Re-leer con IA"
                            : "Extraer con IA"}
                      </Button>
                    )}
                    {report.receipt_s3_key && (
                      <Button
                        size="small"
                        variant="outlined"
                        startIcon={<OpenInNewIcon />}
                        onClick={() => onViewReceipt(report)}
                      >
                        Ampliar
                      </Button>
                    )}
                  </Stack>
                </Stack>

                <Box
                  sx={{
                    flexGrow: 1,
                    display: "grid",
                    placeItems: "center",
                    p: 1.5,
                    maxHeight: 420,
                    overflow: "auto"
                  }}
                >
                  {loadingPreview ? (
                    <CircularProgress size={28} />
                  ) : !report.receipt_s3_key ? (
                    <Chip label="Sin comprobante adjunto (Efectivo)" variant="outlined" />
                  ) : previewUrl && isPreviewImage ? (
                    <Box
                      component="img"
                      src={previewUrl}
                      alt="Comprobante del propietario"
                      sx={{ maxWidth: "100%", maxHeight: 380, objectFit: "contain", borderRadius: 1 }}
                    />
                  ) : previewUrl && isPreviewPdf ? (
                    <Box
                      component="iframe"
                      src={previewUrl}
                      title="Comprobante PDF"
                      sx={{ width: "100%", height: 380, border: "none", borderRadius: 1 }}
                    />
                  ) : (
                    <Button
                      variant="outlined"
                      startIcon={<VisibilityIcon />}
                      onClick={() => onViewReceipt(report)}
                    >
                      Abrir comprobante en visor
                    </Button>
                  )}
                </Box>
              </Box>

              {aiResult && (
                <Alert
                  severity={aiResult.ai_match_status === "Coincide" ? "success" : "warning"}
                  variant="outlined"
                >
                  <Stack spacing={0.5}>
                    <Typography variant="subtitle2" fontWeight={700}>
                      IA: {aiResult.ai_match_status} (confianza {Math.round((aiResult.confidence || 0) * 100)}%)
                    </Typography>
                    <Typography variant="caption">{aiResult.summary}</Typography>
                    {aiResult.discrepancies.length > 0 && (
                      <Box component="ul" sx={{ m: 0, pl: 2 }}>
                        {aiResult.discrepancies.map((d, idx) => (
                          <li key={idx}>
                            <Typography variant="caption">{d}</Typography>
                          </li>
                        ))}
                      </Box>
                    )}
                  </Stack>
                </Alert>
              )}
            </Stack>
          </Grid>

          {/* Columna derecha: Formulario de contabilización / rechazo */}
          <Grid size={{ xs: 12, md: 7 }}>
            <Stack spacing={2}>
              <Stack direction="row" spacing={1}>
                <Button
                  fullWidth
                  variant={mode === "approve" ? "contained" : "outlined"}
                  color="success"
                  startIcon={<CheckCircleIcon />}
                  onClick={() => setMode("approve")}
                  disabled={submitting}
                >
                  Aprobar y contabilizar
                </Button>
                <Button
                  fullWidth
                  variant={mode === "reject" ? "contained" : "outlined"}
                  color="error"
                  startIcon={<HighlightOffIcon />}
                  onClick={() => setMode("reject")}
                  disabled={submitting}
                >
                  Rechazar
                </Button>
              </Stack>

              <Divider />

              {mode === "approve" ? (
                <Stack spacing={2}>
                  <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                    <TextField
                      label="Fecha efectiva del pago *"
                      type="date"
                      size="small"
                      value={paymentDate}
                      onChange={(e) => setPaymentDate(e.target.value)}
                      InputLabelProps={{ shrink: true }}
                      inputProps={{ max: todayIso() }}
                      fullWidth
                    />
                    <TextField
                      select
                      label="Método de pago *"
                      size="small"
                      value={paymentMethod}
                      onChange={(e) => setPaymentMethod(e.target.value)}
                      fullWidth
                    >
                      {PAYMENT_METHODS.map((m) => (
                        <MenuItem key={m} value={m}>
                          {m}
                        </MenuItem>
                      ))}
                    </TextField>
                  </Stack>

                  <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                    <TextField
                      select
                      label="Moneda *"
                      size="small"
                      value={currency}
                      onChange={(e) => {
                        const nextCur = e.target.value as "USD" | "VES";
                        setCurrency(nextCur);
                        const match = activeAccounts.find((a) => a.currency === nextCur);
                        setTreasuryAccount(match?.name || "");
                      }}
                      sx={{ minWidth: 130 }}
                    >
                      <MenuItem value="USD">USD</MenuItem>
                      <MenuItem value="VES">VES</MenuItem>
                    </TextField>
                    <TextField
                      select
                      label="Cuenta destino en Tesorería *"
                      size="small"
                      value={treasuryAccount}
                      onChange={(e) => setTreasuryAccount(e.target.value)}
                      fullWidth
                      helperText={
                        matchingAccounts.length === 0
                          ? `No hay cuentas activas en ${currency}.`
                          : undefined
                      }
                    >
                      {matchingAccounts.map((a) => (
                        <MenuItem key={a.name} value={a.name}>
                          {a.account_name} ({a.currency})
                        </MenuItem>
                      ))}
                    </TextField>
                  </Stack>

                  <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                    <TextField
                      label={`Monto recibido (${currency}) *`}
                      type="number"
                      size="small"
                      value={amountOriginal}
                      onChange={(e) => setAmountOriginal(e.target.value)}
                      fullWidth
                      helperText={
                        currency === "VES" && estimatedUsd > 0
                          ? `Equivalente: ${formatMoney(estimatedUsd, "USD")}`
                          : undefined
                      }
                    />
                    {currency === "VES" && (
                      <TextField
                        label="Tasa USD/VES (BCV) *"
                        type="number"
                        size="small"
                        value={exchangeRate}
                        onChange={(e) => setExchangeRate(e.target.value)}
                        fullWidth
                      />
                    )}
                    <TextField
                      label={paymentMethod === "Efectivo" ? "Referencia (opcional)" : "N° Referencia *"}
                      size="small"
                      value={referenceNumber}
                      onChange={(e) => setReferenceNumber(e.target.value)}
                      fullWidth
                    />
                  </Stack>

                  {/* Selector de unidades / Multipropiedad */}
                  {loadingContext ? (
                    <Stack direction="row" spacing={1} alignItems="center">
                      <CircularProgress size={16} />
                      <Typography variant="caption" color="text.secondary">
                        Cargando unidades y avisos abiertos...
                      </Typography>
                    </Stack>
                  ) : unitSplits.length > 1 ? (
                    <Box sx={{ p: 1.5, borderRadius: 1.5, border: "1px solid #DDE6EA", bgcolor: "#FAFDFE" }}>
                      <Stack
                        direction={{ xs: "column", sm: "row" }}
                        justifyContent="space-between"
                        alignItems={{ xs: "flex-start", sm: "center" }}
                        spacing={1}
                        sx={{ mb: 1 }}
                      >
                        <Typography variant="subtitle2" fontWeight={700}>
                          Distribución por Unidad ({selectedSplits.length} seleccionada(s))
                        </Typography>
                        {isMultiproperty && (
                          <Stack direction="row" spacing={0.75}>
                            <Button size="small" variant="outlined" onClick={distributeProportionalToDebt}>
                              Prorratear deuda
                            </Button>
                            <Button size="small" variant="outlined" onClick={distributeEqual}>
                              Partes iguales
                            </Button>
                          </Stack>
                        )}
                      </Stack>
                      <TableContainer>
                        <Table size="small">
                          <TableHead>
                            <TableRow>
                              <TableCell padding="checkbox" />
                              <TableCell>Unidad</TableCell>
                              <TableCell align="right">Deuda USD</TableCell>
                              {isMultiproperty && (
                                <TableCell align="right">Monto ({currency})</TableCell>
                              )}
                            </TableRow>
                          </TableHead>
                          <TableBody>
                            {unitSplits.map((row) => (
                              <TableRow key={row.unit_id}>
                                <TableCell padding="checkbox">
                                  <Checkbox
                                    size="small"
                                    checked={row.selected}
                                    onChange={(e) =>
                                      setUnitSplits((prev) =>
                                        prev.map((item) =>
                                          item.unit_id === row.unit_id
                                            ? { ...item, selected: e.target.checked }
                                            : item
                                        )
                                      )
                                    }
                                  />
                                </TableCell>
                                <TableCell sx={{ fontWeight: 600 }}>{row.unit_code}</TableCell>
                                <TableCell align="right">{formatMoney(row.balance_usd)}</TableCell>
                                {isMultiproperty && (
                                  <TableCell align="right" sx={{ width: 150 }}>
                                    <TextField
                                      size="small"
                                      type="number"
                                      disabled={!row.selected}
                                      value={row.amount_original}
                                      onChange={(e) =>
                                        setUnitSplits((prev) =>
                                          prev.map((item) =>
                                            item.unit_id === row.unit_id
                                              ? { ...item, amount_original: e.target.value }
                                              : item
                                          )
                                        )
                                      }
                                    />
                                  </TableCell>
                                )}
                              </TableRow>
                            ))}
                          </TableBody>
                        </Table>
                      </TableContainer>
                      {isMultiproperty && (
                        <Typography
                          variant="caption"
                          color={splitsBalanced ? "success.main" : "error.main"}
                          fontWeight={700}
                          display="block"
                          sx={{ mt: 1 }}
                        >
                          Distribuido: {formatMoney(splitsSum, currency)} / Total comprobante:{" "}
                          {formatMoney(totalAmountNum, currency)}
                        </Typography>
                      )}
                    </Box>
                  ) : null}

                  {/* Modo de imputación (FIFO vs Manual) cuando es 1 unidad */}
                  {!isMultiproperty && primaryUnitContext && (
                    <Box sx={{ p: 1.5, borderRadius: 1.5, border: "1px solid #DDE6EA" }}>
                      <Stack
                        direction={{ xs: "column", sm: "row" }}
                        justifyContent="space-between"
                        alignItems={{ xs: "flex-start", sm: "center" }}
                        spacing={1}
                      >
                        <Box>
                          <Typography variant="subtitle2" fontWeight={700}>
                            Imputación a Avisos — {primaryUnitContext.unit_code}
                          </Typography>
                          <Typography variant="caption" color="text.secondary">
                            Deuda actual: {formatMoney(primaryUnitContext.current_balance_usd)} ·{" "}
                            {primaryUnitContext.open_notices.length} aviso(s) abierto(s)
                          </Typography>
                        </Box>
                        <Stack direction="row" spacing={0.75}>
                          <Button
                            size="small"
                            variant={allocationMode === "FIFO" ? "contained" : "outlined"}
                            onClick={() => setAllocationMode("FIFO")}
                          >
                            FIFO (más antiguos)
                          </Button>
                          <Button
                            size="small"
                            variant={allocationMode === "Manual" ? "contained" : "outlined"}
                            disabled={primaryUnitContext.open_notices.length === 0}
                            onClick={() => setAllocationMode("Manual")}
                          >
                            Manual
                          </Button>
                        </Stack>
                      </Stack>

                      {allocationMode === "Manual" && primaryUnitContext.open_notices.length > 0 && (
                        <TableContainer sx={{ mt: 1.25 }}>
                          <Table size="small">
                            <TableHead>
                              <TableRow>
                                <TableCell>Período</TableCell>
                                <TableCell>Vence</TableCell>
                                <TableCell align="right">Pendiente USD</TableCell>
                                <TableCell align="right">Imputar USD</TableCell>
                              </TableRow>
                            </TableHead>
                            <TableBody>
                              {primaryUnitContext.open_notices.map((n) => (
                                <TableRow key={n.notice_id}>
                                  <TableCell sx={{ fontWeight: 600 }}>
                                    {n.period_key}
                                    {context?.target_notice?.notice_id === n.notice_id && (
                                      <Chip
                                        size="small"
                                        label="Sugerido"
                                        color="secondary"
                                        variant="outlined"
                                        sx={{ ml: 0.75 }}
                                      />
                                    )}
                                  </TableCell>
                                  <TableCell>{n.due_date}</TableCell>
                                  <TableCell align="right">{formatMoney(n.outstanding_usd)}</TableCell>
                                  <TableCell align="right" sx={{ width: 140 }}>
                                    <TextField
                                      size="small"
                                      type="number"
                                      placeholder="0.00"
                                      value={manualNoticeAmounts[n.notice_id] ?? ""}
                                      onChange={(e) =>
                                        setManualNoticeAmounts((prev) => ({
                                          ...prev,
                                          [n.notice_id]: e.target.value
                                        }))
                                      }
                                    />
                                  </TableCell>
                                </TableRow>
                              ))}
                            </TableBody>
                          </Table>
                        </TableContainer>
                      )}
                    </Box>
                  )}

                  <TextField
                    label="Notas de validación (opcional)"
                    size="small"
                    multiline
                    minRows={2}
                    value={reviewNotes}
                    onChange={(e) => setReviewNotes(e.target.value)}
                    fullWidth
                  />
                </Stack>
              ) : (
                <Stack spacing={2}>
                  <Alert severity="warning" variant="outlined">
                    Al rechazar no se modificará la deuda ni la contabilidad. El propietario verá el
                    motivo en su historial y podrá subir un nuevo comprobante.
                  </Alert>
                  <TextField
                    label="Motivo de rechazo *"
                    placeholder="Ej. Comprobante borroso/ilegible, referencia no conciliada en estado de cuenta bancario."
                    size="small"
                    multiline
                    minRows={3}
                    required
                    value={rejectionReason}
                    onChange={(e) => setRejectionReason(e.target.value)}
                    fullWidth
                  />
                </Stack>
              )}
            </Stack>
          </Grid>
        </Grid>
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 2 }}>
        <Button onClick={onClose} disabled={submitting}>
          Cancelar
        </Button>
        {mode === "approve" ? (
          <Button
            variant="contained"
            color="success"
            disabled={submitting || selectedSplits.length === 0 || !splitsBalanced}
            startIcon={submitting ? <CircularProgress size={14} color="inherit" /> : <CheckCircleIcon />}
            onClick={() => void handleApprove()}
          >
            {submitting
              ? "Contabilizando..."
              : isMultiproperty
                ? `Aprobar y crear ${selectedSplits.length} pagos`
                : "Confirmar Aprobación"}
          </Button>
        ) : (
          <Button
            variant="contained"
            color="error"
            disabled={submitting || rejectionReason.trim().length < 5}
            startIcon={submitting ? <CircularProgress size={14} color="inherit" /> : <HighlightOffIcon />}
            onClick={() => void handleReject()}
          >
            {submitting ? "Rechazando..." : "Confirmar Rechazo"}
          </Button>
        )}
      </DialogActions>
    </Dialog>
  );
}
