import { useEffect, useMemo, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { joiResolver } from "@hookform/resolvers/joi";
import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  MenuItem,
  Stack,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Typography
} from "@mui/material";
import { condoApi } from "../api/condoApi";
import { useCondo } from "../context/CondoContext";
import { useNotify } from "./NotificationContext";
import { ReceiptUploadField } from "./ReceiptUploadField";
import {
  custodyOperationSchema,
  type CustodyOperationFormValues
} from "../schemas/condoSchemas";
import type { TreasuryAccountItem } from "../types/condo";
import { formatMoney, todayIso } from "../utils/formatters";

interface CustodyTransferDialogProps {
  open: boolean;
  accounts: TreasuryAccountItem[];
  defaultCustodyAccountId?: string;
  onClose: () => void;
  onCompleted: () => Promise<void>;
}

const EMPTY_CUSTODY_OP: CustodyOperationFormValues = {
  operation_mode: "assign",
  custody_account: "",
  counterparty_account: "",
  movement_date: todayIso(),
  amount: "",
  exchange_rate: "",
  reference_number: "",
  notes: ""
};

export function CustodyTransferDialog({
  open,
  accounts,
  defaultCustodyAccountId,
  onClose,
  onCompleted
}: CustodyTransferDialogProps) {
  const { notify } = useNotify();
  const { context } = useCondo();
  const [receiptFile, setReceiptFile] = useState<File | null>(null);

  const form = useForm<CustodyOperationFormValues>({
    resolver: joiResolver(custodyOperationSchema),
    mode: "onTouched",
    defaultValues: EMPTY_CUSTODY_OP
  });

  const activeAccounts = useMemo(() => accounts.filter((a) => a.status === "Activa"), [accounts]);
  const custodyAccounts = useMemo(
    () => activeAccounts.filter((a) => Boolean(a.custodian_owner)),
    [activeAccounts]
  );

  const latestBcvRate = context?.latest_exchange_rate?.rate ?? 0;

  const mode = form.watch("operation_mode");
  const custodyAccId = form.watch("custody_account");
  const counterpartyAccId = form.watch("counterparty_account");
  const amountVal = form.watch("amount");
  const rateVal = form.watch("exchange_rate");

  const selectedCustody = useMemo(
    () => custodyAccounts.find((a) => a.name === custodyAccId) ?? null,
    [custodyAccounts, custodyAccId]
  );
  const selectedCounterparty = useMemo(
    () => activeAccounts.find((a) => a.name === counterpartyAccId) ?? null,
    [activeAccounts, counterpartyAccId]
  );

  const counterpartyOptions = useMemo(
    () => activeAccounts.filter((a) => a.name !== custodyAccId),
    [activeAccounts, custodyAccId]
  );

  const isConversion = Boolean(
    mode !== "direct_income" &&
      selectedCustody &&
      selectedCounterparty &&
      selectedCustody.currency !== selectedCounterparty.currency
  );

  const sourceCurrency = useMemo(() => {
    if (mode === "assign") return selectedCounterparty?.currency || selectedCustody?.currency || "USD";
    return selectedCustody?.currency || "USD";
  }, [mode, selectedCounterparty, selectedCustody]);

  const estimatedDestinationAmount = useMemo(() => {
    if (!isConversion || !selectedCustody || !selectedCounterparty) return null;
    const amt = Number(amountVal);
    const r = Number(rateVal) || latestBcvRate;
    if (!Number.isFinite(amt) || amt <= 0 || !Number.isFinite(r) || r <= 0) return null;
    const srcCur = mode === "assign" ? selectedCounterparty.currency : selectedCustody.currency;
    const dstCur = mode === "assign" ? selectedCustody.currency : selectedCounterparty.currency;
    const converted = srcCur === "USD" && dstCur === "VES" ? amt * r : amt / r;
    return { amount: converted, currency: dstCur };
  }, [isConversion, selectedCustody, selectedCounterparty, amountVal, rateVal, latestBcvRate, mode]);

  useEffect(() => {
    if (!open) return;
    const fallbackCustody = defaultCustodyAccountId || custodyAccounts[0]?.name || "";
    const fallbackCounter =
      activeAccounts.find((a) => a.name !== fallbackCustody && !a.custodian_owner)?.name ||
      activeAccounts.find((a) => a.name !== fallbackCustody)?.name ||
      "";
    form.reset({
      ...EMPTY_CUSTODY_OP,
      custody_account: fallbackCustody,
      counterparty_account: fallbackCounter,
      movement_date: todayIso(),
      exchange_rate: latestBcvRate > 0 ? String(latestBcvRate) : ""
    });
    setReceiptFile(null);
  }, [open, defaultCustodyAccountId, custodyAccounts, activeAccounts, latestBcvRate, form]);

  const onSubmit = async (values: CustodyOperationFormValues) => {
    let receiptS3Key: string | undefined;
    if (receiptFile) {
      const uploaded = await condoApi.uploadAttachment(receiptFile, "treasury");
      receiptS3Key = uploaded.s3_key;
    }

    const numAmount = Number(values.amount);
    const custodianLabel = selectedCustody?.custodian_owner_name || selectedCustody?.account_name || "";

    if (values.operation_mode === "direct_income") {
      await condoApi.createTreasuryMovement({
        movement_type: "Ingreso",
        movement_date: values.movement_date,
        destination_account: values.custody_account,
        destination_amount: numAmount,
        reference_number: values.reference_number.trim(),
        notes: values.notes.trim() || `Entrega directa en custodia a ${custodianLabel}`,
        ...(receiptS3Key ? { receipt_s3_key: receiptS3Key } : {}),
        submit: 1
      });
      notify(`Ingreso directo registrado en custodia (${custodianLabel}).`, "success");
    } else {
      const isAssign = values.operation_mode === "assign";
      const srcId = isAssign ? values.counterparty_account : values.custody_account;
      const dstId = isAssign ? values.custody_account : values.counterparty_account;
      const movType = isConversion ? "Conversión" : "Transferencia";
      const defaultNote = isAssign
        ? `Entrega de efectivo en custodia a ${custodianLabel}`
        : `Devolución de custodia desde ${custodianLabel}`;

      await condoApi.createTreasuryMovement({
        movement_type: movType,
        movement_date: values.movement_date,
        source_account: srcId,
        source_amount: numAmount,
        destination_account: dstId,
        exchange_rate: isConversion && values.exchange_rate ? Number(values.exchange_rate) : 0,
        reference_number: values.reference_number.trim(),
        notes: values.notes.trim() || defaultNote,
        ...(receiptS3Key ? { receipt_s3_key: receiptS3Key } : {}),
        submit: 1
      });
      notify(
        isAssign
          ? `Efectivo asignado en custodia a ${custodianLabel}.`
          : `Devolución de custodia registrada desde ${custodianLabel}.`,
        "success"
      );
    }

    setReceiptFile(null);
    onClose();
    await onCompleted();
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <form onSubmit={(e) => void form.handleSubmit(onSubmit)(e)} noValidate>
        <DialogTitle>Entregar / Devolver Custodia de Propietario</DialogTitle>
        <DialogContent dividers>
          {custodyAccounts.length === 0 ? (
            <Alert severity="info" variant="outlined">
              Aún no tienes cuentas asignadas a un propietario custodio. Crea o edita una cuenta tipo{" "}
              <strong>Custodia Terceros</strong> o <strong>Caja</strong> y selecciona al propietario custodio.
            </Alert>
          ) : (
            <Stack spacing={2}>
              <Controller
                name="operation_mode"
                control={form.control}
                render={({ field }) => (
                  <ToggleButtonGroup
                    exclusive
                    fullWidth
                    size="small"
                    color="primary"
                    value={field.value}
                    onChange={(_, val) => {
                      if (val) field.onChange(val);
                    }}
                  >
                    <ToggleButton value="assign">Entregar desde cuenta</ToggleButton>
                    <ToggleButton value="return">Devolver al condominio</ToggleButton>
                    <ToggleButton value="direct_income">Ingreso directo</ToggleButton>
                  </ToggleButtonGroup>
                )}
              />

              <Controller
                name="custody_account"
                control={form.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    select
                    label="Cuenta en Custodia (Propietario)"
                    fullWidth
                    required
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  >
                    {custodyAccounts.map((acc) => (
                      <MenuItem key={acc.name} value={acc.name}>
                        {acc.account_name} — {acc.custodian_owner_name} ({acc.currency}:{" "}
                        {formatMoney(acc.current_balance, acc.currency)})
                      </MenuItem>
                    ))}
                  </TextField>
                )}
              />

              {mode !== "direct_income" && (
                <Controller
                  name="counterparty_account"
                  control={form.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      select
                      label={
                        mode === "assign"
                          ? "Cuenta Origen (del Condominio)"
                          : "Cuenta Destino (del Condominio)"
                      }
                      fullWidth
                      required
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    >
                      {counterpartyOptions.map((acc) => (
                        <MenuItem key={acc.name} value={acc.name}>
                          {acc.account_name} ({acc.currency}) — Disp.{" "}
                          {formatMoney(acc.current_balance, acc.currency)}
                        </MenuItem>
                      ))}
                    </TextField>
                  )}
                />
              )}

              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="movement_date"
                  control={form.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Fecha"
                      type="date"
                      fullWidth
                      InputLabelProps={{ shrink: true }}
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="amount"
                  control={form.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label={`Monto (${sourceCurrency})`}
                      type="number"
                      fullWidth
                      required
                      error={Boolean(fieldState.error)}
                      helperText={
                        fieldState.error?.message ||
                        (estimatedDestinationAmount
                          ? `Recibe aprox.: ${formatMoney(
                              estimatedDestinationAmount.amount,
                              estimatedDestinationAmount.currency
                            )}`
                          : undefined)
                      }
                    />
                  )}
                />
              </Stack>

              {isConversion && (
                <Controller
                  name="exchange_rate"
                  control={form.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Tasa de Conversión (VES por USD)"
                      type="number"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={
                        fieldState.error?.message ||
                        (latestBcvRate > 0
                          ? `Tasa BCV vigente: ${latestBcvRate} (se registrará como Conversión automática)`
                          : "Se registrará como Conversión USD ↔ VES")
                      }
                    />
                  )}
                />
              )}

              <Controller
                name="reference_number"
                control={form.control}
                render={({ field }) => (
                  <TextField
                    {...field}
                    label="Referencia / N° Recibo de Entrega (opcional)"
                    fullWidth
                  />
                )}
              />

              <Controller
                name="notes"
                control={form.control}
                render={({ field }) => (
                  <TextField
                    {...field}
                    label="Concepto / Observaciones (visible para el propietario en Mi Custodia)"
                    placeholder="Ej. Efectivo asignado para compras menores de diciembre"
                    multiline
                    minRows={2}
                    fullWidth
                  />
                )}
              />

              <ReceiptUploadField
                label="Soporte / Recibo firmado (opcional)"
                file={receiptFile}
                onChange={setReceiptFile}
                disabled={form.formState.isSubmitting}
              />

              {selectedCustody && (
                <Typography variant="caption" color="text.secondary">
                  Este movimiento aparecerá automáticamente en la pestaña <strong>Mi Custodia</strong> de{" "}
                  <strong>{selectedCustody.custodian_owner_name}</strong> ({selectedCustody.custodian_owner_cedula})
                  y se contabilizará en ERPNext.
                </Typography>
              )}
            </Stack>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={onClose}>Cancelar</Button>
          {custodyAccounts.length > 0 && (
            <Button type="submit" variant="contained" disabled={form.formState.isSubmitting}>
              {form.formState.isSubmitting ? "Registrando..." : "Confirmar Movimiento"}
            </Button>
          )}
        </DialogActions>
      </form>
    </Dialog>
  );
}
