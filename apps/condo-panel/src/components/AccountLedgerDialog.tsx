import { useCallback, useEffect, useState } from "react";
import {
  Box,
  Button,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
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
import DownloadIcon from "@mui/icons-material/Download";
import RefreshIcon from "@mui/icons-material/Refresh";
import VisibilityIcon from "@mui/icons-material/Visibility";
import { condoApi } from "../api/condoApi";
import type { AccountLedgerResponse } from "../types/condo";
import { formatMoney } from "../utils/formatters";

interface AccountLedgerDialogProps {
  accountName: string | null;
  initialFromDate: string;
  initialToDate: string;
  onClose: () => void;
  onInspectJournalEntry?: (jeName: string) => void;
}

export function AccountLedgerDialog({
  accountName,
  initialFromDate,
  initialToDate,
  onClose,
  onInspectJournalEntry
}: AccountLedgerDialogProps) {
  const [fromDate, setFromDate] = useState(initialFromDate);
  const [toDate, setToDate] = useState(initialToDate);
  const [data, setData] = useState<AccountLedgerResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState(false);

  useEffect(() => {
    setFromDate(initialFromDate);
    setToDate(initialToDate);
  }, [initialFromDate, initialToDate, accountName]);

  const loadLedger = useCallback(async () => {
    if (!accountName) return;
    setLoading(true);
    try {
      const res = await condoApi.getAccountLedger(accountName, fromDate, toDate);
      setData(res);
    } finally {
      setLoading(false);
    }
  }, [accountName, fromDate, toDate]);

  useEffect(() => {
    if (!accountName) {
      setData(null);
      return;
    }
    void loadLedger();
  }, [accountName, loadLedger]);

  const handleExport = async (fmt: "xlsx" | "csv") => {
    if (!accountName) return;
    setExporting(true);
    try {
      await condoApi.downloadAccountingReport({
        report_type: "account_ledger",
        file_format: fmt,
        account: accountName,
        from_date: fromDate,
        to_date: toDate
      });
    } finally {
      setExporting(false);
    }
  };

  const isVes = data?.account_currency === "VES";

  return (
    <Dialog open={Boolean(accountName)} onClose={onClose} maxWidth="lg" fullWidth>
      <DialogTitle>
        <Stack
          direction={{ xs: "column", sm: "row" }}
          justifyContent="space-between"
          alignItems={{ xs: "flex-start", sm: "center" }}
          spacing={1}
        >
          <Box>
            <Typography variant="h6" fontWeight={700}>
              Mayor Analítico — {data?.account_number ? `${data.account_number} · ` : ""}
              {data?.account_name || accountName}
            </Typography>
            <Typography variant="caption" color="text.secondary">
              {data ? `${data.root_type} · Moneda ${data.account_currency}` : "Cargando cuenta..."}
            </Typography>
          </Box>
          <Stack direction="row" spacing={1}>
            <Button
              size="small"
              variant="outlined"
              startIcon={<DownloadIcon />}
              disabled={exporting || !data}
              onClick={() => void handleExport("xlsx")}
            >
              XLSX
            </Button>
            <Button
              size="small"
              variant="outlined"
              startIcon={<DownloadIcon />}
              disabled={exporting || !data}
              onClick={() => void handleExport("csv")}
            >
              CSV
            </Button>
          </Stack>
        </Stack>
      </DialogTitle>

      <DialogContent dividers>
        <Stack spacing={2}>
          <Stack
            direction={{ xs: "column", sm: "row" }}
            spacing={1.5}
            alignItems={{ xs: "stretch", sm: "center" }}
          >
            <TextField
              size="small"
              label="Desde"
              type="date"
              value={fromDate}
              onChange={(e) => setFromDate(e.target.value)}
              InputLabelProps={{ shrink: true }}
            />
            <TextField
              size="small"
              label="Hasta"
              type="date"
              value={toDate}
              onChange={(e) => setToDate(e.target.value)}
              InputLabelProps={{ shrink: true }}
            />
            <Button
              size="small"
              variant="contained"
              startIcon={loading ? <CircularProgress size={14} color="inherit" /> : <RefreshIcon />}
              disabled={loading}
              onClick={() => void loadLedger()}
            >
              Consultar
            </Button>
          </Stack>

          {loading && !data ? (
            <Stack alignItems="center" sx={{ py: 5 }}>
              <CircularProgress />
            </Stack>
          ) : data ? (
            <>
              <Stack direction={{ xs: "column", md: "row" }} spacing={1.5}>
                <Paper variant="outlined" sx={{ p: 1.5, flex: 1, bgcolor: "#FAFBFD" }}>
                  <Typography variant="caption" color="text.secondary">
                    Saldo Inicial ({data.from_date})
                  </Typography>
                  <Typography variant="subtitle1" fontWeight={700}>
                    {formatMoney(data.opening_balance_usd)}
                  </Typography>
                  {isVes && (
                    <Typography variant="caption" color="text.secondary">
                      {formatMoney(data.opening_balance_account_currency, "VES")}
                    </Typography>
                  )}
                </Paper>
                <Paper variant="outlined" sx={{ p: 1.5, flex: 1, bgcolor: "#FAFBFD" }}>
                  <Typography variant="caption" color="text.secondary">
                    Débitos Período
                  </Typography>
                  <Typography variant="subtitle1" fontWeight={700}>
                    {formatMoney(data.total_debit_usd)}
                  </Typography>
                </Paper>
                <Paper variant="outlined" sx={{ p: 1.5, flex: 1, bgcolor: "#FAFBFD" }}>
                  <Typography variant="caption" color="text.secondary">
                    Créditos Período
                  </Typography>
                  <Typography variant="subtitle1" fontWeight={700}>
                    {formatMoney(data.total_credit_usd)}
                  </Typography>
                </Paper>
                <Paper variant="outlined" sx={{ p: 1.5, flex: 1, bgcolor: "#F1F8F6", borderColor: "#B7DFD4" }}>
                  <Typography variant="caption" color="text.secondary">
                    Saldo Final ({data.to_date})
                  </Typography>
                  <Typography variant="subtitle1" fontWeight={700} color="primary.main">
                    {formatMoney(data.closing_balance_usd)}
                  </Typography>
                  {isVes && (
                    <Typography variant="caption" color="text.secondary">
                      {formatMoney(data.closing_balance_account_currency, "VES")}
                    </Typography>
                  )}
                </Paper>
              </Stack>

              <TableContainer sx={{ border: "1px solid #E1E8EC", borderRadius: 1.5, maxHeight: 430 }}>
                <Table size="small" stickyHeader>
                  <TableHead>
                    <TableRow>
                      <TableCell>Fecha</TableCell>
                      <TableCell>Asiento</TableCell>
                      <TableCell>Concepto</TableCell>
                      <TableCell align="right">Debe (USD)</TableCell>
                      <TableCell align="right">Haber (USD)</TableCell>
                      <TableCell align="right">Saldo USD</TableCell>
                      {isVes && <TableCell align="right">Saldo VES</TableCell>}
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    <TableRow sx={{ bgcolor: "#F7FAFC" }}>
                      <TableCell>{data.from_date}</TableCell>
                      <TableCell colSpan={2} sx={{ fontWeight: 600 }}>
                        Saldo de apertura al inicio del período
                      </TableCell>
                      <TableCell align="right">—</TableCell>
                      <TableCell align="right">—</TableCell>
                      <TableCell align="right" sx={{ fontWeight: 700 }}>
                        {formatMoney(data.opening_balance_usd)}
                      </TableCell>
                      {isVes && (
                        <TableCell align="right" sx={{ fontWeight: 700 }}>
                          {formatMoney(data.opening_balance_account_currency, "VES")}
                        </TableCell>
                      )}
                    </TableRow>
                    {data.rows.length === 0 ? (
                      <TableRow>
                        <TableCell colSpan={isVes ? 7 : 6}>
                          Sin movimientos en el rango seleccionado.
                        </TableCell>
                      </TableRow>
                    ) : (
                      data.rows.map((r) => (
                        <TableRow key={r.name} hover>
                          <TableCell sx={{ whiteSpace: "nowrap" }}>{r.posting_date}</TableCell>
                          <TableCell sx={{ whiteSpace: "nowrap" }}>
                            <Stack direction="row" spacing={0.5} alignItems="center">
                              <Typography variant="body2" fontWeight={600}>
                                {r.voucher_no}
                              </Typography>
                              {onInspectJournalEntry && r.voucher_no && (
                                <Button
                                  size="small"
                                  sx={{ minWidth: 0, p: 0.25 }}
                                  onClick={() => onInspectJournalEntry(r.voucher_no)}
                                  title="Ver asiento completo"
                                >
                                  <VisibilityIcon fontSize="inherit" />
                                </Button>
                              )}
                            </Stack>
                            {r.voucher_type && r.voucher_type !== "Journal Entry" && (
                              <Chip size="small" label={r.voucher_type} variant="outlined" sx={{ mt: 0.25 }} />
                            )}
                          </TableCell>
                          <TableCell>
                            <Typography variant="body2">{r.remarks || "—"}</Typography>
                          </TableCell>
                          <TableCell align="right">
                            {r.debit_usd > 0 ? formatMoney(r.debit_usd) : "—"}
                          </TableCell>
                          <TableCell align="right">
                            {r.credit_usd > 0 ? formatMoney(r.credit_usd) : "—"}
                          </TableCell>
                          <TableCell align="right" sx={{ fontWeight: 600 }}>
                            {formatMoney(r.running_balance_usd)}
                          </TableCell>
                          {isVes && (
                            <TableCell align="right" sx={{ fontWeight: 600 }}>
                              {formatMoney(r.running_balance_account_currency, "VES")}
                            </TableCell>
                          )}
                        </TableRow>
                      ))
                    )}
                  </TableBody>
                </Table>
              </TableContainer>
            </>
          ) : null}
        </Stack>
      </DialogContent>

      <DialogActions>
        <Button onClick={onClose}>Cerrar</Button>
      </DialogActions>
    </Dialog>
  );
}
