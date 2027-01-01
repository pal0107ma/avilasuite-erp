import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  MenuItem,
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
import PlaylistAddCheckIcon from "@mui/icons-material/PlaylistAddCheck";
import { condoApi } from "../api/condoApi";
import type { BatchLaborProvisionResponse } from "../types/condo";
import { formatMoney, todayIso } from "../utils/formatters";
import { useNotify } from "./NotificationContext";

interface BatchLaborProvisionDialogProps {
  open: boolean;
  onClose: () => void;
  onCompleted: () => Promise<void> | void;
}

export function BatchLaborProvisionDialog({
  open,
  onClose,
  onCompleted
}: BatchLaborProvisionDialogProps) {
  const { notify } = useNotify();
  const [movementType, setMovementType] = useState<
    "Provisión Trimestral" | "Intereses Prestaciones" | "Días Adicionales"
  >("Provisión Trimestral");
  const [movementDate, setMovementDate] = useState(todayIso());
  const [referencePeriod, setReferencePeriod] = useState("");
  const [annualRate, setAnnualRate] = useState("");
  const [preview, setPreview] = useState<BatchLaborProvisionResponse | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!open) {
      setPreview(null);
      return;
    }
    setMovementType("Provisión Trimestral");
    setMovementDate(todayIso());
    setReferencePeriod("");
    setAnnualRate("");
    setPreview(null);
  }, [open]);

  const handlePreview = async () => {
    setLoading(true);
    try {
      const res = await condoApi.previewBatchLaborProvision({
        movement_type: movementType,
        movement_date: movementDate,
        ...(referencePeriod.trim() ? { reference_period: referencePeriod.trim() } : {}),
        ...(annualRate ? { annual_interest_rate: Number(annualRate) } : {})
      });
      setPreview(res);
    } finally {
      setLoading(false);
    }
  };

  const handleRun = async () => {
    if (!preview || preview.eligible_count === 0) return;
    setLoading(true);
    try {
      const res = await condoApi.runBatchLaborProvision({
        movement_type: movementType,
        movement_date: movementDate,
        ...(referencePeriod.trim() ? { reference_period: referencePeriod.trim() } : {}),
        ...(annualRate ? { annual_interest_rate: Number(annualRate) } : {})
      });
      notify(
        `${res.created_count || 0} movimiento(s) de '${movementType}' contabilizados en lote (${formatMoney(res.total_usd)}).`,
        "success"
      );
      onClose();
      await onCompleted();
    } finally {
      setLoading(false);
    }
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>Generación en Lote de Provisiones LOTTT (Antiduplicados)</DialogTitle>
      <DialogContent dividers>
        <Stack spacing={2} sx={{ mt: 0.5 }}>
          <Typography variant="body2" color="text.secondary">
            Calcula y acredita en 1 paso la Provisión Trimestral (15 días Art. 142a), Intereses
            mensuales sobre Prestaciones o Días Adicionales por Antigüedad (Art. 142b) para todos
            los trabajadores activos, omitiendo automáticamente a los ya provisionados en el período.
          </Typography>

          <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
            <TextField
              select
              size="small"
              label="Tipo de Provisión"
              value={movementType}
              onChange={(e) => {
                setMovementType(
                  e.target.value as
                    | "Provisión Trimestral"
                    | "Intereses Prestaciones"
                    | "Días Adicionales"
                );
                setPreview(null);
              }}
              sx={{ flex: 1 }}
            >
              <MenuItem value="Provisión Trimestral">Provisión Trimestral (15 días Art. 142a)</MenuItem>
              <MenuItem value="Intereses Prestaciones">Intereses sobre Prestaciones (BCV)</MenuItem>
              <MenuItem value="Días Adicionales">Días Adicionales Antigüedad (Art. 142b)</MenuItem>
            </TextField>
            <TextField
              size="small"
              label="Fecha"
              type="date"
              value={movementDate}
              onChange={(e) => {
                setMovementDate(e.target.value);
                setPreview(null);
              }}
              InputLabelProps={{ shrink: true }}
            />
            <TextField
              size="small"
              label="Período Ref. (auto)"
              value={referencePeriod}
              onChange={(e) => {
                setReferencePeriod(e.target.value);
                setPreview(null);
              }}
              placeholder={
                movementType === "Provisión Trimestral"
                  ? "Ej. 2026-Q4"
                  : movementType === "Intereses Prestaciones"
                    ? "Ej. 2026-12"
                    : "Auto (AÑO-N)"
              }
            />
            {movementType === "Intereses Prestaciones" && (
              <TextField
                size="small"
                label="Tasa Anual % (opcional)"
                type="number"
                value={annualRate}
                onChange={(e) => setAnnualRate(e.target.value)}
                sx={{ width: 150 }}
              />
            )}
          </Stack>

          <Stack direction="row">
            <Button
              variant="outlined"
              startIcon={loading ? <CircularProgress size={14} /> : <PlaylistAddCheckIcon />}
              disabled={loading}
              onClick={() => void handlePreview()}
            >
              Calcular Vista Previa
            </Button>
          </Stack>

          {preview && (
            <>
              <Alert severity={preview.eligible_count > 0 ? "info" : "success"} variant="outlined">
                Trabajadores elegibles: <strong>{preview.eligible_count}</strong> de{" "}
                <strong>{preview.items.length}</strong> · Monto total a provisionar:{" "}
                <strong>{formatMoney(preview.total_usd)}</strong>
              </Alert>

              <TableContainer sx={{ border: "1px solid #E1E8EC", borderRadius: 1.5, maxHeight: 320 }}>
                <Table size="small" stickyHeader>
                  <TableHead>
                    <TableRow>
                      <TableCell>Trabajador</TableCell>
                      <TableCell>Período</TableCell>
                      <TableCell align="right">Sal. Integral</TableCell>
                      <TableCell align="right">Días</TableCell>
                      <TableCell align="right">Monto USD</TableCell>
                      <TableCell>Estado</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {preview.items.map((item) => (
                      <TableRow key={item.worker} sx={{ opacity: item.eligible ? 1 : 0.6 }}>
                        <TableCell>
                          <Typography variant="body2" fontWeight={600}>
                            {item.worker_code} — {item.full_name}
                          </Typography>
                        </TableCell>
                        <TableCell>{item.reference_period}</TableCell>
                        <TableCell align="right">{formatMoney(item.daily_integral_usd)}</TableCell>
                        <TableCell align="right">{item.days_applied}</TableCell>
                        <TableCell align="right" sx={{ fontWeight: 700 }}>
                          {formatMoney(item.amount_usd)}
                        </TableCell>
                        <TableCell>
                          {item.eligible ? (
                            <Chip size="small" label="Elegible" color="success" variant="outlined" />
                          ) : (
                            <Typography variant="caption" color="text.secondary">
                              {item.skip_reason}
                            </Typography>
                          )}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableContainer>
            </>
          )}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cerrar</Button>
        <Button
          variant="contained"
          disabled={loading || !preview || preview.eligible_count === 0}
          onClick={() => void handleRun()}
        >
          Contabilizar Lote ({preview?.eligible_count ?? 0})
        </Button>
      </DialogActions>
    </Dialog>
  );
}
