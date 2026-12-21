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
import AutoFixHighIcon from "@mui/icons-material/AutoFixHigh";
import PaymentsIcon from "@mui/icons-material/Payments";
import { condoApi } from "../api/condoApi";
import { useNotify } from "../components/NotificationContext";
import {
  createLaborLiabilitySchema,
  createPayrollRunSchema,
  createWorkerSchema,
  payPayrollRunSchema,
  type CreateLaborLiabilityFormValues,
  type CreatePayrollRunFormValues,
  type CreateWorkerFormValues,
  type PayPayrollRunFormValues
} from "../schemas/condoSchemas";
import type {
  LaborLiabilityMovementItem,
  PayrollConceptItem,
  PayrollRunItem,
  TreasuryAccountItem,
  WorkerItem
} from "../types/condo";
import { currentPeriodKey, formatMoney, todayIso } from "../utils/formatters";

export function PayrollPage() {
  const { notify } = useNotify();
  const [tab, setTab] = useState(0);
  const [workers, setWorkers] = useState<WorkerItem[]>([]);
  const [concepts, setConcepts] = useState<PayrollConceptItem[]>([]);
  const [runs, setRuns] = useState<PayrollRunItem[]>([]);
  const [movements, setMovements] = useState<LaborLiabilityMovementItem[]>([]);
  const [accounts, setAccounts] = useState<TreasuryAccountItem[]>([]);

  const [workerOpen, setWorkerOpen] = useState(false);
  const [runOpen, setRunOpen] = useState(false);
  const [payRun, setPayRun] = useState<PayrollRunItem | null>(null);
  const [llmOpen, setLlmOpen] = useState(false);

  const workerForm = useForm<CreateWorkerFormValues>({
    resolver: joiResolver(createWorkerSchema),
    mode: "onTouched",
    defaultValues: {
      worker_code: "",
      full_name: "",
      cedula: "",
      position: "Conserje",
      hire_date: todayIso(),
      salary_currency: "USD",
      base_salary_monthly: "300",
      cestaticket_monthly_usd: "40",
      pay_frequency: "Quincenal"
    }
  });

  const runForm = useForm<CreatePayrollRunFormValues>({
    resolver: joiResolver(createPayrollRunSchema),
    mode: "onTouched",
    defaultValues: {
      period_key: currentPeriodKey(),
      pay_frequency: "Quincenal",
      period_sequence: "1ra Quincena",
      start_date: `${currentPeriodKey()}-01`,
      end_date: `${currentPeriodKey()}-15`,
      payment_date: todayIso()
    }
  });

  const payRunForm = useForm<PayPayrollRunFormValues>({
    resolver: joiResolver(payPayrollRunSchema),
    mode: "onTouched",
    defaultValues: { treasury_account: "" }
  });

  const llmForm = useForm<CreateLaborLiabilityFormValues>({
    resolver: joiResolver(createLaborLiabilitySchema),
    mode: "onTouched",
    defaultValues: {
      worker_code: "",
      movement_type: "Provisión Trimestral",
      movement_date: todayIso(),
      amount_usd: "",
      treasury_account: ""
    }
  });

  const loadData = useCallback(async () => {
    const [wRes, cRes, rRes, lRes, aRes] = await Promise.all([
      condoApi.listWorkers(),
      condoApi.listPayrollConcepts(),
      condoApi.listPayrollRuns(),
      condoApi.listLaborLiabilityMovements(),
      condoApi.listTreasuryAccounts()
    ]);
    setWorkers(wRes.items);
    setConcepts(cRes.items);
    setRuns(rRes.items);
    setMovements(lRes.items);
    setAccounts(aRes.items);
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleSeedConcepts = async () => {
    const res = await condoApi.seedPayrollConcepts();
    notify(
      `Conceptos LOTTT inicializados (${res.created.length} creados, ${res.existing.length} ya existían).`,
      "success"
    );
    await loadData();
  };

  const handleOpenWorker = () => {
    workerForm.reset({
      worker_code: "",
      full_name: "",
      cedula: "",
      position: "Conserje",
      hire_date: todayIso(),
      salary_currency: "USD",
      base_salary_monthly: "300",
      cestaticket_monthly_usd: "40",
      pay_frequency: "Quincenal"
    });
    setWorkerOpen(true);
  };

  const onCreateWorker = async (values: CreateWorkerFormValues) => {
    const code = values.worker_code.trim().toUpperCase();
    await condoApi.createWorker({
      worker_code: code,
      full_name: values.full_name.trim(),
      cedula: values.cedula.trim().toUpperCase(),
      position: values.position.trim(),
      hire_date: values.hire_date,
      salary_currency: values.salary_currency,
      base_salary_monthly: Number(values.base_salary_monthly),
      cestaticket_monthly_usd: Number(values.cestaticket_monthly_usd || 0),
      pay_frequency: values.pay_frequency,
      assign_default_statutory: 1
    });
    notify(`Trabajador ${code} registrado.`, "success");
    setWorkerOpen(false);
    await loadData();
  };

  const handleOpenRun = () => {
    const pk = currentPeriodKey();
    runForm.reset({
      period_key: pk,
      pay_frequency: "Quincenal",
      period_sequence: "1ra Quincena",
      start_date: `${pk}-01`,
      end_date: `${pk}-15`,
      payment_date: todayIso()
    });
    setRunOpen(true);
  };

  const onCreateRun = async (values: CreatePayrollRunFormValues) => {
    await condoApi.createPayrollRun({
      ...values,
      period_key: values.period_key.trim(),
      submit: 1
    });
    notify(
      `Nómina ${values.period_key.trim()} (${values.period_sequence}) aprobada y cargada como gasto común.`,
      "success"
    );
    setRunOpen(false);
    await loadData();
  };

  const handleOpenPayRun = (run: PayrollRunItem) => {
    setPayRun(run);
    payRunForm.reset({ treasury_account: "" });
  };

  const onPayRun = async (values: PayPayrollRunFormValues) => {
    if (!payRun) return;
    await condoApi.payPayrollRun({
      payroll_run_name: payRun.name,
      treasury_account: values.treasury_account,
      movement_date: todayIso()
    });
    notify(`Desembolso de nómina ${payRun.name} registrado.`, "success");
    setPayRun(null);
    await loadData();
  };

  const handleOpenLlm = () => {
    llmForm.reset({
      worker_code: "",
      movement_type: "Provisión Trimestral",
      movement_date: todayIso(),
      amount_usd: "",
      treasury_account: ""
    });
    setLlmOpen(true);
  };

  const onCreateLlm = async (values: CreateLaborLiabilityFormValues) => {
    await condoApi.createLaborLiabilityMovement({
      worker_code: values.worker_code,
      movement_type: values.movement_type,
      movement_date: values.movement_date,
      amount_usd: values.amount_usd ? Number(values.amount_usd) : 0,
      treasury_account: values.treasury_account || undefined,
      submit: 1
    });
    notify(`Movimiento laboral (${values.movement_type}) aplicado.`, "success");
    setLlmOpen(false);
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
            Nómina y Pasivo Laboral (LOTTT)
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            Personal, recibos bimoneda USD/VES, prestaciones Art. 142, intereses, anticipos y liquidaciones.
          </Typography>
        </Box>
        <Stack direction="row" spacing={1} flexWrap="wrap">
          {concepts.length === 0 && (
            <Button
              variant="outlined"
              startIcon={<AutoFixHighIcon />}
              onClick={() => void handleSeedConcepts()}
            >
              Cargar Conceptos LOTTT
            </Button>
          )}
          <Button variant="outlined" startIcon={<AddIcon />} onClick={handleOpenWorker}>
            Nuevo Trabajador
          </Button>
          <Button variant="outlined" startIcon={<AddIcon />} onClick={handleOpenLlm}>
            Movimiento Pasivo
          </Button>
          <Button variant="contained" startIcon={<AddIcon />} onClick={handleOpenRun}>
            Nueva Nómina
          </Button>
        </Stack>
      </Stack>

      <Paper variant="outlined" sx={{ borderColor: "#E1E8EC" }}>
        <Tabs
          value={tab}
          onChange={(_, v: number) => setTab(v)}
          sx={{ borderBottom: "1px solid #E1E8EC", px: 2 }}
        >
          <Tab label={`Trabajadores (${workers.length})`} />
          <Tab label={`Corridas de Nómina (${runs.length})`} />
          <Tab label={`Pasivo Laboral (${movements.length})`} />
        </Tabs>

        {tab === 0 && (
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Código</TableCell>
                  <TableCell>Nombre / Cédula</TableCell>
                  <TableCell>Cargo</TableCell>
                  <TableCell>Ingreso</TableCell>
                  <TableCell align="right">Salario Base</TableCell>
                  <TableCell align="right">Garantía USD</TableCell>
                  <TableCell align="right">Anticipos USD</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {workers.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={7}>Sin trabajadores activos registrados.</TableCell>
                  </TableRow>
                ) : (
                  workers.map((w) => (
                    <TableRow key={w.name} hover>
                      <TableCell sx={{ fontWeight: 600 }}>{w.worker_code}</TableCell>
                      <TableCell>
                        {w.full_name}
                        <Typography variant="caption" display="block" color="text.secondary">
                          {w.cedula}
                        </Typography>
                      </TableCell>
                      <TableCell>{w.position}</TableCell>
                      <TableCell>{w.hire_date}</TableCell>
                      <TableCell align="right">
                        {formatMoney(w.base_salary_monthly, w.salary_currency)}
                      </TableCell>
                      <TableCell align="right">{formatMoney(w.accumulated_guarantee_usd)}</TableCell>
                      <TableCell align="right">{formatMoney(w.accumulated_advances_usd)}</TableCell>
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
                  <TableCell>Corrida</TableCell>
                  <TableCell>Período</TableCell>
                  <TableCell align="right">Neto USD</TableCell>
                  <TableCell align="right">Costo Condominio</TableCell>
                  <TableCell>Gasto Generado</TableCell>
                  <TableCell>Estado Pago</TableCell>
                  <TableCell align="right">Acción</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {runs.map((r) => (
                  <TableRow key={r.name} hover>
                    <TableCell sx={{ fontWeight: 600 }}>{r.name}</TableCell>
                    <TableCell>
                      {r.period_key} ({r.period_sequence})
                    </TableCell>
                    <TableCell align="right">{formatMoney(r.total_net_pay_usd)}</TableCell>
                    <TableCell align="right" sx={{ fontWeight: 600 }}>
                      {formatMoney(r.total_condominium_cost_usd)}
                    </TableCell>
                    <TableCell>{r.generated_expense || "—"}</TableCell>
                    <TableCell>
                      <Chip
                        size="small"
                        label={r.payment_status}
                        color={r.payment_status === "Pagado" ? "success" : "warning"}
                        variant="outlined"
                      />
                    </TableCell>
                    <TableCell align="right">
                      {r.payment_status !== "Pagado" && (
                        <Button
                          size="small"
                          startIcon={<PaymentsIcon />}
                          onClick={() => handleOpenPayRun(r)}
                        >
                          Desembolsar
                        </Button>
                      )}
                    </TableCell>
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
                  <TableCell>Trabajador</TableCell>
                  <TableCell>Tipo</TableCell>
                  <TableCell align="right">Salario Integral Diario</TableCell>
                  <TableCell align="right">Monto USD</TableCell>
                  <TableCell>Régimen / Ref.</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {movements.map((m) => (
                  <TableRow key={m.name} hover>
                    <TableCell>{m.movement_date}</TableCell>
                    <TableCell sx={{ fontWeight: 600 }}>
                      {m.worker_code || m.worker}
                      {m.worker_name ? ` — ${m.worker_name}` : ""}
                    </TableCell>
                    <TableCell>{m.movement_type}</TableCell>
                    <TableCell align="right">{formatMoney(m.daily_integral_salary_usd)}</TableCell>
                    <TableCell align="right" sx={{ fontWeight: 600 }}>
                      {formatMoney(m.amount_usd)}
                    </TableCell>
                    <TableCell>{m.selected_regime || m.treasury_movement || "—"}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </Paper>

      {/* Modal: Nuevo Trabajador */}
      <Dialog open={workerOpen} onClose={() => setWorkerOpen(false)} maxWidth="sm" fullWidth>
        <form onSubmit={(e) => void workerForm.handleSubmit(onCreateWorker)(e)} noValidate>
          <DialogTitle>Nuevo Trabajador</DialogTitle>
          <DialogContent>
            <Stack spacing={2} sx={{ mt: 1 }}>
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="worker_code"
                  control={workerForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Código (ej. TRAB-001)"
                      fullWidth
                      required
                      autoFocus
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="cedula"
                  control={workerForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Cédula"
                      placeholder="V-32145380 o E-81234567"
                      fullWidth
                      required
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message || "V o E sin ceros delante"}
                    />
                  )}
                />
              </Stack>
              <Controller
                name="full_name"
                control={workerForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Nombre Completo"
                    required
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="position"
                  control={workerForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Cargo"
                      fullWidth
                      required
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="hire_date"
                  control={workerForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Fecha Ingreso"
                      type="date"
                      fullWidth
                      InputLabelProps={{ shrink: true }}
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Stack>
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="salary_currency"
                  control={workerForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      select
                      label="Moneda Salario"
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
                  name="base_salary_monthly"
                  control={workerForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Salario Base Mensual"
                      type="number"
                      fullWidth
                      required
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="cestaticket_monthly_usd"
                  control={workerForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Cestaticket USD"
                      type="number"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Stack>
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setWorkerOpen(false)}>Cancelar</Button>
            <Button
              type="submit"
              variant="contained"
              disabled={workerForm.formState.isSubmitting}
            >
              Guardar
            </Button>
          </DialogActions>
        </form>
      </Dialog>

      {/* Modal: Generar Nómina */}
      <Dialog open={runOpen} onClose={() => setRunOpen(false)} maxWidth="sm" fullWidth>
        <form onSubmit={(e) => void runForm.handleSubmit(onCreateRun)(e)} noValidate>
          <DialogTitle>Generar y Aprobar Nómina</DialogTitle>
          <DialogContent>
            <Stack spacing={2} sx={{ mt: 1 }}>
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="period_key"
                  control={runForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Período (YYYY-MM)"
                      fullWidth
                      required
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="period_sequence"
                  control={runForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      select
                      label="Secuencia"
                      fullWidth
                      onChange={(e) => {
                        field.onChange(e);
                        runForm.setValue(
                          "pay_frequency",
                          e.target.value === "Mensual" ? "Mensual" : "Quincenal"
                        );
                      }}
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    >
                      <MenuItem value="1ra Quincena">1ra Quincena</MenuItem>
                      <MenuItem value="2da Quincena">2da Quincena</MenuItem>
                      <MenuItem value="Mensual">Mensual</MenuItem>
                    </TextField>
                  )}
                />
              </Stack>
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="start_date"
                  control={runForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Inicio"
                      type="date"
                      fullWidth
                      InputLabelProps={{ shrink: true }}
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="end_date"
                  control={runForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Fin"
                      type="date"
                      fullWidth
                      InputLabelProps={{ shrink: true }}
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Stack>
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setRunOpen(false)}>Cancelar</Button>
            <Button type="submit" variant="contained" disabled={runForm.formState.isSubmitting}>
              Aprobar Nómina
            </Button>
          </DialogActions>
        </form>
      </Dialog>

      {/* Modal: Desembolsar Nómina */}
      <Dialog open={Boolean(payRun)} onClose={() => setPayRun(null)} maxWidth="xs" fullWidth>
        <form onSubmit={(e) => void payRunForm.handleSubmit(onPayRun)(e)} noValidate>
          <DialogTitle>Desembolsar Nómina {payRun?.name}</DialogTitle>
          <DialogContent>
            <Stack spacing={2} sx={{ mt: 1 }}>
              <Typography variant="body2">
                Saldo pendiente: <strong>{formatMoney(payRun?.outstanding_pay_usd)}</strong>
              </Typography>
              <Controller
                name="treasury_account"
                control={payRunForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    select
                    label="Cuenta de Tesorería"
                    required
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  >
                    {accounts.map((a) => (
                      <MenuItem key={a.name} value={a.name}>
                        {a.account_name} ({a.currency} {formatMoney(a.current_balance, a.currency)})
                      </MenuItem>
                    ))}
                  </TextField>
                )}
              />
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setPayRun(null)}>Cancelar</Button>
            <Button
              type="submit"
              variant="contained"
              disabled={payRunForm.formState.isSubmitting}
            >
              Desembolsar
            </Button>
          </DialogActions>
        </form>
      </Dialog>

      {/* Modal: Movimiento Pasivo Laboral */}
      <Dialog open={llmOpen} onClose={() => setLlmOpen(false)} maxWidth="sm" fullWidth>
        <form onSubmit={(e) => void llmForm.handleSubmit(onCreateLlm)(e)} noValidate>
          <DialogTitle>Movimiento de Pasivo Laboral LOTTT</DialogTitle>
          <DialogContent>
            <Stack spacing={2} sx={{ mt: 1 }}>
              <Controller
                name="worker_code"
                control={llmForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    select
                    label="Trabajador"
                    required
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  >
                    {workers.map((w) => (
                      <MenuItem key={w.name} value={w.name}>
                        {w.worker_code} — {w.full_name}
                      </MenuItem>
                    ))}
                  </TextField>
                )}
              />
              <Controller
                name="movement_type"
                control={llmForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    select
                    label="Tipo de Movimiento"
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  >
                    <MenuItem value="Provisión Trimestral">
                      Provisión Trimestral (15 días Art. 142a)
                    </MenuItem>
                    <MenuItem value="Días Adicionales">
                      Días Adicionales Antigüedad (Art. 142b)
                    </MenuItem>
                    <MenuItem value="Intereses Prestaciones">Intereses Prestaciones (BCV)</MenuItem>
                    <MenuItem value="Anticipo">Anticipo Prestaciones (Máx. 75% Art. 144)</MenuItem>
                    <MenuItem value="Liquidación Final">
                      Liquidación Final (Garantía vs. Retroactividad)
                    </MenuItem>
                  </TextField>
                )}
              />
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="movement_date"
                  control={llmForm.control}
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
                  name="amount_usd"
                  control={llmForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Monto USD (vacío = cálculo automático)"
                      type="number"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Stack>
              <Controller
                name="treasury_account"
                control={llmForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    select
                    label="Cuenta de Desembolso (Opcional)"
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  >
                    <MenuItem value="">Sin desembolso inmediato</MenuItem>
                    {accounts.map((a) => (
                      <MenuItem key={a.name} value={a.name}>
                        {a.account_name} ({a.currency})
                      </MenuItem>
                    ))}
                  </TextField>
                )}
              />
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setLlmOpen(false)}>Cancelar</Button>
            <Button type="submit" variant="contained" disabled={llmForm.formState.isSubmitting}>
              Registrar Movimiento
            </Button>
          </DialogActions>
        </form>
      </Dialog>
    </Stack>
  );
}
