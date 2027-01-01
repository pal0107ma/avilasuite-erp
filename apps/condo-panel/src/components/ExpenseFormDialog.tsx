import { useEffect, useMemo, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { joiResolver } from "@hookform/resolvers/joi";
import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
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
  MenuItem,
  Paper,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Typography
} from "@mui/material";
import AutoAwesomeIcon from "@mui/icons-material/AutoAwesome";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import { condoApi } from "../api/condoApi";
import { useNotify } from "./NotificationContext";
import { ReceiptUploadField } from "./ReceiptUploadField";
import { useCondo } from "../context/CondoContext";
import {
  createExpenseSchema,
  type CreateExpenseFormValues
} from "../schemas/condoSchemas";
import type {
  AiExpenseExtractionResponse,
  FundItem,
  TreasuryAccountItem,
  UnitItem
} from "../types/condo";
import { formatMoney, todayIso } from "../utils/formatters";

interface ExpenseFormDialogProps {
  open: boolean;
  periodKey: string;
  units: UnitItem[];
  accounts: TreasuryAccountItem[];
  funds: FundItem[];
  onClose: () => void;
  onCreated: () => Promise<void>;
}

const EMPTY_EXPENSE: CreateExpenseFormValues = {
  expense_date: todayIso(),
  expense_type: "Común",
  allocation_basis: "Alícuota",
  target_tower: "",
  target_unit: "",
  apply_reserve_fund: true,
  category: "Mantenimiento",
  description: "",
  supplier_name: "",
  invoice_number: "",
  original_currency: "USD",
  original_amount: "",
  initial_payment_mode: "Por Pagar",
  initial_payment_account: "",
  initial_payment_amount: "",
  initial_payment_date: todayIso(),
  initial_payment_exchange_rate: "",
  initial_payment_reference: "",
  charge_to_fund: false,
  fund: "",
  exclude_from_settlement: true,
  is_deferred: false,
  installment_count: 3,
  is_reimbursement: false,
  reimbursement_unit: "",
  reimbursement_person_name: "",
  reimbursement_mode: "Tesorería"
};

function advancePeriodKey(startPeriod: string, offset: number): string {
  const parts = startPeriod.split("-");
  const y = Number(parts[0]);
  const m = Number(parts[1]);
  if (!Number.isFinite(y) || !Number.isFinite(m) || m < 1 || m > 12) return startPeriod;
  const total = y * 12 + (m - 1) + offset;
  const ty = Math.floor(total / 12);
  const tm = (total % 12) + 1;
  return `${String(ty).padStart(4, "0")}-${String(tm).padStart(2, "0")}`;
}

function previewInstallments(
  totalUsd: number,
  startPeriod: string,
  count: number
): Array<{ num: number; period_key: string; amount_usd: number }> {
  if (!Number.isFinite(totalUsd) || totalUsd <= 0 || count < 2 || count > 36) return [];
  const totalCents = Math.round(totalUsd * 100);
  const baseCents = Math.floor(totalCents / count);
  const rem = totalCents - baseCents * count;
  return Array.from({ length: count }, (_, idx) => ({
    num: idx + 1,
    period_key: advancePeriodKey(startPeriod, idx),
    amount_usd: (baseCents + (idx < rem ? 1 : 0)) / 100
  }));
}

export function ExpenseFormDialog({
  open,
  periodKey,
  units,
  accounts,
  funds,
  onClose,
  onCreated
}: ExpenseFormDialogProps) {
  const { notify } = useNotify();
  const { aiStatus, context, refreshAiStatus } = useCondo();
  const [expenseFile, setExpenseFile] = useState<File | null>(null);
  const [extractingInvoice, setExtractingInvoice] = useState(false);
  const [invoiceAiInfo, setInvoiceAiInfo] = useState<AiExpenseExtractionResponse | null>(null);

  const form = useForm<CreateExpenseFormValues>({
    resolver: joiResolver(createExpenseSchema),
    mode: "onTouched",
    defaultValues: EMPTY_EXPENSE
  });

  const latestBcvRate = context?.latest_exchange_rate?.rate ?? 0;

  const activeTowers = useMemo(() => {
    const set = new Set<string>();
    for (const u of units) {
      const t = (u.tower_block || "").trim();
      if (t) set.add(t);
    }
    return Array.from(set).sort();
  }, [units]);

  const activeFunds = useMemo(() => funds.filter((f) => f.status === "Activo"), [funds]);
  const activeAccounts = useMemo(() => accounts.filter((a) => a.status === "Activa"), [accounts]);

  const expenseType = form.watch("expense_type");
  const allocationBasis = form.watch("allocation_basis");
  const originalCurrency = form.watch("original_currency");
  const originalAmount = form.watch("original_amount");
  const payMode = form.watch("initial_payment_mode");
  const payAccountId = form.watch("initial_payment_account");
  const payAmount = form.watch("initial_payment_amount");
  const payExchangeRate = form.watch("initial_payment_exchange_rate");
  const chargeToFund = form.watch("charge_to_fund");
  const excludeFromSettlement = form.watch("exclude_from_settlement");
  const isDeferred = form.watch("is_deferred");
  const installmentCount = form.watch("installment_count");
  const isReimbursement = form.watch("is_reimbursement");
  const reimbursementMode = form.watch("reimbursement_mode");

  useEffect(() => {
    if (open) {
      const today = todayIso();
      form.reset({
        ...EMPTY_EXPENSE,
        expense_date: today,
        initial_payment_date: today,
        initial_payment_exchange_rate: latestBcvRate > 0 ? String(latestBcvRate) : ""
      });
      setExpenseFile(null);
      setInvoiceAiInfo(null);
    }
  }, [open, form, latestBcvRate]);

  // Ajustar default de Fondo de Reserva al cambiar tipo de gasto
  useEffect(() => {
    if (expenseType === "Común") {
      form.setValue("apply_reserve_fund", true);
    } else {
      form.setValue("apply_reserve_fund", false);
    }
  }, [expenseType, form]);

  // Si activa reembolso en Saldo a Favor, forzar condición de pago a Por Pagar (no aplica egreso tesorería)
  useEffect(() => {
    if (isReimbursement && reimbursementMode === "Saldo a Favor" && payMode !== "Por Pagar") {
      form.setValue("initial_payment_mode", "Por Pagar");
    }
  }, [isReimbursement, reimbursementMode, payMode, form]);

  // Si marca cargo a fondo y excluye del recibo, desactivar diferimiento
  useEffect(() => {
    if (chargeToFund && excludeFromSettlement && isDeferred) {
      form.setValue("is_deferred", false);
    }
  }, [chargeToFund, excludeFromSettlement, isDeferred, form]);

  const selectedPayAccount = useMemo(
    () => activeAccounts.find((a) => a.name === payAccountId) ?? null,
    [activeAccounts, payAccountId]
  );

  const estimatedExpenseUsd = useMemo(() => {
    const amt = Number(originalAmount);
    if (!Number.isFinite(amt) || amt <= 0) return 0;
    if (originalCurrency === "USD") return amt;
    if (latestBcvRate > 0) return amt / latestBcvRate;
    return 0;
  }, [originalAmount, originalCurrency, latestBcvRate]);

  const effectivePayRate = useMemo(() => {
    const manual = Number(payExchangeRate);
    if (Number.isFinite(manual) && manual > 0) return manual;
    return latestBcvRate;
  }, [payExchangeRate, latestBcvRate]);

  const estimatedInitialUsd = useMemo(() => {
    if (payMode === "Pagado") return estimatedExpenseUsd;
    if (payMode !== "Parcial") return 0;
    const amt = Number(payAmount);
    if (!Number.isFinite(amt) || amt <= 0) return 0;
    if (!selectedPayAccount || selectedPayAccount.currency === "USD") return amt;
    return effectivePayRate > 0 ? amt / effectivePayRate : 0;
  }, [payMode, payAmount, selectedPayAccount, effectivePayRate, estimatedExpenseUsd]);

  const deferredSchedule = useMemo(() => {
    if (!isDeferred) return [];
    const cnt = Number(installmentCount);
    return previewInstallments(estimatedExpenseUsd, periodKey.trim(), cnt);
  }, [isDeferred, installmentCount, estimatedExpenseUsd, periodKey]);

  const handleExtractInvoiceWithAi = async () => {
    if (!expenseFile) return;
    setExtractingInvoice(true);
    try {
      const res = await condoApi.aiExtractExpenseInvoice(expenseFile);
      setInvoiceAiInfo(res);
      if (res.expense_date) form.setValue("expense_date", res.expense_date, { shouldValidate: true });
      if (
        res.suggested_expense_type === "Exclusivo" ||
        res.suggested_expense_type === "Común" ||
        res.suggested_expense_type === "Extraordinario"
      ) {
        form.setValue("expense_type", res.suggested_expense_type, { shouldValidate: true });
      }
      if (res.suggested_category) form.setValue("category", res.suggested_category, { shouldValidate: true });
      if (res.description) form.setValue("description", res.description, { shouldValidate: true });
      if (res.supplier_name) form.setValue("supplier_name", res.supplier_name, { shouldValidate: true });
      if (res.invoice_number) form.setValue("invoice_number", res.invoice_number, { shouldValidate: true });
      if (res.original_currency) {
        form.setValue("original_currency", res.original_currency, { shouldValidate: true });
      }
      if (res.original_amount !== null && res.original_amount > 0) {
        form.setValue("original_amount", String(res.original_amount), { shouldValidate: true });
      }
      notify("Factura analizada con IA. Revisa los datos sugeridos antes de guardar.", "info");
      void refreshAiStatus();
    } finally {
      setExtractingInvoice(false);
    }
  };

  const onSubmit = async (values: CreateExpenseFormValues) => {
    let receiptS3Key: string | undefined;
    if (expenseFile) {
      const uploaded = await condoApi.uploadAttachment(expenseFile, "expenses");
      receiptS3Key = uploaded.s3_key;
    }

    const useInlinePayment =
      !(values.is_reimbursement && values.reimbursement_mode === "Saldo a Favor") &&
      values.initial_payment_mode !== "Por Pagar";

    await condoApi.createExpense({
      period_key: periodKey.trim(),
      expense_date: values.expense_date,
      expense_type: values.expense_type,
      allocation_basis: values.expense_type === "Exclusivo" ? "Alícuota" : values.allocation_basis,
      target_tower:
        values.expense_type !== "Exclusivo" && values.allocation_basis.startsWith("Por Torre")
          ? values.target_tower
          : undefined,
      target_unit: values.expense_type === "Exclusivo" ? values.target_unit : undefined,
      apply_reserve_fund: values.expense_type === "Exclusivo" ? 0 : values.apply_reserve_fund ? 1 : 0,
      category: values.category.trim(),
      description: values.description.trim(),
      supplier_name: values.supplier_name.trim(),
      invoice_number: values.invoice_number.trim(),
      original_currency: values.original_currency,
      original_amount: Number(values.original_amount),
      charge_to_fund: values.charge_to_fund ? 1 : 0,
      fund: values.charge_to_fund && values.fund ? values.fund : undefined,
      exclude_from_settlement: values.charge_to_fund ? (values.exclude_from_settlement ? 1 : 0) : 0,
      is_deferred: values.is_deferred ? 1 : 0,
      installment_count: values.is_deferred ? Number(values.installment_count) : 1,
      is_reimbursement: values.is_reimbursement ? 1 : 0,
      reimbursement_unit: values.is_reimbursement ? values.reimbursement_unit : undefined,
      reimbursement_person_name: values.is_reimbursement
        ? values.reimbursement_person_name.trim()
        : undefined,
      reimbursement_mode: values.is_reimbursement ? values.reimbursement_mode : undefined,
      initial_payment_mode: useInlinePayment ? values.initial_payment_mode : "Por Pagar",
      ...(useInlinePayment
        ? {
            initial_payment_account: values.initial_payment_account,
            ...(values.initial_payment_mode === "Parcial"
              ? { initial_payment_amount: Number(values.initial_payment_amount) }
              : {}),
            initial_payment_date: values.initial_payment_date || values.expense_date,
            ...(selectedPayAccount?.currency === "VES" && values.initial_payment_exchange_rate
              ? { initial_payment_exchange_rate: Number(values.initial_payment_exchange_rate) }
              : {}),
            initial_payment_reference: values.initial_payment_reference.trim()
          }
        : {}),
      ...(receiptS3Key ? { receipt_s3_key: receiptS3Key } : {}),
      submit: 1
    });

    const msg =
      values.is_reimbursement && values.reimbursement_mode === "Saldo a Favor"
        ? "Gasto registrado y acreditado como Saldo a Favor a la unidad."
        : useInlinePayment && values.initial_payment_mode === "Pagado"
          ? "Gasto registrado y pagado al contado en un solo paso."
          : useInlinePayment && values.initial_payment_mode === "Parcial"
            ? "Gasto registrado con abono inicial contabilizado en Tesorería."
            : "Gasto registrado y aprobado para el período.";
    notify(msg, "success");
    onClose();
    await onCreated();
  };

  const onInvalid = () => {
    notify("Revisa los campos obligatorios resaltados en el formulario.", "warning");
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
      <form onSubmit={(e) => void form.handleSubmit(onSubmit, onInvalid)(e)} noValidate>
        <DialogTitle>Registrar Gasto — Período {periodKey}</DialogTitle>
        <DialogContent dividers>
          <Stack spacing={2.25}>
            {/* 1. Clasificación y Prorrateo */}
            <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
              <Controller
                name="expense_date"
                control={form.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Fecha del Gasto"
                    type="date"
                    fullWidth
                    InputLabelProps={{ shrink: true }}
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
              <Controller
                name="expense_type"
                control={form.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    select
                    label="Tipo de Gasto"
                    fullWidth
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  >
                    <MenuItem value="Común">Común (Ordinario)</MenuItem>
                    <MenuItem value="Extraordinario">Extraordinario (Obra / Cuota especial)</MenuItem>
                    <MenuItem value="Exclusivo">Exclusivo (1 sola unidad)</MenuItem>
                  </TextField>
                )}
              />
              {expenseType !== "Exclusivo" ? (
                <Controller
                  name="allocation_basis"
                  control={form.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      select
                      label="Criterio de Prorrateo"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    >
                      <MenuItem value="Alícuota">Alícuota general (m²)</MenuItem>
                      <MenuItem value="Partes Iguales">Partes iguales (todas)</MenuItem>
                      <MenuItem value="Por Torre (Alícuota)">Por Torre (alícuota interna)</MenuItem>
                      <MenuItem value="Por Torre (Partes Iguales)">Por Torre (partes iguales)</MenuItem>
                    </TextField>
                  )}
                />
              ) : (
                <Controller
                  name="target_unit"
                  control={form.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      select
                      label="Unidad Exclusiva"
                      fullWidth
                      required
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    >
                      {units.map((u) => (
                        <MenuItem key={u.name} value={u.name}>
                          {u.unit_code} — {u.owner_name || "Sin propietario"}
                        </MenuItem>
                      ))}
                    </TextField>
                  )}
                />
              )}
            </Stack>

            {expenseType !== "Exclusivo" && allocationBasis.startsWith("Por Torre") && (
              <Controller
                name="target_tower"
                control={form.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    select={activeTowers.length > 0}
                    label="Torre / Bloque Objetivo"
                    fullWidth
                    required
                    error={Boolean(fieldState.error)}
                    helperText={
                      fieldState.error?.message ||
                      (activeTowers.length === 0
                        ? "Ninguna unidad tiene Torre / Bloque asignada aún; configúrala en Unidades."
                        : "Solo las unidades activas de esta torre asumirán este gasto.")
                    }
                  >
                    {activeTowers.map((t) => (
                      <MenuItem key={t} value={t}>
                        Torre / Bloque {t}
                      </MenuItem>
                    ))}
                  </TextField>
                )}
              />
            )}

            {expenseType !== "Exclusivo" && (
              <Controller
                name="apply_reserve_fund"
                control={form.control}
                render={({ field }) => (
                  <FormControlLabel
                    control={
                      <Checkbox
                        size="small"
                        checked={Boolean(field.value)}
                        onChange={(e) => field.onChange(e.target.checked)}
                      />
                    }
                    label={
                      <Typography variant="body2">
                        Aplica aporte al Fondo de Reserva ({context?.condominium.reserve_fund_percent ?? 10}%)
                        {expenseType === "Extraordinario"
                          ? " — desactivado por defecto en gastos Extraordinarios"
                          : ""}
                      </Typography>
                    }
                  />
                )}
              />
            )}

            {/* 2. Datos del proveedor y monto */}
            <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
              <Controller
                name="category"
                control={form.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Categoría (ej. Mantenimiento, Servicios, Seguridad)"
                    fullWidth
                    required
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
              <Controller
                name="supplier_name"
                control={form.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Proveedor / Beneficiario"
                    fullWidth
                    required
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
              <Controller
                name="invoice_number"
                control={form.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="N° Factura / Ref."
                    fullWidth
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
            </Stack>

            <Controller
              name="description"
              control={form.control}
              render={({ field, fieldState }) => (
                <TextField
                  {...field}
                  label="Descripción"
                  fullWidth
                  required
                  error={Boolean(fieldState.error)}
                  helperText={fieldState.error?.message}
                />
              )}
            />

            <Stack direction={{ xs: "column", sm: "row" }} spacing={2} alignItems="flex-start">
              <Controller
                name="original_currency"
                control={form.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    select
                    label="Moneda"
                    sx={{ minWidth: 130 }}
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  >
                    <MenuItem value="USD">USD ($)</MenuItem>
                    <MenuItem value="VES">VES (Bs.)</MenuItem>
                  </TextField>
                )}
              />
              <Controller
                name="original_amount"
                control={form.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Monto Total de la Factura"
                    type="number"
                    fullWidth
                    required
                    error={Boolean(fieldState.error)}
                    helperText={
                      fieldState.error?.message ||
                      (originalCurrency === "VES" && estimatedExpenseUsd > 0
                        ? `Equivalente aprox.: ${formatMoney(estimatedExpenseUsd)} (tasa ${latestBcvRate})`
                        : undefined)
                    }
                  />
                )}
              />
            </Stack>

            <Divider />

            {/* 3. Condición de Pago al Registrar (1 paso) */}
            <Box>
              <Typography variant="subtitle2" fontWeight={700} gutterBottom>
                Condición de Pago al Registrar
              </Typography>
              {isReimbursement && reimbursementMode === "Saldo a Favor" ? (
                <Alert severity="info" variant="outlined">
                  Al estar marcado como <strong>Reembolso → Saldo a Favor</strong>, el gasto se liquidará
                  automáticamente acreditando el monto a la unidad del propietario (sin egreso de Tesorería).
                </Alert>
              ) : (
                <Stack spacing={1.75}>
                  <Controller
                    name="initial_payment_mode"
                    control={form.control}
                    render={({ field }) => (
                      <ToggleButtonGroup
                        exclusive
                        size="small"
                        color="primary"
                        value={field.value}
                        onChange={(_, val) => {
                          if (val) field.onChange(val);
                        }}
                      >
                        <ToggleButton value="Por Pagar">Por Pagar (pendiente)</ToggleButton>
                        <ToggleButton value="Pagado">Pagado al contado (100%)</ToggleButton>
                        <ToggleButton value="Parcial">Con inicial / Abono parcial</ToggleButton>
                      </ToggleButtonGroup>
                    )}
                  />

                  {payMode !== "Por Pagar" && (
                    <Paper variant="outlined" sx={{ p: 2, bgcolor: "#F8FAFB", borderColor: "#D8E3E8" }}>
                      <Stack spacing={2}>
                        <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                          <Controller
                            name="initial_payment_account"
                            control={form.control}
                            render={({ field, fieldState }) => (
                              <TextField
                                {...field}
                                select
                                label="Cuenta de Tesorería (Origen)"
                                fullWidth
                                required
                                error={Boolean(fieldState.error)}
                                helperText={fieldState.error?.message}
                              >
                                {activeAccounts.map((acc) => (
                                  <MenuItem key={acc.name} value={acc.name}>
                                    {acc.account_name} ({acc.currency}) — Disp.{" "}
                                    {formatMoney(acc.current_balance, acc.currency)}
                                  </MenuItem>
                                ))}
                              </TextField>
                            )}
                          />
                          {payMode === "Parcial" && (
                            <Controller
                              name="initial_payment_amount"
                              control={form.control}
                              render={({ field, fieldState }) => (
                                <TextField
                                  {...field}
                                  label={`Monto del Inicial (${selectedPayAccount?.currency || "USD"})`}
                                  type="number"
                                  fullWidth
                                  required
                                  error={Boolean(fieldState.error)}
                                  helperText={
                                    fieldState.error?.message ||
                                    (estimatedInitialUsd > 0 && estimatedExpenseUsd > 0
                                      ? `Aplica ${formatMoney(estimatedInitialUsd)} · Restaría ${formatMoney(
                                          Math.max(0, estimatedExpenseUsd - estimatedInitialUsd)
                                        )}`
                                      : undefined)
                                  }
                                />
                              )}
                            />
                          )}
                        </Stack>

                        <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                          <Controller
                            name="initial_payment_date"
                            control={form.control}
                            render={({ field, fieldState }) => (
                              <TextField
                                {...field}
                                label="Fecha del Pago"
                                type="date"
                                fullWidth
                                InputLabelProps={{ shrink: true }}
                                error={Boolean(fieldState.error)}
                                helperText={fieldState.error?.message}
                              />
                            )}
                          />
                          {selectedPayAccount?.currency === "VES" && (
                            <Controller
                              name="initial_payment_exchange_rate"
                              control={form.control}
                              render={({ field, fieldState }) => (
                                <TextField
                                  {...field}
                                  label="Tasa USD/VES del Pago"
                                  type="number"
                                  fullWidth
                                  error={Boolean(fieldState.error)}
                                  helperText={
                                    fieldState.error?.message ||
                                    (latestBcvRate > 0 ? `Tasa BCV vigente: ${latestBcvRate}` : "Requerida para cuenta VES")
                                  }
                                />
                              )}
                            />
                          )}
                          <Controller
                            name="initial_payment_reference"
                            control={form.control}
                            render={({ field }) => (
                              <TextField
                                {...field}
                                label="Referencia Bancaria (opcional)"
                                fullWidth
                              />
                            )}
                          />
                        </Stack>
                      </Stack>
                    </Paper>
                  )}
                </Stack>
              )}
            </Box>

            {/* 4. Opciones Avanzadas: Cargo a Fondo, Cuotas Diferidas, Reembolso */}
            <Accordion
              variant="outlined"
              defaultExpanded={false}
              sx={{ bgcolor: "#FAFBFD", "&:before": { display: "none" } }}
            >
              <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
                  <Typography variant="subtitle2" fontWeight={700}>
                    Casos Especiales (Fondo, Cuotas Diferidas, Reembolso)
                  </Typography>
                  {chargeToFund && <Chip size="small" color="primary" label="Cargo a Fondo" />}
                  {isDeferred && <Chip size="small" color="info" label={`Diferido (${installmentCount} cuotas)`} />}
                  {isReimbursement && <Chip size="small" color="secondary" label={`Reembolso · ${reimbursementMode}`} />}
                </Stack>
              </AccordionSummary>
              <AccordionDetails>
                <Stack spacing={2}>
                  {/* A. Cargo a Fondo */}
                  <Box>
                    <Controller
                      name="charge_to_fund"
                      control={form.control}
                      render={({ field }) => (
                        <FormControlLabel
                          control={
                            <Checkbox
                              checked={Boolean(field.value)}
                              onChange={(e) => {
                                field.onChange(e.target.checked);
                                if (e.target.checked) {
                                  form.setValue("exclude_from_settlement", true);
                                  const defRes = activeFunds.find((f) => f.is_default_reserve) || activeFunds[0];
                                  if (defRes && !form.getValues("fund")) {
                                    form.setValue("fund", defRes.name);
                                  }
                                }
                              }}
                            />
                          }
                          label="Ejecutar con cargo a un Fondo del Condominio (Fondo de Reserva / Especial)"
                        />
                      )}
                    />
                    {chargeToFund && (
                      <Stack spacing={1.25} sx={{ pl: 3, mt: 1 }}>
                        <Controller
                          name="fund"
                          control={form.control}
                          render={({ field, fieldState }) => (
                            <TextField
                              {...field}
                              select
                              size="small"
                              label="Fondo a Afectar"
                              fullWidth
                              required
                              error={Boolean(fieldState.error)}
                              helperText={fieldState.error?.message}
                            >
                              {activeFunds.map((f) => (
                                <MenuItem key={f.name} value={f.name}>
                                  {f.fund_name} ({f.fund_type}) — Saldo contable:{" "}
                                  {formatMoney(f.accounting_balance_usd)}
                                </MenuItem>
                              ))}
                            </TextField>
                          )}
                        />
                        <Controller
                          name="exclude_from_settlement"
                          control={form.control}
                          render={({ field }) => (
                            <FormControlLabel
                              control={
                                <Checkbox
                                  size="small"
                                  checked={Boolean(field.value)}
                                  onChange={(e) => field.onChange(e.target.checked)}
                                />
                              }
                              label={
                                <Typography variant="caption" color="text.secondary">
                                  No prorratear en el recibo mensual (rebaja el saldo contable del fondo y aparece
                                  solo de forma informativa $0,00 en el PDF del aviso)
                                </Typography>
                              }
                            />
                          )}
                        />
                      </Stack>
                    )}
                  </Box>

                  <Divider />

                  {/* B. Diferimiento en cuotas */}
                  <Box>
                    <Controller
                      name="is_deferred"
                      control={form.control}
                      render={({ field }) => (
                        <FormControlLabel
                          control={
                            <Checkbox
                              checked={Boolean(field.value)}
                              disabled={Boolean(chargeToFund && excludeFromSettlement)}
                              onChange={(e) => field.onChange(e.target.checked)}
                            />
                          }
                          label="Diferir el cobro a propietarios en varias cuotas mensuales (ej. obra en 3 meses)"
                        />
                      )}
                    />
                    {isDeferred && (
                      <Stack spacing={1.5} sx={{ pl: 3, mt: 1 }}>
                        <Controller
                          name="installment_count"
                          control={form.control}
                          render={({ field, fieldState }) => (
                            <TextField
                              {...field}
                              size="small"
                              label="Cantidad de Cuotas Mensuales (2 a 36)"
                              type="number"
                              sx={{ maxWidth: 260 }}
                              error={Boolean(fieldState.error)}
                              helperText={
                                fieldState.error?.message ||
                                "La factura y sus pagos al proveedor quedan consolidados en este gasto; el prorrateo se divide por mes."
                              }
                            />
                          )}
                        />
                        {deferredSchedule.length > 0 && (
                          <Paper variant="outlined" sx={{ maxHeight: 180, overflow: "auto" }}>
                            <Table size="small">
                              <TableHead>
                                <TableRow>
                                  <TableCell>Cuota</TableCell>
                                  <TableCell>Período de Cierre</TableCell>
                                  <TableCell align="right">Monto USD</TableCell>
                                </TableRow>
                              </TableHead>
                              <TableBody>
                                {deferredSchedule.map((row) => (
                                  <TableRow key={row.num}>
                                    <TableCell>
                                      {row.num}/{deferredSchedule.length}
                                    </TableCell>
                                    <TableCell>{row.period_key}</TableCell>
                                    <TableCell align="right" sx={{ fontWeight: 600 }}>
                                      {formatMoney(row.amount_usd)}
                                    </TableCell>
                                  </TableRow>
                                ))}
                              </TableBody>
                            </Table>
                          </Paper>
                        )}
                      </Stack>
                    )}
                  </Box>

                  <Divider />

                  {/* C. Reembolso a propietario / Junta */}
                  <Box>
                    <Controller
                      name="is_reimbursement"
                      control={form.control}
                      render={({ field }) => (
                        <FormControlLabel
                          control={
                            <Checkbox
                              checked={Boolean(field.value)}
                              onChange={(e) => {
                                field.onChange(e.target.checked);
                                if (e.target.checked && !form.getValues("reimbursement_mode")) {
                                  form.setValue("reimbursement_mode", "Tesorería");
                                }
                              }}
                            />
                          }
                          label="Reembolso a un propietario o miembro de la Junta (pagó de su bolsillo)"
                        />
                      )}
                    />
                    {isReimbursement && (
                      <Stack spacing={1.5} sx={{ pl: 3, mt: 1 }}>
                        <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                          <Controller
                            name="reimbursement_unit"
                            control={form.control}
                            render={({ field, fieldState }) => (
                              <TextField
                                {...field}
                                select
                                size="small"
                                label="Unidad del Propietario"
                                fullWidth
                                required
                                error={Boolean(fieldState.error)}
                                helperText={fieldState.error?.message}
                              >
                                {units.map((u) => (
                                  <MenuItem key={u.name} value={u.name}>
                                    {u.unit_code} — {u.owner_name || "Sin propietario"}
                                  </MenuItem>
                                ))}
                              </TextField>
                            )}
                          />
                          <Controller
                            name="reimbursement_mode"
                            control={form.control}
                            render={({ field, fieldState }) => (
                              <TextField
                                {...field}
                                select
                                size="small"
                                label="Modo de Reembolso"
                                fullWidth
                                required
                                error={Boolean(fieldState.error)}
                                helperText={fieldState.error?.message}
                              >
                                <MenuItem value="Tesorería">Reembolso en dinero (desde Tesorería)</MenuItem>
                                <MenuItem value="Saldo a Favor">
                                  Acreditar como Saldo a Favor a su unidad
                                </MenuItem>
                              </TextField>
                            )}
                          />
                        </Stack>
                        <Controller
                          name="reimbursement_person_name"
                          control={form.control}
                          render={({ field }) => (
                            <TextField
                              {...field}
                              size="small"
                              label="Nombre del Beneficiario (opcional; se autocompleta de la unidad)"
                              fullWidth
                            />
                          )}
                        />
                      </Stack>
                    )}
                  </Box>
                </Stack>
              </AccordionDetails>
            </Accordion>

            {/* 5. Soporte / Factura + OCR IA */}
            <ReceiptUploadField
              label="Factura del proveedor (opcional)"
              file={expenseFile}
              onChange={(f) => {
                setExpenseFile(f);
                if (!f) setInvoiceAiInfo(null);
              }}
              disabled={form.formState.isSubmitting || extractingInvoice}
            />
            {expenseFile && aiStatus?.available && (
              <Box>
                <Button
                  size="small"
                  variant="outlined"
                  startIcon={extractingInvoice ? <CircularProgress size={14} /> : <AutoAwesomeIcon />}
                  disabled={extractingInvoice || form.formState.isSubmitting}
                  onClick={() => void handleExtractInvoiceWithAi()}
                >
                  {extractingInvoice ? "Leyendo factura con IA..." : "Leer factura con IA"}
                </Button>
              </Box>
            )}
            {invoiceAiInfo && (
              <Alert
                severity={invoiceAiInfo.warnings.length > 0 ? "warning" : "info"}
                variant="outlined"
              >
                Datos pre-llenados por IA (confianza {Math.round(invoiceAiInfo.confidence * 100)}%).
                {invoiceAiInfo.warnings.length > 0 && (
                  <>
                    <br />
                    {invoiceAiInfo.warnings.join(" · ")}
                  </>
                )}
              </Alert>
            )}
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={onClose}>Cancelar</Button>
          <Button type="submit" variant="contained" disabled={form.formState.isSubmitting}>
            {form.formState.isSubmitting ? "Guardando..." : "Guardar y Aprobar"}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}
