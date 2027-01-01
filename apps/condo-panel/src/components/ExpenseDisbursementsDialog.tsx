import { useCallback, useEffect, useMemo, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { joiResolver } from "@hookform/resolvers/joi";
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
  FormControlLabel,
  LinearProgress,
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
import AttachFileIcon from "@mui/icons-material/AttachFile";
import CancelIcon from "@mui/icons-material/Cancel";
import PaymentsIcon from "@mui/icons-material/Payments";
import VisibilityIcon from "@mui/icons-material/Visibility";
import { condoApi } from "../api/condoApi";
import { useCondo } from "../context/CondoContext";
import {
  payExpenseSchema,
  type PayExpenseFormValues
} from "../schemas/condoSchemas";
import type {
  ExpenseDisbursementsResponse,
  ExpenseItem,
  TreasuryAccountItem
} from "../types/condo";
import { formatMoney, todayIso } from "../utils/formatters";
import { useNotify } from "./NotificationContext";
import { ReceiptUploadField } from "./ReceiptUploadField";
import { ReceiptViewerDialog, type ReceiptViewerTarget } from "./ReceiptViewerDialog";

interface ExpenseDisbursementsDialogProps {
  expense: ExpenseItem | null;
  accounts: TreasuryAccountItem[];
  onClose: () => void;
  onUpdated: () => Promise<void> | void;
}

export function ExpenseDisbursementsDialog({
  expense,
  accounts,
  onClose,
  onUpdated
}: ExpenseDisbursementsDialogProps) {
  const { notify } = useNotify();
  const { context } = useCondo();
  const bcvRate = context?.latest_exchange_rate?.rate ?? 0;

  const [data, setData] = useState<ExpenseDisbursementsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [receiptFile, setReceiptFile] = useState<File | null>(null);
  const [cancellingName, setCancellingName] = useState<string | null>(null);
  const [viewerTarget, setViewerTarget] = useState<ReceiptViewerTarget | null>(null);
  const [settleInVesFull, setSettleInVesFull] = useState(false);

  const form = useForm<PayExpenseFormValues>({
    resolver: joiResolver(payExpenseSchema),
    mode: "onTouched",
    defaultValues: {
      treasury_account: "",
      amount: "",
      movement_date: todayIso(),
      exchange_rate: "",
      reference_number: "",
      notes: ""
    }
  });

  const selectedAccountId = form.watch("treasury_account");
  const watchedAmount = form.watch("amount");
  const watchedRate = form.watch("exchange_rate");

  const selectedAccount = useMemo(
    () => accounts.find((a) => a.name === selectedAccountId) ?? null,
    [accounts, selectedAccountId]
  );

  const loadDisbursements = useCallback(async () => {
    if (!expense) return;
    setLoading(true);
    try {
      const res = await condoApi.listExpenseDisbursements(expense.name);
      setData(res);
    } finally {
      setLoading(false);
    }
  }, [expense]);

  useEffect(() => {
    if (!expense) {
      setData(null);
      setReceiptFile(null);
      return;
    }
    form.reset({
      treasury_account: "",
      amount: "",
      movement_date: todayIso(),
      exchange_rate: "",
      reference_number: expense.invoice_number || "",
      notes: ""
    });
    setReceiptFile(null);
    setSettleInVesFull(false);
    void loadDisbursements();
  }, [expense, form, loadDisbursements]);

  const expSummary = data?.expense;
  const outstandingUsd = expSummary?.outstanding_usd ?? expense?.outstanding_usd ?? 0;
  const totalUsd = expSummary?.amount_usd ?? expense?.amount_usd ?? 0;
  const paidUsd = expSummary?.paid_usd ?? expense?.paid_usd ?? 0;
  const paymentStatus = expSummary?.payment_status ?? expense?.payment_status ?? "Por Pagar";
  const progressPct = totalUsd > 0 ? Math.min(100, Math.round((paidUsd / totalUsd) * 100)) : 0;

  const effectiveRate = Number(watchedRate) > 0 ? Number(watchedRate) : bcvRate;
  const previewUsdEquivalent = useMemo(() => {
    const amt = Number(watchedAmount);
    if (!selectedAccount || !Number.isFinite(amt) || amt <= 0) return null;
    if (selectedAccount.currency === "USD") return amt;
    if (effectiveRate > 0) return amt / effectiveRate;
    return null;
  }, [selectedAccount, watchedAmount, effectiveRate]);

  const handleFillRemaining = () => {
    if (!selectedAccount || outstandingUsd <= 0) return;
    if (selectedAccount.currency === "USD") {
      form.setValue("amount", outstandingUsd.toFixed(2), { shouldValidate: true });
      return;
    }
    if (effectiveRate > 0) {
      form.setValue("amount", (outstandingUsd * effectiveRate).toFixed(2), { shouldValidate: true });
    } else {
      notify("Ingresa o registra una tasa USD/VES para calcular el monto restante en VES.", "warning");
    }
  };

  const isVesInvoice = (expSummary?.original_currency ?? expense?.original_currency) === "VES";
  const canUseVesFxSettlement = isVesInvoice && selectedAccount?.currency === "VES";
  const fxDiffPreviewUsd = useMemo(() => {
    if (!canUseVesFxSettlement || !settleInVesFull || previewUsdEquivalent === null) return null;
    return Math.round((outstandingUsd - previewUsdEquivalent) * 100) / 100;
  }, [canUseVesFxSettlement, settleInVesFull, previewUsdEquivalent, outstandingUsd]);

  const onSubmitDisbursement = async (values: PayExpenseFormValues) => {
    if (!expense) return;
    let receiptS3Key: string | undefined;
    if (receiptFile) {
      const uploaded = await condoApi.uploadAttachment(receiptFile, "treasury");
      receiptS3Key = uploaded.s3_key;
    }
    await condoApi.payExpense({
      expense_name: expense.name,
      treasury_account: values.treasury_account,
      amount: Number(values.amount),
      movement_date: values.movement_date,
      ...(values.exchange_rate ? { exchange_rate: Number(values.exchange_rate) } : {}),
      reference_number: values.reference_number.trim(),
      notes: values.notes.trim(),
      ...(receiptS3Key ? { receipt_s3_key: receiptS3Key } : {}),
      ...(canUseVesFxSettlement && settleInVesFull ? { settle_in_ves_full: 1 } : {})
    });
    notify("Abono registrado correctamente.", "success");
    setReceiptFile(null);
    setSettleInVesFull(false);
    form.reset({
      treasury_account: "",
      amount: "",
      movement_date: todayIso(),
      exchange_rate: "",
      reference_number: expense.invoice_number || "",
      notes: ""
    });
    await Promise.all([loadDisbursements(), onUpdated()]);
  };

  const handleCancelDisbursement = async (movementName: string) => {
    if (!window.confirm(`¿Revertir el abono ${movementName}? Se devolverá el saldo a la cuenta y se recalculará el pendiente de la factura.`)) {
      return;
    }
    setCancellingName(movementName);
    try {
      await condoApi.cancelTreasuryMovement(movementName);
      notify(`Abono ${movementName} revertido.`, "info");
      await Promise.all([loadDisbursements(), onUpdated()]);
    } finally {
      setCancellingName(null);
    }
  };

  return (
    <>
      <Dialog open={Boolean(expense)} onClose={onClose} maxWidth="md" fullWidth>
        <DialogTitle>
          <Stack
            direction={{ xs: "column", sm: "row" }}
            justifyContent="space-between"
            alignItems={{ xs: "flex-start", sm: "center" }}
            spacing={1}
          >
            <Box>
              <Typography variant="h6" fontWeight={700}>
                Abonos y Pagos — {expense?.name}
              </Typography>
              <Typography variant="caption" color="text.secondary">
                {expense?.supplier_name}
                {expense?.invoice_number ? ` · Factura ${expense.invoice_number}` : ""} ·{" "}
                {expense?.expense_date}
              </Typography>
            </Box>
            <Chip
              size="small"
              label={paymentStatus}
              color={
                paymentStatus === "Pagado"
                  ? "success"
                  : paymentStatus === "Parcial"
                    ? "info"
                    : "warning"
              }
            />
          </Stack>
        </DialogTitle>

        <DialogContent dividers>
          <Stack spacing={2.5}>
            <Box
              sx={{
                p: 2,
                borderRadius: 1.5,
                bgcolor: "#F7FAFC",
                border: "1px solid #E1E8EC"
              }}
            >
              <Stack
                direction={{ xs: "column", sm: "row" }}
                justifyContent="space-between"
                spacing={1.5}
                sx={{ mb: 1 }}
              >
                <Typography variant="body2">
                  Total Factura: <strong>{formatMoney(totalUsd)}</strong>
                </Typography>
                <Typography variant="body2" color="success.main">
                  Pagado: <strong>{formatMoney(paidUsd)}</strong>
                </Typography>
                <Typography variant="body2" color={outstandingUsd > 0 ? "warning.dark" : "text.secondary"}>
                  Pendiente: <strong>{formatMoney(outstandingUsd)}</strong>
                </Typography>
              </Stack>
              <LinearProgress
                variant="determinate"
                value={progressPct}
                color={paymentStatus === "Pagado" ? "success" : "primary"}
                sx={{ height: 8, borderRadius: 4 }}
              />
            </Box>

            <Box>
              <Typography variant="subtitle2" fontWeight={700} sx={{ mb: 1 }}>
                Historial de Abonos ({data?.items.length ?? 0})
              </Typography>
              {loading && !data ? (
                <Stack alignItems="center" sx={{ py: 3 }}>
                  <CircularProgress size={24} />
                </Stack>
              ) : (
                <TableContainer sx={{ border: "1px solid #E1E8EC", borderRadius: 1.5 }}>
                  <Table size="small">
                    <TableHead>
                      <TableRow>
                        <TableCell>Fecha</TableCell>
                        <TableCell>Cuenta</TableCell>
                        <TableCell align="right">Monto Pagado</TableCell>
                        <TableCell align="right">Tasa</TableCell>
                        <TableCell align="right">Equiv. USD</TableCell>
                        <TableCell>Soporte</TableCell>
                        <TableCell align="right">Acción</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {!data || data.items.length === 0 ? (
                        <TableRow>
                          <TableCell colSpan={7}>
                            Aún no se han registrado abonos para esta factura.
                          </TableCell>
                        </TableRow>
                      ) : (
                        data.items.map((item) => (
                          <TableRow
                            key={item.name}
                            sx={{ opacity: item.docstatus === 2 ? 0.55 : 1 }}
                          >
                            <TableCell>
                              <Typography variant="body2">{item.movement_date}</Typography>
                              <Typography variant="caption" color="text.secondary">
                                {item.name}
                                {item.reference_number ? ` · ${item.reference_number}` : ""}
                              </Typography>
                            </TableCell>
                            <TableCell>{item.source_account_name || item.source_account}</TableCell>
                            <TableCell align="right">
                              {formatMoney(item.source_amount, item.source_currency)}
                            </TableCell>
                            <TableCell align="right">
                              {item.exchange_rate > 0 ? Number(item.exchange_rate).toFixed(4) : "—"}
                            </TableCell>
                            <TableCell align="right" sx={{ fontWeight: 600 }}>
                              {formatMoney(item.amount_usd)}
                              {item.fx_gain_loss_usd ? (
                                <Typography
                                  variant="caption"
                                  display="block"
                                  color={item.fx_gain_loss_usd > 0 ? "success.main" : "error.main"}
                                >
                                  Dif. camb.: {item.fx_gain_loss_usd > 0 ? "+" : ""}
                                  {formatMoney(item.fx_gain_loss_usd)}
                                </Typography>
                              ) : null}
                            </TableCell>
                            <TableCell>
                              <Button
                                size="small"
                                variant={item.receipt_s3_key ? "outlined" : "text"}
                                color={item.receipt_s3_key ? "primary" : "inherit"}
                                startIcon={item.receipt_s3_key ? <VisibilityIcon /> : <AttachFileIcon />}
                                onClick={() =>
                                  setViewerTarget({
                                    doctype: "Treasury Movement",
                                    docname: item.name,
                                    category: "treasury",
                                    title: `Comprobante de Abono — ${item.name}`,
                                    subtitle: `${item.source_account_name || item.source_account} · ${item.movement_date}`,
                                    s3Key: item.receipt_s3_key
                                  })
                                }
                              >
                                {item.receipt_s3_key ? "Ver" : "Adjuntar"}
                              </Button>
                            </TableCell>
                            <TableCell align="right">
                              {item.docstatus === 1 ? (
                                <Button
                                  size="small"
                                  color="error"
                                  startIcon={<CancelIcon />}
                                  disabled={cancellingName === item.name}
                                  onClick={() => void handleCancelDisbursement(item.name)}
                                >
                                  Revertir
                                </Button>
                              ) : (
                                <Chip size="small" label="Revertido" variant="outlined" />
                              )}
                            </TableCell>
                          </TableRow>
                        ))
                      )}
                    </TableBody>
                  </Table>
                </TableContainer>
              )}
            </Box>

            {outstandingUsd > 0 && (
              <>
                <Divider />
                <form onSubmit={(e) => void form.handleSubmit(onSubmitDisbursement)(e)} noValidate>
                  <Stack spacing={2}>
                    <Stack
                      direction={{ xs: "column", sm: "row" }}
                      justifyContent="space-between"
                      alignItems={{ xs: "flex-start", sm: "center" }}
                      spacing={1}
                    >
                      <Typography variant="subtitle2" fontWeight={700}>
                        Registrar Nuevo Abono / Pago (USD o VES)
                      </Typography>
                      <Button
                        size="small"
                        variant="outlined"
                        disabled={!selectedAccount}
                        onClick={handleFillRemaining}
                      >
                        Saldar restante ({formatMoney(outstandingUsd)})
                      </Button>
                    </Stack>

                    <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                      <Controller
                        name="treasury_account"
                        control={form.control}
                        render={({ field, fieldState }) => (
                          <TextField
                            {...field}
                            select
                            label="Cuenta de Tesorería (USD o VES)"
                            fullWidth
                            required
                            error={Boolean(fieldState.error)}
                            helperText={fieldState.error?.message}
                          >
                            {accounts.map((a) => (
                              <MenuItem key={a.name} value={a.name}>
                                {a.account_name} ({a.currency} · Disp.{" "}
                                {formatMoney(a.current_balance, a.currency)})
                              </MenuItem>
                            ))}
                          </TextField>
                        )}
                      />
                      <Controller
                        name="movement_date"
                        control={form.control}
                        render={({ field, fieldState }) => (
                          <TextField
                            {...field}
                            label="Fecha de Pago"
                            type="date"
                            sx={{ minWidth: 170 }}
                            InputLabelProps={{ shrink: true }}
                            error={Boolean(fieldState.error)}
                            helperText={fieldState.error?.message}
                          />
                        )}
                      />
                    </Stack>

                    <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                      <Controller
                        name="amount"
                        control={form.control}
                        render={({ field, fieldState }) => (
                          <TextField
                            {...field}
                            label={`Monto del Abono (${selectedAccount?.currency || "Moneda cuenta"})`}
                            type="number"
                            fullWidth
                            required
                            error={Boolean(fieldState.error)}
                            helperText={
                              fieldState.error?.message ||
                              (previewUsdEquivalent !== null && selectedAccount?.currency === "VES"
                                ? `Equivalente aproximado: ${formatMoney(previewUsdEquivalent)} (tasa ${effectiveRate.toFixed(4)})`
                                : undefined)
                            }
                          />
                        )}
                      />
                      {selectedAccount?.currency === "VES" && (
                        <Controller
                          name="exchange_rate"
                          control={form.control}
                          render={({ field, fieldState }) => (
                            <TextField
                              {...field}
                              label="Tasa USD/VES (opcional)"
                              type="number"
                              fullWidth
                              placeholder={bcvRate > 0 ? `BCV actual: ${bcvRate.toFixed(4)}` : "Ej. 940.77"}
                              error={Boolean(fieldState.error)}
                              helperText={
                                fieldState.error?.message ||
                                (bcvRate > 0
                                  ? `Vacío usa tasa BCV vigente (${bcvRate.toFixed(4)} VES/USD)`
                                  : "Ingresa tasa si no hay tasa BCV registrada")
                              }
                            />
                          )}
                        />
                      )}
                      <Controller
                        name="reference_number"
                        control={form.control}
                        render={({ field, fieldState }) => (
                          <TextField
                            {...field}
                            label="Referencia Bancaria"
                            fullWidth
                            error={Boolean(fieldState.error)}
                            helperText={fieldState.error?.message}
                          />
                        )}
                      />
                    </Stack>

                    <ReceiptUploadField
                      label="Comprobante de este abono (opcional)"
                      file={receiptFile}
                      onChange={setReceiptFile}
                      disabled={form.formState.isSubmitting}
                    />

                    {canUseVesFxSettlement && (
                      <Box>
                        <FormControlLabel
                          control={
                            <Checkbox
                              checked={settleInVesFull}
                              onChange={(e) => {
                                const checked = e.target.checked;
                                setSettleInVesFull(checked);
                                if (checked && !watchedAmount && (expSummary?.original_amount ?? expense?.original_amount)) {
                                  const origVes = Number(expSummary?.original_amount ?? expense?.original_amount ?? 0);
                                  if (origVes > 0) {
                                    form.setValue("amount", origVes.toFixed(2), { shouldValidate: true });
                                  }
                                }
                              }}
                            />
                          }
                          label="Saldar factura pactada en Bs por este monto (reconocer diferencial cambiario en 4.2.01 / 5.2.01)"
                        />
                        {settleInVesFull && fxDiffPreviewUsd !== null && (
                          <Alert
                            severity={fxDiffPreviewUsd >= 0 ? "success" : "info"}
                            variant="outlined"
                            sx={{ mt: 0.5 }}
                          >
                            Esta factura quedará en <strong>$0.00</strong>. Salida de banco:{" "}
                            <strong>{formatMoney(previewUsdEquivalent || 0)}</strong> ·{" "}
                            {fxDiffPreviewUsd >= 0
                              ? `Ganancia cambiaria (4.2.01): +${formatMoney(fxDiffPreviewUsd)}`
                              : `Pérdida cambiaria (5.2.01): ${formatMoney(Math.abs(fxDiffPreviewUsd))}`}
                          </Alert>
                        )}
                      </Box>
                    )}

                    {previewUsdEquivalent !== null &&
                      !settleInVesFull &&
                      previewUsdEquivalent > outstandingUsd + 0.01 && (
                        <Alert severity="warning">
                          El equivalente en USD ({formatMoney(previewUsdEquivalent)}) excede el saldo
                          pendiente de esta factura ({formatMoney(outstandingUsd)}).
                        </Alert>
                      )}

                    <Box>
                      <Button
                        type="submit"
                        variant="contained"
                        startIcon={<PaymentsIcon />}
                        disabled={form.formState.isSubmitting}
                      >
                        {form.formState.isSubmitting ? "Registrando abono..." : "Registrar Abono"}
                      </Button>
                    </Box>
                  </Stack>
                </form>
              </>
            )}
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={onClose}>Cerrar</Button>
        </DialogActions>
      </Dialog>

      <ReceiptViewerDialog
        target={viewerTarget}
        onClose={() => setViewerTarget(null)}
        onUpdated={loadDisbursements}
      />
    </>
  );
}
