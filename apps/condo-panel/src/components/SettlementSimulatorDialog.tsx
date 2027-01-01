import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Checkbox,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  MenuItem,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableRow,
  TextField,
  Typography
} from "@mui/material";
import CalculateIcon from "@mui/icons-material/Calculate";
import GavelIcon from "@mui/icons-material/Gavel";
import { condoApi } from "../api/condoApi";
import type {
  TreasuryAccountItem,
  WorkerItem,
  WorkerSettlementPreviewResponse
} from "../types/condo";
import { formatMoney, todayIso } from "../utils/formatters";
import { useNotify } from "./NotificationContext";

interface SettlementSimulatorDialogProps {
  open: boolean;
  initialWorkerCode?: string | null;
  workers: WorkerItem[];
  accounts: TreasuryAccountItem[];
  onClose: () => void;
  onSettled: () => Promise<void> | void;
}

export function SettlementSimulatorDialog({
  open,
  initialWorkerCode,
  workers,
  accounts,
  onClose,
  onSettled
}: SettlementSimulatorDialogProps) {
  const { notify } = useNotify();
  const [workerCode, setWorkerCode] = useState("");
  const [terminationDate, setTerminationDate] = useState(todayIso());
  const [terminationReason, setTerminationReason] = useState<
    "Renuncia" | "Despido Justificado" | "Despido Injustificado"
  >("Renuncia");
  const [treasuryAccount, setTreasuryAccount] = useState("");
  const [referenceNumber, setReferenceNumber] = useState("");
  const [allowUnderfunded, setAllowUnderfunded] = useState(false);
  const [preview, setPreview] = useState<WorkerSettlementPreviewResponse | null>(null);
  const [loading, setLoading] = useState(false);

  const activeWorkers = workers.filter((w) => w.status !== "Liquidado");
  const activeAccounts = accounts.filter((a) => a.status === "Activa");

  useEffect(() => {
    if (!open) {
      setPreview(null);
      return;
    }
    setWorkerCode(initialWorkerCode || activeWorkers[0]?.name || "");
    setTerminationDate(todayIso());
    setTerminationReason("Renuncia");
    setTreasuryAccount("");
    setReferenceNumber("");
    setAllowUnderfunded(false);
    setPreview(null);
  }, [open, initialWorkerCode]); // eslint-disable-line react-hooks/exhaustive-deps

  const handleCalculate = async () => {
    if (!workerCode) {
      notify("Selecciona un trabajador.", "warning");
      return;
    }
    setLoading(true);
    try {
      const res = await condoApi.previewWorkerSettlement(
        workerCode,
        terminationDate,
        terminationReason
      );
      setPreview(res);
    } finally {
      setLoading(false);
    }
  };

  const handleExecute = async () => {
    if (!preview) return;
    if (
      !window.confirm(
        `¿Ejecutar la Liquidación Final de ${preview.full_name} (${preview.termination_reason}) por ${formatMoney(preview.net_settlement_usd)}? ` +
          `El trabajador pasará a estado Liquidado.`
      )
    ) {
      return;
    }
    setLoading(true);
    try {
      const created = await condoApi.settleWorkerLiquidation({
        worker_code: workerCode,
        termination_date: terminationDate,
        termination_reason: terminationReason,
        ...(treasuryAccount ? { treasury_account: treasuryAccount } : {}),
        reference_number: referenceNumber.trim(),
        allow_underfunded_settlement: allowUnderfunded ? 1 : 0,
        submit: 1
      });
      notify(`Liquidación ${created.name} registrada correctamente.`, "success");
      onClose();
      await onSettled();
    } finally {
      setLoading(false);
    }
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>Simulador y Ejecución de Liquidación Final (LOTTT Art. 142 & Art. 92)</DialogTitle>
      <DialogContent dividers>
        <Stack spacing={2} sx={{ mt: 0.5 }}>
          <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
            <TextField
              select
              size="small"
              label="Trabajador"
              value={workerCode}
              onChange={(e) => {
                setWorkerCode(e.target.value);
                setPreview(null);
              }}
              sx={{ flex: 2 }}
            >
              {activeWorkers.map((w) => (
                <MenuItem key={w.name} value={w.name}>
                  {w.worker_code} — {w.full_name} ({w.position})
                </MenuItem>
              ))}
            </TextField>
            <TextField
              size="small"
              label="Fecha de Egreso"
              type="date"
              value={terminationDate}
              onChange={(e) => {
                setTerminationDate(e.target.value);
                setPreview(null);
              }}
              InputLabelProps={{ shrink: true }}
            />
            <TextField
              select
              size="small"
              label="Motivo de Egreso"
              value={terminationReason}
              onChange={(e) => {
                setTerminationReason(
                  e.target.value as "Renuncia" | "Despido Justificado" | "Despido Injustificado"
                );
                setPreview(null);
              }}
              sx={{ minWidth: 190 }}
            >
              <MenuItem value="Renuncia">Renuncia</MenuItem>
              <MenuItem value="Despido Justificado">Despido Justificado</MenuItem>
              <MenuItem value="Despido Injustificado">Despido Injustificado (Art. 92)</MenuItem>
            </TextField>
          </Stack>

          <Stack direction="row" spacing={1}>
            <Button
              variant="outlined"
              startIcon={loading ? <CircularProgress size={14} /> : <CalculateIcon />}
              disabled={loading || !workerCode}
              onClick={() => void handleCalculate()}
            >
              Simular Liquidación
            </Button>
          </Stack>

          {preview && (
            <>
              <Alert severity={preview.is_fully_funded ? "success" : "warning"} variant="outlined">
                Antigüedad: <strong>{preview.completed_years} año(s), {preview.remaining_months} mes(es), {preview.remaining_days} día(s)</strong>{" "}
                ({preview.retroactive_years} años retroactivos) · Salario Integral Diario:{" "}
                <strong>{formatMoney(preview.daily_integral_usd)}</strong> · Régimen más favorable:{" "}
                <strong>{preview.selected_regime}</strong>
                {!preview.is_fully_funded && (
                  <Typography variant="body2" sx={{ mt: 0.5 }}>
                    Brecha en Fondo de Prestaciones:{" "}
                    <strong>{formatMoney(preview.funding_shortfall_usd)}</strong> (efectivo en
                    fondo: {formatMoney(preview.available_fund_cash_usd)}).
                  </Typography>
                )}
              </Alert>

              <Table size="small">
                <TableBody>
                  <TableRow>
                    <TableCell>Garantía Acumulada (Art. 142a/b)</TableCell>
                    <TableCell align="right">{formatMoney(preview.accumulated_guarantee_usd)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>Cálculo Retroactivo (Art. 142c · {preview.retroactive_years} × 30 días)</TableCell>
                    <TableCell align="right">{formatMoney(preview.retroactive_prestaciones_usd)}</TableCell>
                  </TableRow>
                  <TableRow sx={{ bgcolor: "#F7FAFC" }}>
                    <TableCell sx={{ fontWeight: 700 }}>
                      Prestaciones Aplicables ({preview.selected_regime})
                    </TableCell>
                    <TableCell align="right" sx={{ fontWeight: 700 }}>
                      {formatMoney(preview.applicable_prestaciones_usd)}
                    </TableCell>
                  </TableRow>
                  {Number(preview.indemnification_usd) > 0 && (
                    <TableRow sx={{ bgcolor: "#FFF8F0" }}>
                      <TableCell sx={{ fontWeight: 700 }}>
                        Indemnización por Despido Injustificado (Art. 92 LOTTT)
                      </TableCell>
                      <TableCell align="right" sx={{ fontWeight: 700 }}>
                        {formatMoney(preview.indemnification_usd)}
                      </TableCell>
                    </TableRow>
                  )}
                  <TableRow>
                    <TableCell>Intereses sobre Prestaciones acumulados</TableCell>
                    <TableCell align="right">{formatMoney(preview.accumulated_interest_usd)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>Vacaciones y Bono Vacacional Fraccionado (Art. 195-196)</TableCell>
                    <TableCell align="right">{formatMoney(preview.fractional_vacation_usd)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>Utilidades Fraccionadas (último salario)</TableCell>
                    <TableCell align="right">{formatMoney(preview.fractional_profit_sharing_usd)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>Menos: Anticipos de Prestaciones otorgados</TableCell>
                    <TableCell align="right" sx={{ color: "error.main" }}>
                      -{formatMoney(preview.accumulated_advances_usd)}
                    </TableCell>
                  </TableRow>
                  <TableRow sx={{ bgcolor: "#EEF6F8" }}>
                    <TableCell sx={{ fontWeight: 700, fontSize: 15 }}>
                      NETO A PAGAR POR LIQUIDACIÓN FINAL
                    </TableCell>
                    <TableCell align="right" sx={{ fontWeight: 700, fontSize: 15 }}>
                      {formatMoney(preview.net_settlement_usd)}
                    </TableCell>
                  </TableRow>
                </TableBody>
              </Table>

              <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                <TextField
                  select
                  size="small"
                  label="Cuenta de Desembolso Inmediato (Opcional)"
                  value={treasuryAccount}
                  onChange={(e) => setTreasuryAccount(e.target.value)}
                  sx={{ flex: 2 }}
                >
                  <MenuItem value="">Dejar pendiente por pagar (2.1.03)</MenuItem>
                  {activeAccounts.map((a) => (
                    <MenuItem key={a.name} value={a.name}>
                      {a.account_name} ({a.currency} {formatMoney(a.current_balance, a.currency)})
                    </MenuItem>
                  ))}
                </TextField>
                <TextField
                  size="small"
                  label="Referencia Bancaria"
                  value={referenceNumber}
                  onChange={(e) => setReferenceNumber(e.target.value)}
                  sx={{ flex: 1 }}
                />
              </Stack>

              {!preview.is_fully_funded && (
                <FormControlLabel
                  control={
                    <Checkbox
                      checked={allowUnderfunded}
                      onChange={(e) => setAllowUnderfunded(e.target.checked)}
                    />
                  }
                  label="Autorizar liquidación aunque el efectivo del Fondo de Prestaciones tenga brecha"
                />
              )}
            </>
          )}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cerrar</Button>
        <Button
          variant="contained"
          color="warning"
          startIcon={<GavelIcon />}
          disabled={loading || !preview || (!preview.is_fully_funded && !allowUnderfunded)}
          onClick={() => void handleExecute()}
        >
          Ejecutar Liquidación Final
        </Button>
      </DialogActions>
    </Dialog>
  );
}
