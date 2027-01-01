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
import EventAvailableIcon from "@mui/icons-material/EventAvailable";
import { condoApi } from "../api/condoApi";
import type { FiscalYearClosePreviewResponse } from "../types/condo";
import { formatMoney, todayIso } from "../utils/formatters";
import { useNotify } from "./NotificationContext";

interface FiscalYearCloseDialogProps {
  open: boolean;
  onClose: () => void;
  onCompleted: () => Promise<void> | void;
}

export function FiscalYearCloseDialog({
  open,
  onClose,
  onCompleted
}: FiscalYearCloseDialogProps) {
  const { notify } = useNotify();
  const defaultYear = Number(todayIso().slice(0, 4));
  const [fiscalYear, setFiscalYear] = useState(String(defaultYear));
  const [lockPeriod, setLockPeriod] = useState(true);
  const [preview, setPreview] = useState<FiscalYearClosePreviewResponse | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!open) {
      setPreview(null);
      return;
    }
    setFiscalYear(String(defaultYear));
    setLockPeriod(true);
  }, [open, defaultYear]);

  const handlePreview = async () => {
    const yr = Number(fiscalYear);
    if (!Number.isInteger(yr) || yr < 2000 || yr > 2100) {
      notify("Ingresa un año fiscal válido (ej. 2026).", "warning");
      return;
    }
    setLoading(true);
    try {
      const res = await condoApi.previewFiscalYearClose(yr);
      setPreview(res);
    } finally {
      setLoading(false);
    }
  };

  const handlePost = async () => {
    if (!preview) return;
    if (
      !window.confirm(
        `¿Contabilizar el cierre del ejercicio fiscal ${preview.fiscal_year} al ${preview.closing_date}? ` +
          `Se cerrarán las cuentas de Ingresos (4.x) y Gastos (5.x) contra 3.2.01.`
      )
    ) {
      return;
    }
    setLoading(true);
    try {
      const res = await condoApi.postFiscalYearClose(preview.fiscal_year, lockPeriod);
      notify(res.message || "Cierre fiscal contabilizado.", "success");
      onClose();
      await onCompleted();
    } finally {
      setLoading(false);
    }
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>Cierre de Ejercicio Fiscal (Cuentas Nominales 4.x / 5.x → 3.2.01)</DialogTitle>
      <DialogContent dividers>
        <Stack spacing={2} sx={{ mt: 0.5 }}>
          <Typography variant="body2" color="text.secondary">
            Genera el asiento de cierre anual (<code>Closing Entry</code>) al 31 de diciembre para
            dejar en cero las cuentas de Ingresos y Gastos y trasladar el excedente o déficit neto a{" "}
            <strong>3.2.01 Excedente / Déficit de Ejercicios Anteriores</strong>.
          </Typography>

          <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} alignItems="center">
            <TextField
              size="small"
              label="Año Fiscal"
              type="number"
              value={fiscalYear}
              onChange={(e) => {
                setFiscalYear(e.target.value);
                setPreview(null);
              }}
              sx={{ width: 150 }}
            />
            <Button
              variant="outlined"
              startIcon={loading ? <CircularProgress size={14} /> : <EventAvailableIcon />}
              disabled={loading}
              onClick={() => void handlePreview()}
            >
              Calcular Vista Previa
            </Button>
          </Stack>

          {preview && (
            <>
              {preview.existing_closing_entry ? (
                <Alert severity="warning">
                  El ejercicio fiscal {preview.fiscal_year} ya cuenta con un asiento de cierre
                  activo (<strong>{preview.existing_closing_entry}</strong>). Si necesitas
                  recalcularlo, reviértelo primero desde el Libro Diario.
                </Alert>
              ) : !preview.has_entries ? (
                <Alert severity="success">
                  No hay saldos abiertos en cuentas de Ingresos o Gastos al {preview.closing_date}.
                </Alert>
              ) : (
                <>
                  <Alert severity="info" variant="outlined">
                    Corte <strong>{preview.closing_date}</strong> · Ingresos:{" "}
                    <strong>{formatMoney(preview.total_income_usd)}</strong> · Gastos:{" "}
                    <strong>{formatMoney(preview.total_expense_usd)}</strong> · Resultado Neto a{" "}
                    <code>3.2.01</code>:{" "}
                    <strong>{formatMoney(preview.net_result_usd)}</strong>
                  </Alert>

                  <TableContainer sx={{ border: "1px solid #E1E8EC", borderRadius: 1.5, maxHeight: 320 }}>
                    <Table size="small" stickyHeader>
                      <TableHead>
                        <TableRow>
                          <TableCell>Cuenta Nominal</TableCell>
                          <TableCell>Tipo</TableCell>
                          <TableCell align="right">Debe Cierre (USD)</TableCell>
                          <TableCell align="right">Haber Cierre (USD)</TableCell>
                        </TableRow>
                      </TableHead>
                      <TableBody>
                        {preview.lines.map((line) => (
                          <TableRow key={line.account}>
                            <TableCell>
                              {line.account_number ? `${line.account_number} · ` : ""}
                              {line.account_name}
                            </TableCell>
                            <TableCell>{line.root_type}</TableCell>
                            <TableCell align="right">
                              {line.debit_usd > 0 ? formatMoney(line.debit_usd) : "—"}
                            </TableCell>
                            <TableCell align="right">
                              {line.credit_usd > 0 ? formatMoney(line.credit_usd) : "—"}
                            </TableCell>
                          </TableRow>
                        ))}
                        <TableRow sx={{ bgcolor: "#F4F7F9" }}>
                          <TableCell colSpan={2} sx={{ fontWeight: 700 }}>
                            3.2.01 · Excedente / Déficit de Ejercicios Anteriores
                          </TableCell>
                          <TableCell align="right" sx={{ fontWeight: 700 }}>
                            {preview.net_result_usd < 0
                              ? formatMoney(Math.abs(preview.net_result_usd))
                              : "—"}
                          </TableCell>
                          <TableCell align="right" sx={{ fontWeight: 700 }}>
                            {preview.net_result_usd > 0 ? formatMoney(preview.net_result_usd) : "—"}
                          </TableCell>
                        </TableRow>
                      </TableBody>
                    </Table>
                  </TableContainer>

                  <FormControlLabel
                    control={
                      <Checkbox
                        checked={lockPeriod}
                        onChange={(e) => setLockPeriod(e.target.checked)}
                      />
                    }
                    label={`Bloquear automáticamente el período contable hasta ${preview.closing_date}`}
                  />
                </>
              )}
            </>
          )}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cerrar</Button>
        <Button
          variant="contained"
          disabled={
            loading ||
            !preview ||
            !preview.has_entries ||
            Boolean(preview.existing_closing_entry)
          }
          onClick={() => void handlePost()}
        >
          Contabilizar Cierre Fiscal
        </Button>
      </DialogActions>
    </Dialog>
  );
}
