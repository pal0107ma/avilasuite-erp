import { useCallback, useEffect, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { joiResolver } from "@hookform/resolvers/joi";
import {
  Box,
  Button,
  Chip,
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
import CancelIcon from "@mui/icons-material/Cancel";
import { condoApi } from "../api/condoApi";
import { useNotify } from "../components/NotificationContext";
import {
  registerPaymentSchema,
  type RegisterPaymentFormValues
} from "../schemas/condoSchemas";
import type {
  DelinquencySummaryResponse,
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
  const [tab, setTab] = useState(0);
  const [payments, setPayments] = useState<PaymentItem[]>([]);
  const [delinquency, setDelinquency] = useState<DelinquencySummaryResponse | null>(null);
  const [units, setUnits] = useState<UnitItem[]>([]);
  const [accounts, setAccounts] = useState<TreasuryAccountItem[]>([]);
  const [open, setOpen] = useState(false);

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
    const [payRes, delRes, unitRes, accRes] = await Promise.all([
      condoApi.listPayments(),
      condoApi.getDelinquencySummary(todayIso()),
      condoApi.listUnits(),
      condoApi.listTreasuryAccounts()
    ]);
    setPayments(payRes.items);
    setDelinquency(delRes);
    setUnits(unitRes.items);
    setAccounts(accRes.items);
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleOpen = () => {
    reset({ ...EMPTY_PAYMENT, payment_date: todayIso() });
    setOpen(true);
  };

  const onSubmit = async (values: RegisterPaymentFormValues) => {
    await condoApi.registerPayment({
      unit_code: values.unit_code,
      payment_date: values.payment_date,
      payment_method: values.payment_method,
      currency: values.currency,
      treasury_account: values.treasury_account,
      amount_original: Number(values.amount_original),
      reference_number: values.reference_number.trim(),
      notes: values.notes.trim(),
      allocation_mode: "FIFO",
      submit: 1
    });
    notify("Pago registrado e imputado FIFO correctamente.", "success");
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
        <Button variant="contained" startIcon={<AddIcon />} onClick={handleOpen}>
          Registrar Pago
        </Button>
      </Stack>

      <Paper variant="outlined" sx={{ borderColor: "#E1E8EC" }}>
        <Tabs
          value={tab}
          onChange={(_, v: number) => setTab(v)}
          sx={{ borderBottom: "1px solid #E1E8EC", px: 2 }}
        >
          <Tab label={`Morosidad (${delinquency?.delinquent_units ?? 0} morosas)`} />
          <Tab label={`Pagos Registrados (${payments.length})`} />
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
                  <TableCell align="right">Acción</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {payments.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={8}>Sin pagos registrados.</TableCell>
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
    </Stack>
  );
}
