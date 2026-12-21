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
import SwapHorizIcon from "@mui/icons-material/SwapHoriz";
import { condoApi } from "../api/condoApi";
import { useNotify } from "../components/NotificationContext";
import {
  createTreasuryAccountSchema,
  createTreasuryMovementSchema,
  type CreateTreasuryAccountFormValues,
  type CreateTreasuryMovementFormValues
} from "../schemas/condoSchemas";
import type { FundItem, TreasuryAccountItem, TreasuryMovementItem } from "../types/condo";
import { formatMoney, todayIso } from "../utils/formatters";

const EMPTY_ACCOUNT: CreateTreasuryAccountFormValues = {
  account_name: "",
  account_type: "Banco",
  currency: "USD",
  bank_name: "",
  account_number: "",
  fund: ""
};

const EMPTY_MOVEMENT: CreateTreasuryMovementFormValues = {
  movement_type: "Transferencia",
  movement_date: todayIso(),
  source_account: "",
  source_amount: "",
  destination_account: "",
  destination_amount: "",
  exchange_rate: "",
  reference_number: "",
  notes: ""
};

export function TreasuryPage() {
  const { notify } = useNotify();
  const [tab, setTab] = useState(0);
  const [accounts, setAccounts] = useState<TreasuryAccountItem[]>([]);
  const [funds, setFunds] = useState<FundItem[]>([]);
  const [movements, setMovements] = useState<TreasuryMovementItem[]>([]);
  const [accOpen, setAccOpen] = useState(false);
  const [movOpen, setMovOpen] = useState(false);

  const accountForm = useForm<CreateTreasuryAccountFormValues>({
    resolver: joiResolver(createTreasuryAccountSchema),
    mode: "onTouched",
    defaultValues: EMPTY_ACCOUNT
  });

  const movementForm = useForm<CreateTreasuryMovementFormValues>({
    resolver: joiResolver(createTreasuryMovementSchema),
    mode: "onTouched",
    defaultValues: EMPTY_MOVEMENT
  });
  const selectedMovType = movementForm.watch("movement_type");

  const loadData = useCallback(async () => {
    const [accRes, fundRes, movRes] = await Promise.all([
      condoApi.listTreasuryAccounts(),
      condoApi.listFunds(),
      condoApi.listTreasuryMovements()
    ]);
    setAccounts(accRes.items);
    setFunds(fundRes.items);
    setMovements(movRes.items);
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleOpenAccount = () => {
    accountForm.reset(EMPTY_ACCOUNT);
    setAccOpen(true);
  };

  const handleOpenMovement = () => {
    movementForm.reset({ ...EMPTY_MOVEMENT, movement_date: todayIso() });
    setMovOpen(true);
  };

  const onCreateAccount = async (values: CreateTreasuryAccountFormValues) => {
    await condoApi.createTreasuryAccount({
      account_name: values.account_name.trim(),
      account_type: values.account_type,
      currency: values.currency,
      bank_name: values.bank_name.trim(),
      account_number: values.account_number.trim(),
      fund: values.fund
    });
    notify(`Cuenta '${values.account_name.trim()}' creada.`, "success");
    setAccOpen(false);
    await loadData();
  };

  const onCreateMovement = async (values: CreateTreasuryMovementFormValues) => {
    await condoApi.createTreasuryMovement({
      movement_type: values.movement_type,
      movement_date: values.movement_date,
      source_account: values.source_account || undefined,
      source_amount: values.source_amount ? Number(values.source_amount) : 0,
      destination_account: values.destination_account || undefined,
      destination_amount: values.destination_amount ? Number(values.destination_amount) : 0,
      exchange_rate: values.exchange_rate ? Number(values.exchange_rate) : 0,
      reference_number: values.reference_number.trim(),
      notes: values.notes.trim(),
      submit: 1
    });
    notify(`Movimiento (${values.movement_type}) registrado.`, "success");
    setMovOpen(false);
    await loadData();
  };

  const needsSource = ["Egreso", "Transferencia", "Conversión"].includes(selectedMovType);
  const needsDest = ["Ingreso", "Saldo Inicial", "Transferencia", "Conversión"].includes(selectedMovType);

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
            Tesorería y Fondos
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            Cuentas bancarias, cajas, transferencias, conversiones USD ↔ VES y conciliación de fondos.
          </Typography>
        </Box>
        <Stack direction="row" spacing={1}>
          <Button variant="outlined" startIcon={<AddIcon />} onClick={handleOpenAccount}>
            Nueva Cuenta
          </Button>
          <Button variant="contained" startIcon={<SwapHorizIcon />} onClick={handleOpenMovement}>
            Registrar Movimiento
          </Button>
        </Stack>
      </Stack>

      <Paper variant="outlined" sx={{ borderColor: "#E1E8EC" }}>
        <Tabs
          value={tab}
          onChange={(_, v: number) => setTab(v)}
          sx={{ borderBottom: "1px solid #E1E8EC", px: 2 }}
        >
          <Tab label={`Cuentas (${accounts.length})`} />
          <Tab label={`Fondos (${funds.length})`} />
          <Tab label={`Movimientos (${movements.length})`} />
        </Tabs>

        {tab === 0 && (
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Cuenta</TableCell>
                  <TableCell>Tipo</TableCell>
                  <TableCell>Banco / Plataforma</TableCell>
                  <TableCell>Fondo Vinculado</TableCell>
                  <TableCell>Moneda</TableCell>
                  <TableCell align="right">Saldo Actual</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {accounts.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={6}>Sin cuentas de tesorería registradas.</TableCell>
                  </TableRow>
                ) : (
                  accounts.map((a) => (
                    <TableRow key={a.name} hover>
                      <TableCell sx={{ fontWeight: 600 }}>{a.account_name}</TableCell>
                      <TableCell>{a.account_type}</TableCell>
                      <TableCell>{a.bank_name || "—"}</TableCell>
                      <TableCell>{a.fund_name || "Operativo"}</TableCell>
                      <TableCell>
                        <Chip size="small" label={a.currency} variant="outlined" />
                      </TableCell>
                      <TableCell align="right" sx={{ fontWeight: 700 }}>
                        {formatMoney(a.current_balance, a.currency)}
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </TableContainer>
        )}

        {tab === 1 && (
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Fondo</TableCell>
                  <TableCell>Tipo</TableCell>
                  <TableCell align="right">Obligación Contable USD</TableCell>
                  <TableCell align="right">Efectivo USD</TableCell>
                  <TableCell align="right">Efectivo VES</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {funds.map((f) => (
                  <TableRow key={f.name} hover>
                    <TableCell sx={{ fontWeight: 600 }}>{f.fund_name}</TableCell>
                    <TableCell>{f.fund_type}</TableCell>
                    <TableCell align="right">{formatMoney(f.accounting_balance_usd)}</TableCell>
                    <TableCell align="right">{formatMoney(f.available_cash_usd)}</TableCell>
                    <TableCell align="right">{formatMoney(f.available_cash_ves, "VES")}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        )}

        {tab === 2 && (
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Fecha</TableCell>
                  <TableCell>Tipo</TableCell>
                  <TableCell>Origen</TableCell>
                  <TableCell>Destino</TableCell>
                  <TableCell align="right">Monto Salida</TableCell>
                  <TableCell align="right">Monto Entrada</TableCell>
                  <TableCell>Ref.</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {movements.map((m) => (
                  <TableRow key={m.name} hover>
                    <TableCell>{m.movement_date}</TableCell>
                    <TableCell>
                      <Chip size="small" label={m.movement_type} variant="outlined" />
                    </TableCell>
                    <TableCell>{m.source_account_name || m.source_account || "—"}</TableCell>
                    <TableCell>{m.destination_account_name || m.destination_account || "—"}</TableCell>
                    <TableCell align="right">
                      {m.source_amount > 0
                        ? formatMoney(m.source_amount, m.source_currency === "VES" ? "VES" : "USD")
                        : "—"}
                    </TableCell>
                    <TableCell align="right">
                      {m.destination_amount > 0
                        ? formatMoney(
                            m.destination_amount,
                            m.destination_currency === "VES" ? "VES" : "USD"
                          )
                        : "—"}
                    </TableCell>
                    <TableCell>{m.reference_number || "—"}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </Paper>

      <Dialog open={accOpen} onClose={() => setAccOpen(false)} maxWidth="sm" fullWidth>
        <form onSubmit={(e) => void accountForm.handleSubmit(onCreateAccount)(e)} noValidate>
          <DialogTitle>Nueva Cuenta de Tesorería</DialogTitle>
          <DialogContent>
            <Stack spacing={2} sx={{ mt: 1 }}>
              <Controller
                name="account_name"
                control={accountForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Nombre de la Cuenta"
                    required
                    autoFocus
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="account_type"
                  control={accountForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      select
                      label="Tipo"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    >
                      <MenuItem value="Banco">Banco</MenuItem>
                      <MenuItem value="Caja">Caja</MenuItem>
                      <MenuItem value="Billetera Digital">Billetera Digital</MenuItem>
                      <MenuItem value="Custodia Terceros">Custodia Terceros</MenuItem>
                    </TextField>
                  )}
                />
                <Controller
                  name="currency"
                  control={accountForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      select
                      label="Moneda"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    >
                      <MenuItem value="USD">USD</MenuItem>
                      <MenuItem value="VES">VES</MenuItem>
                    </TextField>
                  )}
                />
              </Stack>
              <Controller
                name="bank_name"
                control={accountForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Banco / Plataforma"
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
              <Controller
                name="fund"
                control={accountForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    select
                    label="Fondo Vinculado (Opcional)"
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  >
                    <MenuItem value="">Operativo (sin fondo)</MenuItem>
                    {funds.map((f) => (
                      <MenuItem key={f.name} value={f.name}>
                        {f.fund_name}
                      </MenuItem>
                    ))}
                  </TextField>
                )}
              />
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setAccOpen(false)}>Cancelar</Button>
            <Button
              type="submit"
              variant="contained"
              disabled={accountForm.formState.isSubmitting}
            >
              Crear Cuenta
            </Button>
          </DialogActions>
        </form>
      </Dialog>

      <Dialog open={movOpen} onClose={() => setMovOpen(false)} maxWidth="sm" fullWidth>
        <form onSubmit={(e) => void movementForm.handleSubmit(onCreateMovement)(e)} noValidate>
          <DialogTitle>Registrar Movimiento de Tesorería</DialogTitle>
          <DialogContent>
            <Stack spacing={2} sx={{ mt: 1 }}>
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="movement_type"
                  control={movementForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      select
                      label="Tipo de Movimiento"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    >
                      <MenuItem value="Ingreso">Ingreso</MenuItem>
                      <MenuItem value="Egreso">Egreso</MenuItem>
                      <MenuItem value="Transferencia">Transferencia</MenuItem>
                      <MenuItem value="Conversión">Conversión USD ↔ VES</MenuItem>
                      <MenuItem value="Saldo Inicial">Saldo Inicial</MenuItem>
                    </TextField>
                  )}
                />
                <Controller
                  name="movement_date"
                  control={movementForm.control}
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
              </Stack>

              {needsSource && (
                <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                  <Controller
                    name="source_account"
                    control={movementForm.control}
                    render={({ field, fieldState }) => (
                      <TextField
                        {...field}
                        select
                        label="Cuenta Origen"
                        fullWidth
                        required
                        error={Boolean(fieldState.error)}
                        helperText={fieldState.error?.message}
                      >
                        {accounts.map((a) => (
                          <MenuItem key={a.name} value={a.name}>
                            {a.account_name} ({a.currency})
                          </MenuItem>
                        ))}
                      </TextField>
                    )}
                  />
                  <Controller
                    name="source_amount"
                    control={movementForm.control}
                    render={({ field, fieldState }) => (
                      <TextField
                        {...field}
                        label="Monto Salida"
                        type="number"
                        fullWidth
                        required
                        error={Boolean(fieldState.error)}
                        helperText={fieldState.error?.message}
                      />
                    )}
                  />
                </Stack>
              )}

              {needsDest && (
                <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                  <Controller
                    name="destination_account"
                    control={movementForm.control}
                    render={({ field, fieldState }) => (
                      <TextField
                        {...field}
                        select
                        label="Cuenta Destino"
                        fullWidth
                        required
                        error={Boolean(fieldState.error)}
                        helperText={fieldState.error?.message}
                      >
                        {accounts.map((a) => (
                          <MenuItem key={a.name} value={a.name}>
                            {a.account_name} ({a.currency})
                          </MenuItem>
                        ))}
                      </TextField>
                    )}
                  />
                  {!needsSource && (
                    <Controller
                      name="destination_amount"
                      control={movementForm.control}
                      render={({ field, fieldState }) => (
                        <TextField
                          {...field}
                          label="Monto Entrada"
                          type="number"
                          fullWidth
                          required
                          error={Boolean(fieldState.error)}
                          helperText={fieldState.error?.message}
                        />
                      )}
                    />
                  )}
                </Stack>
              )}

              {selectedMovType === "Conversión" && (
                <Controller
                  name="exchange_rate"
                  control={movementForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Tasa USD/VES de Conversión (opcional si usa tasa BCV)"
                      type="number"
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              )}

              <Controller
                name="reference_number"
                control={movementForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Referencia"
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setMovOpen(false)}>Cancelar</Button>
            <Button
              type="submit"
              variant="contained"
              disabled={movementForm.formState.isSubmitting}
            >
              Registrar
            </Button>
          </DialogActions>
        </form>
      </Dialog>
    </Stack>
  );
}
