import { useCallback, useEffect, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { joiResolver } from "@hookform/resolvers/joi";
import {
  Alert,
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
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import PaymentsIcon from "@mui/icons-material/Payments";
import PreviewIcon from "@mui/icons-material/Preview";
import { condoApi } from "../api/condoApi";
import { useNotify } from "../components/NotificationContext";
import { PERIOD_KEY_REGEX } from "../schemas/common";
import {
  createExpenseSchema,
  payExpenseSchema,
  type CreateExpenseFormValues,
  type PayExpenseFormValues
} from "../schemas/condoSchemas";
import type {
  ExpenseItem,
  NoticeItem,
  SettlementPreviewResponse,
  TreasuryAccountItem,
  UnitItem
} from "../types/condo";
import { currentPeriodKey, formatMoney, todayIso } from "../utils/formatters";

const EMPTY_EXPENSE: CreateExpenseFormValues = {
  expense_date: todayIso(),
  expense_type: "Común",
  target_unit: "",
  category: "Mantenimiento",
  description: "",
  supplier_name: "",
  invoice_number: "",
  original_currency: "USD",
  original_amount: ""
};

export function SettlementsPage() {
  const { notify } = useNotify();
  const [tab, setTab] = useState(0);
  const [periodKey, setPeriodKey] = useState(currentPeriodKey());
  const [expenses, setExpenses] = useState<ExpenseItem[]>([]);
  const [notices, setNotices] = useState<NoticeItem[]>([]);
  const [accounts, setAccounts] = useState<TreasuryAccountItem[]>([]);
  const [units, setUnits] = useState<UnitItem[]>([]);
  const [preview, setPreview] = useState<SettlementPreviewResponse | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [payExp, setPayExp] = useState<ExpenseItem | null>(null);

  const periodValid = PERIOD_KEY_REGEX.test(periodKey.trim());

  const expenseForm = useForm<CreateExpenseFormValues>({
    resolver: joiResolver(createExpenseSchema),
    mode: "onTouched",
    defaultValues: EMPTY_EXPENSE
  });
  const selectedExpenseType = expenseForm.watch("expense_type");

  const payForm = useForm<PayExpenseFormValues>({
    resolver: joiResolver(payExpenseSchema),
    mode: "onTouched",
    defaultValues: { treasury_account: "", reference_number: "" }
  });

  const loadData = useCallback(async () => {
    if (!PERIOD_KEY_REGEX.test(periodKey.trim())) return;
    const [expRes, notRes, accRes, unitRes] = await Promise.all([
      condoApi.listExpenses(periodKey.trim()),
      condoApi.listNotices(periodKey.trim()),
      condoApi.listTreasuryAccounts(),
      condoApi.listUnits()
    ]);
    setExpenses(expRes.items);
    setNotices(notRes.items);
    setAccounts(accRes.items);
    setUnits(unitRes.items);
  }, [periodKey]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleOpenCreateExpense = () => {
    if (!periodValid) {
      notify("Ingresa un período válido en formato YYYY-MM (ej. 2026-12).", "warning");
      return;
    }
    expenseForm.reset({ ...EMPTY_EXPENSE, expense_date: todayIso() });
    setCreateOpen(true);
  };

  const onCreateExpense = async (values: CreateExpenseFormValues) => {
    await condoApi.createExpense({
      period_key: periodKey.trim(),
      expense_date: values.expense_date,
      expense_type: values.expense_type,
      target_unit: values.expense_type === "Exclusivo" ? values.target_unit : undefined,
      category: values.category.trim(),
      description: values.description.trim(),
      supplier_name: values.supplier_name.trim(),
      invoice_number: values.invoice_number.trim(),
      original_currency: values.original_currency,
      original_amount: Number(values.original_amount),
      submit: 1
    });
    notify("Gasto registrado y aprobado para el período.", "success");
    setCreateOpen(false);
    await loadData();
  };

  const handleOpenPayExpense = (exp: ExpenseItem) => {
    setPayExp(exp);
    payForm.reset({
      treasury_account: "",
      reference_number: exp.invoice_number || ""
    });
  };

  const onPayExpense = async (values: PayExpenseFormValues) => {
    if (!payExp) return;
    await condoApi.payExpense({
      expense_name: payExp.name,
      treasury_account: values.treasury_account,
      movement_date: todayIso(),
      reference_number: values.reference_number.trim()
    });
    notify(`Desembolso registrado para ${payExp.name}.`, "success");
    setPayExp(null);
    await loadData();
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
    notify(`Cierre mensual ${key} emitido con avisos de cobro.`, "success");
    setPreview(null);
    await loadData();
    setTab(2);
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
            Gastos y Cierre Mensual
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            Registro de egresos, vista previa determinista por alícuotas y emisión de avisos.
          </Typography>
        </Box>
        <Stack direction="row" spacing={1.5} alignItems="flex-start">
          <TextField
            size="small"
            label="Período (YYYY-MM)"
            value={periodKey}
            onChange={(e) => setPeriodKey(e.target.value)}
            error={!periodValid}
            helperText={!periodValid ? "Formato YYYY-MM" : undefined}
            sx={{ width: 160 }}
          />
          <Button variant="contained" startIcon={<AddIcon />} onClick={handleOpenCreateExpense}>
            Registrar Gasto
          </Button>
        </Stack>
      </Stack>

      <Paper variant="outlined" sx={{ borderColor: "#E1E8EC" }}>
        <Tabs
          value={tab}
          onChange={(_, v: number) => setTab(v)}
          sx={{ borderBottom: "1px solid #E1E8EC", px: 2 }}
        >
          <Tab label={`Gastos (${expenses.length})`} />
          <Tab label="Cierre Mensual" />
          <Tab label={`Avisos Emitidos (${notices.length})`} />
        </Tabs>

        {tab === 0 && (
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Fecha</TableCell>
                  <TableCell>Categoría</TableCell>
                  <TableCell>Proveedor / Factura</TableCell>
                  <TableCell align="right">Original</TableCell>
                  <TableCell align="right">Equiv. USD</TableCell>
                  <TableCell>Estado</TableCell>
                  <TableCell align="right">Acción</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {expenses.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={7}>Sin gastos registrados en {periodKey}.</TableCell>
                  </TableRow>
                ) : (
                  expenses.map((e) => (
                    <TableRow key={e.name} hover>
                      <TableCell>{e.expense_date}</TableCell>
                      <TableCell>
                        {e.category}
                        {e.expense_type === "Exclusivo" && (e.target_unit_code || e.target_unit) ? (
                          <Typography variant="caption" color="text.secondary" display="block">
                            Exclusivo · {e.target_unit_code || e.target_unit}
                          </Typography>
                        ) : null}
                      </TableCell>
                      <TableCell>
                        {e.supplier_name}
                        {e.invoice_number ? ` · ${e.invoice_number}` : ""}
                      </TableCell>
                      <TableCell align="right">
                        {formatMoney(e.original_amount, e.original_currency === "VES" ? "VES" : "USD")}
                      </TableCell>
                      <TableCell align="right" sx={{ fontWeight: 600 }}>
                        {formatMoney(e.amount_usd)}
                      </TableCell>
                      <TableCell>
                        <Stack direction="row" spacing={0.5}>
                          {e.settled_in && (
                            <Chip
                              size="small"
                              label={`Cierre ${e.settled_in}`}
                              color="primary"
                              variant="outlined"
                            />
                          )}
                          <Chip
                            size="small"
                            label={e.payment_movement ? "Pagado" : "Por Pagar"}
                            color={e.payment_movement ? "success" : "warning"}
                            variant="outlined"
                          />
                        </Stack>
                      </TableCell>
                      <TableCell align="right">
                        {!e.payment_movement && (
                          <Button
                            size="small"
                            startIcon={<PaymentsIcon />}
                            onClick={() => handleOpenPayExpense(e)}
                          >
                            Pagar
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

        {tab === 1 && (
          <Box sx={{ p: 2.5 }}>
            <Stack spacing={2}>
              <Stack direction="row" spacing={1.5}>
                <Button
                  variant="outlined"
                  startIcon={<PreviewIcon />}
                  disabled={!periodValid}
                  onClick={() => void handlePreview()}
                >
                  Calcular Vista Previa {periodKey}
                </Button>
                {preview && (
                  <Button
                    variant="contained"
                    color="success"
                    startIcon={<CheckCircleIcon />}
                    onClick={() => void handleEmitSettlement()}
                  >
                    Emitir Cierre Mensual ({formatMoney(preview.grand_total_usd)})
                  </Button>
                )}
              </Stack>

              {preview && (
                <>
                  <Alert severity="info" variant="outlined">
                    Comunes: <strong>{formatMoney(preview.common_expenses_usd)}</strong> · Reserva (
                    {preview.reserve_fund_percent}%):{" "}
                    <strong>{formatMoney(preview.reserve_contribution_usd)}</strong> · Exclusivos:{" "}
                    <strong>{formatMoney(preview.exclusive_expenses_usd)}</strong> · Total:{" "}
                    <strong>{formatMoney(preview.grand_total_usd)}</strong> (
                    {formatMoney(preview.grand_total_ves, "VES")} a tasa {preview.exchange_rate_usd_ves})
                  </Alert>
                  <Table size="small">
                    <TableHead>
                      <TableRow>
                        <TableCell>Unidad</TableCell>
                        <TableCell>Propietario</TableCell>
                        <TableCell align="right">Alícuota</TableCell>
                        <TableCell align="right">Común</TableCell>
                        <TableCell align="right">Reserva</TableCell>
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
                </TableRow>
              </TableHead>
              <TableBody>
                {notices.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={6}>Sin avisos emitidos en {periodKey}.</TableCell>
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
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </Paper>

      <Dialog open={createOpen} onClose={() => setCreateOpen(false)} maxWidth="sm" fullWidth>
        <form onSubmit={(e) => void expenseForm.handleSubmit(onCreateExpense)(e)} noValidate>
          <DialogTitle>Registrar Gasto — {periodKey}</DialogTitle>
          <DialogContent>
            <Stack spacing={2} sx={{ mt: 1 }}>
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="expense_date"
                  control={expenseForm.control}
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
                  name="expense_type"
                  control={expenseForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      select
                      label="Tipo"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    >
                      <MenuItem value="Común">Común</MenuItem>
                      <MenuItem value="Exclusivo">Exclusivo</MenuItem>
                    </TextField>
                  )}
                />
              </Stack>

              {selectedExpenseType === "Exclusivo" && (
                <Controller
                  name="target_unit"
                  control={expenseForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      select
                      label="Unidad Destino (Gasto Exclusivo)"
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

              <Controller
                name="category"
                control={expenseForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Categoría (ej. Mantenimiento, Servicios, Seguridad)"
                    required
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
              <Controller
                name="description"
                control={expenseForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Descripción"
                    required
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="supplier_name"
                  control={expenseForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Proveedor"
                      fullWidth
                      required
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="invoice_number"
                  control={expenseForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="N° Factura"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Stack>
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="original_currency"
                  control={expenseForm.control}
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
                <Controller
                  name="original_amount"
                  control={expenseForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Monto Original"
                      type="number"
                      fullWidth
                      required
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Stack>
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setCreateOpen(false)}>Cancelar</Button>
            <Button
              type="submit"
              variant="contained"
              disabled={expenseForm.formState.isSubmitting}
            >
              Guardar y Aprobar
            </Button>
          </DialogActions>
        </form>
      </Dialog>

      <Dialog open={Boolean(payExp)} onClose={() => setPayExp(null)} maxWidth="xs" fullWidth>
        <form onSubmit={(e) => void payForm.handleSubmit(onPayExpense)(e)} noValidate>
          <DialogTitle>Desembolsar Gasto {payExp?.name}</DialogTitle>
          <DialogContent>
            <Stack spacing={2} sx={{ mt: 1 }}>
              <Controller
                name="treasury_account"
                control={payForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    select
                    label="Cuenta de Tesorería"
                    required
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  >
                    {accounts
                      .filter((a) => !payExp || a.currency === payExp.original_currency)
                      .map((a) => (
                        <MenuItem key={a.name} value={a.name}>
                          {a.account_name} ({a.currency} {formatMoney(a.current_balance, a.currency)})
                        </MenuItem>
                      ))}
                  </TextField>
                )}
              />
              <Controller
                name="reference_number"
                control={payForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Referencia Bancaria"
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setPayExp(null)}>Cancelar</Button>
            <Button type="submit" variant="contained" disabled={payForm.formState.isSubmitting}>
              Confirmar Pago
            </Button>
          </DialogActions>
        </form>
      </Dialog>
    </Stack>
  );
}
