import { useCallback, useEffect, useState } from "react";
import {
  Box,
  Button,
  Chip,
  CircularProgress,
  Collapse,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  MenuItem,
  Paper,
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
import CancelIcon from "@mui/icons-material/Cancel";
import PictureAsPdfIcon from "@mui/icons-material/PictureAsPdf";
import PaymentsIcon from "@mui/icons-material/Payments";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import ExpandLessIcon from "@mui/icons-material/ExpandLess";
import { condoApi } from "../api/condoApi";
import type {
  PayrollRunDetailResponse,
  PayrollSlipDetail,
  TreasuryAccountItem
} from "../types/condo";
import { formatMoney, todayIso } from "../utils/formatters";
import { useNotify } from "./NotificationContext";

interface PayrollRunDetailDialogProps {
  payrollRunName: string | null;
  accounts: TreasuryAccountItem[];
  onClose: () => void;
  onUpdated: () => Promise<void> | void;
}

export function PayrollRunDetailDialog({
  payrollRunName,
  accounts,
  onClose,
  onUpdated
}: PayrollRunDetailDialogProps) {
  const { notify } = useNotify();
  const [detail, setDetail] = useState<PayrollRunDetailResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [expandedSlip, setExpandedSlip] = useState<string | null>(null);
  const [payingSlip, setPayingSlip] = useState<PayrollSlipDetail | null>(null);
  const [payAccount, setPayAccount] = useState("");
  const [payAmount, setPayAmount] = useState("");
  const [payDate, setPayDate] = useState(todayIso());
  const [payRef, setPayRef] = useState("");
  const [payRate, setPayRate] = useState("");
  const [submittingPay, setSubmittingPay] = useState(false);

  const loadDetail = useCallback(async () => {
    if (!payrollRunName) return;
    setLoading(true);
    try {
      const res = await condoApi.getPayrollRunDetail(payrollRunName);
      setDetail(res);
    } finally {
      setLoading(false);
    }
  }, [payrollRunName]);

  useEffect(() => {
    if (!payrollRunName) {
      setDetail(null);
      setPayingSlip(null);
      return;
    }
    void loadDetail();
  }, [payrollRunName, loadDetail]);

  const handleOpenSlipPay = (slip: PayrollSlipDetail) => {
    setPayingSlip(slip);
    setPayAccount("");
    setPayAmount("");
    setPayDate(todayIso());
    setPayRef("");
    setPayRate("");
  };

  const handlePaySlip = async () => {
    if (!detail || !payingSlip || !payAccount) {
      notify("Selecciona la cuenta de tesorería para desembolsar.", "warning");
      return;
    }
    setSubmittingPay(true);
    try {
      await condoApi.payPayrollRun({
        payroll_run_name: detail.payroll_run.name,
        treasury_account: payAccount,
        worker_code: payingSlip.worker_code,
        ...(payAmount ? { amount_original: Number(payAmount) } : {}),
        movement_date: payDate,
        ...(payRate ? { exchange_rate: Number(payRate) } : {}),
        reference_number: payRef.trim()
      });
      notify(`Desembolso para ${payingSlip.worker_name} registrado.`, "success");
      setPayingSlip(null);
      await Promise.all([loadDetail(), onUpdated()]);
    } finally {
      setSubmittingPay(false);
    }
  };

  const handleCancelDisbursement = async (tmName: string) => {
    if (!window.confirm(`¿Revertir el desembolso ${tmName}? Se devolverá el saldo al banco y se recalcularán los recibos.`)) {
      return;
    }
    await condoApi.cancelPayrollDisbursement(tmName);
    notify(`Desembolso ${tmName} revertido.`, "info");
    await Promise.all([loadDetail(), onUpdated()]);
  };

  const handleCancelRun = async () => {
    if (!detail) return;
    if (
      !window.confirm(
        `¿Anular la corrida de nómina ${detail.payroll_run.name}? También se cancelarán los recibos, provisiones y el gasto común generado (si no ha sido liquidado).`
      )
    ) {
      return;
    }
    await condoApi.cancelPayrollRun(detail.payroll_run.name);
    notify(`Corrida ${detail.payroll_run.name} anulada.`, "info");
    onClose();
    await onUpdated();
  };

  const activeAccounts = accounts.filter((a) => a.status === "Activa");

  return (
    <Dialog open={Boolean(payrollRunName)} onClose={onClose} maxWidth="lg" fullWidth>
      <DialogTitle>
        <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" alignItems="center" spacing={1}>
          <Box>
            <Typography variant="h6" fontWeight={700}>
              Detalle de Nómina — {detail?.payroll_run.name || payrollRunName}
            </Typography>
            <Typography variant="caption" color="text.secondary">
              {detail
                ? `${detail.payroll_run.period_key} (${detail.payroll_run.period_sequence}) · Tasa ${detail.payroll_run.exchange_rate_usd_ves} VES/USD · Gasto: ${detail.payroll_run.generated_expense || "—"}`
                : "Cargando..."}
            </Typography>
          </Box>
          {detail && detail.payroll_run.docstatus === 1 && (
            <Button size="small" color="error" variant="outlined" startIcon={<CancelIcon />} onClick={() => void handleCancelRun()}>
              Anular Corrida
            </Button>
          )}
        </Stack>
      </DialogTitle>

      <DialogContent dividers>
        {loading && !detail ? (
          <Stack alignItems="center" sx={{ py: 5 }}>
            <CircularProgress />
          </Stack>
        ) : detail ? (
          <Stack spacing={2.5}>
            <Stack direction={{ xs: "column", md: "row" }} spacing={1.5}>
              <Paper variant="outlined" sx={{ p: 1.5, flex: 1 }}>
                <Typography variant="caption" color="text.secondary">Neto Trabajadores</Typography>
                <Typography variant="subtitle1" fontWeight={700}>
                  {formatMoney(detail.payroll_run.total_net_pay_usd)}
                </Typography>
                <Typography variant="caption" color="text.secondary">
                  {formatMoney(detail.payroll_run.total_net_pay_ves, "VES")}
                </Typography>
              </Paper>
              <Paper variant="outlined" sx={{ p: 1.5, flex: 1 }}>
                <Typography variant="caption" color="text.secondary">Aportes Patronales</Typography>
                <Typography variant="subtitle1" fontWeight={700}>
                  {formatMoney(detail.payroll_run.total_employer_contributions_usd)}
                </Typography>
              </Paper>
              <Paper variant="outlined" sx={{ p: 1.5, flex: 1 }}>
                <Typography variant="caption" color="text.secondary">Provisiones (2.2.02)</Typography>
                <Typography variant="subtitle1" fontWeight={700}>
                  {formatMoney(detail.payroll_run.total_provisions_usd)}
                </Typography>
              </Paper>
              <Paper variant="outlined" sx={{ p: 1.5, flex: 1, bgcolor: "#F4FAF8" }}>
                <Typography variant="caption" color="text.secondary">Pendiente por Pagar (Neto)</Typography>
                <Typography variant="subtitle1" fontWeight={700} color="primary.main">
                  {formatMoney(detail.payroll_run.outstanding_pay_usd)}
                </Typography>
              </Paper>
            </Stack>

            <Box>
              <Typography variant="subtitle2" fontWeight={700} sx={{ mb: 1 }}>
                Recibos Individuales — Art. 106 LOTTT ({detail.slips.length})
              </Typography>
              <TableContainer sx={{ border: "1px solid #E1E8EC", borderRadius: 1.5 }}>
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      <TableCell>Trabajador</TableCell>
                      <TableCell align="right">Asignaciones</TableCell>
                      <TableCell align="right">Deducciones</TableCell>
                      <TableCell align="right">Neto USD</TableCell>
                      <TableCell align="right">Pendiente</TableCell>
                      <TableCell>Estado</TableCell>
                      <TableCell align="right">Acciones</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {detail.slips.map((s) => {
                      const isExp = expandedSlip === s.name;
                      return (
                        <>
                          <TableRow key={s.name} hover>
                            <TableCell>
                              <Typography variant="body2" fontWeight={600}>
                                {s.worker_code} — {s.worker_name}
                              </Typography>
                              <Typography variant="caption" color="text.secondary">
                                {s.position_snapshot} · {s.name}
                              </Typography>
                            </TableCell>
                            <TableCell align="right">{formatMoney(s.gross_earnings_usd)}</TableCell>
                            <TableCell align="right">{formatMoney(s.total_deductions_usd)}</TableCell>
                            <TableCell align="right" sx={{ fontWeight: 700 }}>
                              {formatMoney(s.net_pay_usd)}
                            </TableCell>
                            <TableCell align="right">{formatMoney(s.outstanding_usd)}</TableCell>
                            <TableCell>
                              <Chip
                                size="small"
                                label={s.payment_status}
                                color={s.payment_status === "Pagado" ? "success" : "warning"}
                                variant="outlined"
                              />
                            </TableCell>
                            <TableCell align="right">
                              <Stack direction="row" spacing={0.5} justifyContent="flex-end">
                                <Button
                                  size="small"
                                  endIcon={isExp ? <ExpandLessIcon /> : <ExpandMoreIcon />}
                                  onClick={() => setExpandedSlip(isExp ? null : s.name)}
                                >
                                  Ítems
                                </Button>
                                <Button
                                  size="small"
                                  variant="outlined"
                                  startIcon={<PictureAsPdfIcon />}
                                  onClick={() => void condoApi.downloadPayrollSlipPdf(s.name)}
                                >
                                  PDF
                                </Button>
                                {s.outstanding_usd > 0 && (
                                  <Button
                                    size="small"
                                    variant="contained"
                                    startIcon={<PaymentsIcon />}
                                    onClick={() => handleOpenSlipPay(s)}
                                  >
                                    Pagar
                                  </Button>
                                )}
                              </Stack>
                            </TableCell>
                          </TableRow>
                          <TableRow key={`${s.name}-items`}>
                            <TableCell colSpan={7} sx={{ p: 0, borderBottom: isExp ? undefined : 0 }}>
                              <Collapse in={isExp} unmountOnExit>
                                <Box sx={{ p: 1.5, bgcolor: "#FAFBFD" }}>
                                  <Table size="small">
                                    <TableHead>
                                      <TableRow>
                                        <TableCell>Concepto</TableCell>
                                        <TableCell>Tipo</TableCell>
                                        <TableCell align="right">Monto USD</TableCell>
                                        <TableCell align="right">Equiv. VES</TableCell>
                                      </TableRow>
                                    </TableHead>
                                    <TableBody>
                                      {s.items.map((it, idx) => (
                                        <TableRow key={`${it.concept}-${idx}`}>
                                          <TableCell>
                                            {it.concept} · {it.concept_name}
                                          </TableCell>
                                          <TableCell>{it.concept_type}</TableCell>
                                          <TableCell align="right">{formatMoney(it.amount_usd)}</TableCell>
                                          <TableCell align="right">{formatMoney(it.amount_ves, "VES")}</TableCell>
                                        </TableRow>
                                      ))}
                                    </TableBody>
                                  </Table>
                                </Box>
                              </Collapse>
                            </TableCell>
                          </TableRow>
                        </>
                      );
                    })}
                  </TableBody>
                </Table>
              </TableContainer>
            </Box>

            {payingSlip && (
              <Paper variant="outlined" sx={{ p: 2, bgcolor: "#F4FAF8", borderColor: "#B7DFD4" }}>
                <Stack spacing={1.5}>
                  <Typography variant="subtitle2" fontWeight={700}>
                    Desembolsar a {payingSlip.worker_name} (pendiente: {formatMoney(payingSlip.outstanding_usd)})
                  </Typography>
                  <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                    <TextField
                      select
                      size="small"
                      label="Cuenta de Tesorería"
                      value={payAccount}
                      onChange={(e) => setPayAccount(e.target.value)}
                      sx={{ flex: 2 }}
                    >
                      {activeAccounts.map((a) => (
                        <MenuItem key={a.name} value={a.name}>
                          {a.account_name} ({a.currency} {formatMoney(a.current_balance, a.currency)})
                        </MenuItem>
                      ))}
                    </TextField>
                    <TextField
                      size="small"
                      label="Monto (vacío = total)"
                      type="number"
                      value={payAmount}
                      onChange={(e) => setPayAmount(e.target.value)}
                      sx={{ width: 170 }}
                    />
                    <TextField
                      size="small"
                      label="Fecha"
                      type="date"
                      value={payDate}
                      onChange={(e) => setPayDate(e.target.value)}
                      InputLabelProps={{ shrink: true }}
                    />
                  </Stack>
                  <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                    <TextField
                      size="small"
                      label="Tasa VES/USD (opcional)"
                      type="number"
                      value={payRate}
                      onChange={(e) => setPayRate(e.target.value)}
                      sx={{ width: 180 }}
                    />
                    <TextField
                      size="small"
                      label="Referencia Bancaria"
                      value={payRef}
                      onChange={(e) => setPayRef(e.target.value)}
                      sx={{ flex: 1 }}
                    />
                    <Button variant="outlined" onClick={() => setPayingSlip(null)}>
                      Cancelar
                    </Button>
                    <Button variant="contained" disabled={submittingPay} onClick={() => void handlePaySlip()}>
                      {submittingPay ? "Pagando..." : "Confirmar Pago"}
                    </Button>
                  </Stack>
                </Stack>
              </Paper>
            )}

            <Divider />

            <Box>
              <Typography variant="subtitle2" fontWeight={700} sx={{ mb: 1 }}>
                Historial de Desembolsos Vinculados ({detail.disbursements.length})
              </Typography>
              <TableContainer sx={{ border: "1px solid #E1E8EC", borderRadius: 1.5 }}>
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      <TableCell>Fecha / Movimiento</TableCell>
                      <TableCell>Cuenta</TableCell>
                      <TableCell>Destino</TableCell>
                      <TableCell align="right">Monto</TableCell>
                      <TableCell align="right">Equiv. USD</TableCell>
                      <TableCell align="right">Acción</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {detail.disbursements.length === 0 ? (
                      <TableRow>
                        <TableCell colSpan={6}>Sin desembolsos registrados aún.</TableCell>
                      </TableRow>
                    ) : (
                      detail.disbursements.map((d) => (
                        <TableRow key={d.name} sx={{ opacity: d.docstatus === 2 ? 0.55 : 1 }}>
                          <TableCell>
                            <Typography variant="body2">{d.movement_date}</Typography>
                            <Typography variant="caption" color="text.secondary">
                              {d.name} {d.reference_number ? `· ${d.reference_number}` : ""}
                            </Typography>
                          </TableCell>
                          <TableCell>{d.source_account_name || d.source_account}</TableCell>
                          <TableCell>
                            {d.statutory_entity ? (
                              <Chip size="small" label={`Parafiscal ${d.statutory_entity}`} color="info" variant="outlined" />
                            ) : d.payroll_slip ? (
                              `Recibo ${d.payroll_slip}`
                            ) : (
                              "Nómina Global"
                            )}
                          </TableCell>
                          <TableCell align="right">{formatMoney(d.source_amount, d.source_currency)}</TableCell>
                          <TableCell align="right" sx={{ fontWeight: 600 }}>
                            {formatMoney(d.amount_usd)}
                          </TableCell>
                          <TableCell align="right">
                            {d.docstatus === 1 ? (
                              <Button
                                size="small"
                                color="error"
                                startIcon={<CancelIcon />}
                                onClick={() => void handleCancelDisbursement(d.name)}
                              >
                                Revertir
                              </Button>
                            ) : (
                              <Chip size="small" label="Revertido" variant="outlined" />
                            )}
                          </TableCell>
                        </TableRow>
                      ))
                    )}
                  </TableBody>
                </Table>
              </TableContainer>
            </Box>
          </Stack>
        ) : null}
      </DialogContent>

      <DialogActions>
        <Button onClick={onClose}>Cerrar</Button>
      </DialogActions>
    </Dialog>
  );
}
