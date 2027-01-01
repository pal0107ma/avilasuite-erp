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
  Typography
} from "@mui/material";
import { condoApi } from "../api/condoApi";
import { useNotify } from "./NotificationContext";
import { ReceiptUploadField } from "./ReceiptUploadField";
import {
  custodyHandoverSchema,
  type CustodyHandoverFormValues
} from "../schemas/condoSchemas";
import type { OwnerItem, TreasuryAccountItem } from "../types/condo";
import { formatMoney, todayIso } from "../utils/formatters";

interface CustodyHandoverDialogProps {
  account: TreasuryAccountItem | null;
  owners: OwnerItem[];
  onClose: () => void;
  onCompleted: () => Promise<void>;
}

export function CustodyHandoverDialog({
  account,
  owners,
  onClose,
  onCompleted
}: CustodyHandoverDialogProps) {
  const { notify } = useNotify();
  const [receiptFile, setReceiptFile] = useState<File | null>(null);

  const form = useForm<CustodyHandoverFormValues>({
    resolver: joiResolver(custodyHandoverSchema),
    mode: "onTouched",
    defaultValues: {
      new_custodian_owner: "",
      new_account_name: "",
      handover_date: todayIso(),
      reference_number: "",
      notes: ""
    }
  });

  const eligibleOwners = useMemo(
    () => owners.filter((o) => o.name !== account?.custodian_owner),
    [owners, account?.custodian_owner]
  );

  useEffect(() => {
    if (!account) return;
    form.reset({
      new_custodian_owner: "",
      new_account_name: "",
      handover_date: todayIso(),
      reference_number: "",
      notes: ""
    });
    setReceiptFile(null);
  }, [account, form]);

  const onSubmit = async (values: CustodyHandoverFormValues) => {
    if (!account) return;
    let receiptS3Key: string | undefined;
    if (receiptFile) {
      const uploaded = await condoApi.uploadAttachment(receiptFile, "treasury");
      receiptS3Key = uploaded.s3_key;
    }

    const res = await condoApi.handoverCustodyAccount({
      source_account_id: account.name,
      new_custodian_owner: values.new_custodian_owner,
      new_account_name: values.new_account_name.trim() || undefined,
      handover_date: values.handover_date,
      reference_number: values.reference_number.trim() || undefined,
      notes: values.notes.trim() || undefined,
      ...(receiptS3Key ? { receipt_s3_key: receiptS3Key } : {})
    });

    notify(
      `Relevo completado: se creó "${res.new_account.account_name}", se transfirió ${formatMoney(
        res.transferred_amount,
        res.currency
      )} y se cerró la cuenta anterior conservando su historial.`,
      "success"
    );
    setReceiptFile(null);
    onClose();
    await onCompleted();
  };

  return (
    <Dialog open={Boolean(account)} onClose={onClose} maxWidth="sm" fullWidth>
      <form onSubmit={(e) => void form.handleSubmit(onSubmit)(e)} noValidate>
        <DialogTitle>Relevo de Custodio (Cambio de Junta)</DialogTitle>
        <DialogContent dividers>
          {account && (
            <Stack spacing={2}>
              <Alert severity="info" variant="outlined">
                Cuenta saliente: <strong>{account.account_name}</strong> ({account.custodian_owner_name}
                {account.custodian_owner_cedula ? ` · ${account.custodian_owner_cedula}` : ""})
                <br />
                Saldo a transferir:{" "}
                <strong>{formatMoney(account.current_balance, account.currency)}</strong>
                <br />
                Este flujo crea una nueva cuenta para el custodio entrante, transfiere el saldo íntegro y
                marca la cuenta anterior como <strong>Inactiva</strong> (ambos propietarios conservan su
                propio historial sin mezclarse).
              </Alert>

              <Controller
                name="new_custodian_owner"
                control={form.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    select
                    label="Nuevo Propietario Custodio"
                    fullWidth
                    required
                    onChange={(e) => {
                      const nextId = e.target.value;
                      field.onChange(nextId);
                      const ownerObj = eligibleOwners.find((o) => o.name === nextId);
                      if (ownerObj && !form.getValues("new_account_name")) {
                        form.setValue(
                          "new_account_name",
                          `${account.account_type} ${account.currency} — ${ownerObj.full_name}`
                        );
                      }
                    }}
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  >
                    {eligibleOwners.map((o) => (
                      <MenuItem key={o.name} value={o.name}>
                        {o.full_name} {o.cedula ? `(${o.cedula})` : ""}
                      </MenuItem>
                    ))}
                  </TextField>
                )}
              />

              <Controller
                name="new_account_name"
                control={form.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Nombre de la Nueva Cuenta (opcional)"
                    fullWidth
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />

              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="handover_date"
                  control={form.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Fecha del Relevo"
                      type="date"
                      fullWidth
                      InputLabelProps={{ shrink: true }}
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="reference_number"
                  control={form.control}
                  render={({ field }) => (
                    <TextField
                      {...field}
                      label="N° Acta / Referencia (opcional)"
                      placeholder="ACTA-RELEVO-2026"
                      fullWidth
                    />
                  )}
                />
              </Stack>

              <Controller
                name="notes"
                control={form.control}
                render={({ field }) => (
                  <TextField
                    {...field}
                    label="Observaciones del Acta de Entrega"
                    multiline
                    minRows={2}
                    fullWidth
                  />
                )}
              />

              <ReceiptUploadField
                label="Acta de entrega firmada (opcional)"
                file={receiptFile}
                onChange={setReceiptFile}
                disabled={form.formState.isSubmitting}
              />

              <Typography variant="caption" color="text.secondary">
                La operación es atómica: si ocurre algún error de validación, no se modifica ninguna cuenta.
              </Typography>
            </Stack>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={onClose}>Cancelar</Button>
          <Button
            type="submit"
            variant="contained"
            color="secondary"
            disabled={form.formState.isSubmitting || eligibleOwners.length === 0}
          >
            {form.formState.isSubmitting ? "Ejecutando relevo..." : "Confirmar Relevo"}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}
