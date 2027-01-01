import { useCallback, useEffect, useState } from "react";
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
  IconButton,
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
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import SaveIcon from "@mui/icons-material/Save";
import TrendingUpIcon from "@mui/icons-material/TrendingUp";
import { condoApi } from "../api/condoApi";
import type {
  PayrollConceptItem,
  WorkerConceptAssignment,
  WorkerDetailResponse
} from "../types/condo";
import { formatMoney, todayIso } from "../utils/formatters";
import { useNotify } from "./NotificationContext";

interface WorkerDetailDialogProps {
  workerCode: string | null;
  conceptsCatalog: PayrollConceptItem[];
  onClose: () => void;
  onUpdated: () => Promise<void> | void;
}

export function WorkerDetailDialog({
  workerCode,
  conceptsCatalog,
  onClose,
  onUpdated
}: WorkerDetailDialogProps) {
  const { notify } = useNotify();
  const [tab, setTab] = useState(0);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [detail, setDetail] = useState<WorkerDetailResponse | null>(null);

  // Datos editables
  const [fullName, setFullName] = useState("");
  const [cedula, setCedula] = useState("");
  const [position, setPosition] = useState("");
  const [hireDate, setHireDate] = useState("");
  const [status, setStatus] = useState("Activo");
  const [payFrequency, setPayFrequency] = useState("Quincenal");
  const [cestaticket, setCestaticket] = useState("0");
  const [profitSharingDays, setProfitSharingDays] = useState("0");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [bankInfo, setBankInfo] = useState("");
  const [notes, setNotes] = useState("");
  const [assignedConcepts, setAssignedConcepts] = useState<WorkerConceptAssignment[]>([]);

  // Aumento salarial
  const [newSalary, setNewSalary] = useState("");
  const [newCurrency, setNewCurrency] = useState<"USD" | "VES">("USD");
  const [effectiveDate, setEffectiveDate] = useState(todayIso());
  const [salaryReason, setSalaryReason] = useState("Ajuste Salarial");
  const [salarySaving, setSalarySaving] = useState(false);

  const loadDetail = useCallback(async () => {
    if (!workerCode) return;
    setLoading(true);
    try {
      const res = await condoApi.getWorkerDetail(workerCode);
      setDetail(res);
      const w = res.worker;
      setFullName(w.full_name || "");
      setCedula(w.cedula || "");
      setPosition(w.position || "");
      setHireDate(w.hire_date || "");
      setStatus(w.status || "Activo");
      setPayFrequency(w.pay_frequency || "Quincenal");
      setCestaticket(String(w.cestaticket_monthly_usd ?? 0));
      setProfitSharingDays(String(w.profit_sharing_days_override ?? 0));
      setPhone(w.phone || "");
      setEmail(w.email || "");
      setBankInfo(w.bank_account_info || "");
      setNotes(w.notes || "");
      setAssignedConcepts(
        (w.concepts || []).map((c) => ({
          concept: c.concept,
          currency: c.currency || "USD",
          rate_or_amount: Number(c.rate_or_amount || 0),
          prorate_by_frequency: Number(c.prorate_by_frequency ?? 1),
          is_active: Number(c.is_active ?? 1)
        }))
      );
      setNewSalary(String(w.base_salary_monthly || ""));
      setNewCurrency(w.salary_currency || "USD");
      setEffectiveDate(todayIso());
    } finally {
      setLoading(false);
    }
  }, [workerCode]);

  useEffect(() => {
    if (!workerCode) {
      setDetail(null);
      return;
    }
    setTab(0);
    void loadDetail();
  }, [workerCode, loadDetail]);

  const isLiquidated = detail?.worker.status === "Liquidado";

  const handleSaveWorker = async () => {
    if (!detail) return;
    setSaving(true);
    try {
      await condoApi.updateWorker({
        worker_code: detail.worker.name,
        full_name: fullName.trim(),
        cedula: cedula.trim().toUpperCase(),
        position: position.trim(),
        hire_date: hireDate,
        status,
        pay_frequency: payFrequency,
        cestaticket_monthly_usd: Number(cestaticket || 0),
        profit_sharing_days_override: Number(profitSharingDays || 0),
        phone: phone.trim(),
        email: email.trim(),
        bank_account_info: bankInfo.trim(),
        notes: notes.trim(),
        concepts: assignedConcepts.filter((c) => c.concept)
      });
      notify(`Ficha de ${fullName.trim()} actualizada.`, "success");
      await Promise.all([loadDetail(), onUpdated()]);
    } finally {
      setSaving(false);
    }
  };

  const handleChangeSalary = async () => {
    if (!detail) return;
    const salNum = Number(newSalary);
    if (!Number.isFinite(salNum) || salNum <= 0) {
      notify("Ingresa un salario mensual mayor a cero.", "warning");
      return;
    }
    setSalarySaving(true);
    try {
      await condoApi.updateWorkerSalary({
        worker_code: detail.worker.name,
        new_salary_monthly: salNum,
        salary_currency: newCurrency,
        effective_date: effectiveDate,
        reason: salaryReason.trim() || "Ajuste Salarial"
      });
      notify("Salario actualizado y registrado en el historial.", "success");
      await Promise.all([loadDetail(), onUpdated()]);
    } finally {
      setSalarySaving(false);
    }
  };

  const selectableConcepts = conceptsCatalog.filter((c) => c.concept_code !== "SAL_BASE");

  return (
    <Dialog open={Boolean(workerCode)} onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>
        <Stack direction="row" justifyContent="space-between" alignItems="center" spacing={1}>
          <Box>
            <Typography variant="h6" fontWeight={700}>
              Ficha del Trabajador — {detail?.worker.worker_code || workerCode}
            </Typography>
            <Typography variant="caption" color="text.secondary">
              {detail
                ? `${detail.worker.full_name} · ${detail.completed_years} año(s) de antigüedad · Salario Integral Diario: ${formatMoney(detail.daily_integral_salary_usd)}`
                : "Cargando..."}
            </Typography>
          </Box>
          {detail && (
            <Chip
              size="small"
              label={detail.worker.status}
              color={
                detail.worker.status === "Activo"
                  ? "success"
                  : detail.worker.status === "Liquidado"
                    ? "default"
                    : "warning"
              }
            />
          )}
        </Stack>
      </DialogTitle>

      <DialogContent dividers>
        {loading && !detail ? (
          <Stack alignItems="center" sx={{ py: 5 }}>
            <CircularProgress />
          </Stack>
        ) : detail ? (
          <Stack spacing={2}>
            {isLiquidated && (
              <Alert severity="info">
                Este trabajador ya fue liquidado el {detail.worker.termination_date}. Su ficha se
                muestra en modo solo lectura.
              </Alert>
            )}

            <Tabs value={tab} onChange={(_, v: number) => setTab(v)}>
              <Tab label="Datos y Compensación" />
              <Tab label={`Conceptos Recurrentes (${assignedConcepts.length})`} />
              <Tab label={`Salario e Historial (${detail.salary_history.length})`} />
            </Tabs>

            {tab === 0 && (
              <Stack spacing={2} sx={{ pt: 1 }}>
                <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                  <TextField
                    label="Nombre Completo"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    disabled={isLiquidated}
                    fullWidth
                  />
                  <TextField
                    label="Cédula (sin guión)"
                    value={cedula}
                    onChange={(e) => setCedula(e.target.value)}
                    disabled={isLiquidated}
                    placeholder="V32145380"
                    sx={{ minWidth: 180 }}
                  />
                </Stack>
                <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                  <TextField
                    label="Cargo"
                    value={position}
                    onChange={(e) => setPosition(e.target.value)}
                    disabled={isLiquidated}
                    fullWidth
                  />
                  <TextField
                    label="Fecha Ingreso"
                    type="date"
                    value={hireDate}
                    onChange={(e) => setHireDate(e.target.value)}
                    disabled={isLiquidated}
                    InputLabelProps={{ shrink: true }}
                    sx={{ minWidth: 170 }}
                  />
                  <TextField
                    select
                    label="Estado"
                    value={status}
                    onChange={(e) => setStatus(e.target.value)}
                    disabled={isLiquidated}
                    sx={{ minWidth: 140 }}
                  >
                    <MenuItem value="Activo">Activo</MenuItem>
                    <MenuItem value="Inactivo">Inactivo</MenuItem>
                  </TextField>
                </Stack>
                <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                  <TextField
                    select
                    label="Frecuencia de Pago"
                    value={payFrequency}
                    onChange={(e) => setPayFrequency(e.target.value)}
                    disabled={isLiquidated}
                    fullWidth
                  >
                    <MenuItem value="Quincenal">Quincenal</MenuItem>
                    <MenuItem value="Mensual">Mensual</MenuItem>
                  </TextField>
                  <TextField
                    label="Cestaticket Mensual (USD)"
                    type="number"
                    value={cestaticket}
                    onChange={(e) => setCestaticket(e.target.value)}
                    disabled={isLiquidated}
                    fullWidth
                  />
                  <TextField
                    label="Días Utilidades (0 = default)"
                    type="number"
                    value={profitSharingDays}
                    onChange={(e) => setProfitSharingDays(e.target.value)}
                    disabled={isLiquidated}
                    fullWidth
                  />
                </Stack>
                <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                  <TextField
                    label="Teléfono"
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                    disabled={isLiquidated}
                    fullWidth
                  />
                  <TextField
                    label="Correo"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    disabled={isLiquidated}
                    fullWidth
                  />
                </Stack>
                <TextField
                  label="Cuenta Bancaria / Pago Móvil"
                  value={bankInfo}
                  onChange={(e) => setBankInfo(e.target.value)}
                  disabled={isLiquidated}
                  placeholder="Ej. Banesco 0134-... / Pago Móvil 0412-..."
                  fullWidth
                />
                <TextField
                  label="Observaciones"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  disabled={isLiquidated}
                  multiline
                  minRows={2}
                  fullWidth
                />
              </Stack>
            )}

            {tab === 1 && (
              <Stack spacing={1.5} sx={{ pt: 1 }}>
                <Typography variant="body2" color="text.secondary">
                  Asigna retenciones, aportes patronales o bonos recurrentes. Deja el monto/tasa en{" "}
                  <code>0</code> para usar el valor por defecto del concepto.
                </Typography>
                {assignedConcepts.map((row, idx) => (
                  <Stack
                    key={idx}
                    direction={{ xs: "column", sm: "row" }}
                    spacing={1}
                    alignItems="center"
                  >
                    <TextField
                      select
                      size="small"
                      label="Concepto"
                      value={row.concept}
                      disabled={isLiquidated}
                      onChange={(e) => {
                        const code = e.target.value;
                        const cat = selectableConcepts.find((c) => c.concept_code === code);
                        setAssignedConcepts((prev) =>
                          prev.map((r, i) =>
                            i === idx
                              ? {
                                  ...r,
                                  concept: code,
                                  currency: (cat?.default_currency as "USD" | "VES") || r.currency
                                }
                              : r
                          )
                        );
                      }}
                      sx={{ flex: 2, width: "100%" }}
                    >
                      {selectableConcepts.map((c) => (
                        <MenuItem key={c.concept_code} value={c.concept_code}>
                          {c.concept_code} · {c.concept_name} ({c.concept_type})
                        </MenuItem>
                      ))}
                    </TextField>
                    <TextField
                      select
                      size="small"
                      label="Mon."
                      value={row.currency}
                      disabled={isLiquidated}
                      onChange={(e) =>
                        setAssignedConcepts((prev) =>
                          prev.map((r, i) =>
                            i === idx ? { ...r, currency: e.target.value as "USD" | "VES" } : r
                          )
                        )
                      }
                      sx={{ width: 95 }}
                    >
                      <MenuItem value="USD">USD</MenuItem>
                      <MenuItem value="VES">VES</MenuItem>
                    </TextField>
                    <TextField
                      size="small"
                      label="Valor (0=def)"
                      type="number"
                      value={row.rate_or_amount}
                      disabled={isLiquidated}
                      onChange={(e) =>
                        setAssignedConcepts((prev) =>
                          prev.map((r, i) =>
                            i === idx ? { ...r, rate_or_amount: Number(e.target.value) || 0 } : r
                          )
                        )
                      }
                      sx={{ width: 120 }}
                    />
                    <Stack direction="row" alignItems="center">
                      <Checkbox
                        size="small"
                        checked={Boolean(row.is_active)}
                        disabled={isLiquidated}
                        onChange={(e) =>
                          setAssignedConcepts((prev) =>
                            prev.map((r, i) =>
                              i === idx ? { ...r, is_active: e.target.checked ? 1 : 0 } : r
                            )
                          )
                        }
                      />
                      <Typography variant="caption">Activo</Typography>
                    </Stack>
                    <IconButton
                      size="small"
                      color="error"
                      disabled={isLiquidated}
                      onClick={() =>
                        setAssignedConcepts((prev) => prev.filter((_, i) => i !== idx))
                      }
                    >
                      <DeleteOutlineIcon fontSize="small" />
                    </IconButton>
                  </Stack>
                ))}
                {!isLiquidated && (
                  <Box>
                    <Button
                      size="small"
                      startIcon={<AddIcon />}
                      onClick={() =>
                        setAssignedConcepts((prev) => [
                          ...prev,
                          {
                            concept: "",
                            currency: "USD",
                            rate_or_amount: 0,
                            prorate_by_frequency: 1,
                            is_active: 1
                          }
                        ])
                      }
                    >
                      Añadir Concepto
                    </Button>
                  </Box>
                )}
              </Stack>
            )}

            {tab === 2 && (
              <Stack spacing={2} sx={{ pt: 1 }}>
                {!isLiquidated && (
                  <Paper variant="outlined" sx={{ p: 2, bgcolor: "#FAFBFD" }}>
                    <Stack spacing={1.5}>
                      <Typography variant="subtitle2" fontWeight={700}>
                        Registrar Cambio / Aumento Salarial (actual:{" "}
                        {formatMoney(detail.worker.base_salary_monthly, detail.worker.salary_currency)})
                      </Typography>
                      <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                        <TextField
                          select
                          size="small"
                          label="Moneda"
                          value={newCurrency}
                          onChange={(e) => setNewCurrency(e.target.value as "USD" | "VES")}
                          sx={{ width: 110 }}
                        >
                          <MenuItem value="USD">USD</MenuItem>
                          <MenuItem value="VES">VES</MenuItem>
                        </TextField>
                        <TextField
                          size="small"
                          label="Nuevo Salario Mensual"
                          type="number"
                          value={newSalary}
                          onChange={(e) => setNewSalary(e.target.value)}
                          sx={{ width: 180 }}
                        />
                        <TextField
                          size="small"
                          label="Fecha Efectiva"
                          type="date"
                          value={effectiveDate}
                          onChange={(e) => setEffectiveDate(e.target.value)}
                          InputLabelProps={{ shrink: true }}
                        />
                        <TextField
                          size="small"
                          label="Motivo"
                          value={salaryReason}
                          onChange={(e) => setSalaryReason(e.target.value)}
                          sx={{ flex: 1 }}
                        />
                      </Stack>
                      <Box>
                        <Button
                          size="small"
                          variant="contained"
                          startIcon={<TrendingUpIcon />}
                          disabled={salarySaving}
                          onClick={() => void handleChangeSalary()}
                        >
                          {salarySaving ? "Aplicando..." : "Aplicar Aumento Salarial"}
                        </Button>
                      </Box>
                    </Stack>
                  </Paper>
                )}

                <TableContainer sx={{ border: "1px solid #E1E8EC", borderRadius: 1.5 }}>
                  <Table size="small">
                    <TableHead>
                      <TableRow>
                        <TableCell>Fecha Efectiva</TableCell>
                        <TableCell>Motivo</TableCell>
                        <TableCell align="right">Anterior</TableCell>
                        <TableCell align="right">Nuevo</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {detail.salary_history.map((h) => (
                        <TableRow key={h.name}>
                          <TableCell>{h.effective_date}</TableCell>
                          <TableCell>{h.reason}</TableCell>
                          <TableCell align="right">
                            {formatMoney(h.previous_salary_monthly, h.salary_currency)}
                          </TableCell>
                          <TableCell align="right" sx={{ fontWeight: 700 }}>
                            {formatMoney(h.new_salary_monthly, h.salary_currency)}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </TableContainer>
              </Stack>
            )}
          </Stack>
        ) : null}
      </DialogContent>

      <DialogActions>
        <Button onClick={onClose}>Cerrar</Button>
        {!isLiquidated && tab !== 2 && (
          <Button
            variant="contained"
            startIcon={<SaveIcon />}
            disabled={saving || !detail}
            onClick={() => void handleSaveWorker()}
          >
            {saving ? "Guardando..." : "Guardar Cambios"}
          </Button>
        )}
      </DialogActions>
    </Dialog>
  );
}
