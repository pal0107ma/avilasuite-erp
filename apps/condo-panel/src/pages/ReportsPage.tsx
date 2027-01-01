import { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Box,
  Button,
  CircularProgress,
  FormControlLabel,
  Paper,
  Stack,
  Switch,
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
import AutoAwesomeIcon from "@mui/icons-material/AutoAwesome";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import DownloadIcon from "@mui/icons-material/Download";
import { condoApi } from "../api/condoApi";
import { useNotify } from "../components/NotificationContext";
import { useCondo } from "../context/CondoContext";
import type { AiAssemblySummaryResponse, AssemblyFinancialReportResponse } from "../types/condo";
import { formatMoney, todayIso } from "../utils/formatters";

export function ReportsPage() {
  const { notify } = useNotify();
  const { aiStatus, dataRefreshTick, refreshAiStatus } = useCondo();
  const [tab, setTab] = useState(0);
  const [asOfDate, setAsOfDate] = useState(todayIso());
  const [periodKey, setPeriodKey] = useState("");
  const [hideSalaries, setHideSalaries] = useState(true);
  const [report, setReport] = useState<AssemblyFinancialReportResponse | null>(null);
  const [aiSummary, setAiSummary] = useState<AiAssemblySummaryResponse | null>(null);
  const [summarizingAi, setSummarizingAi] = useState(false);

  const loadReport = useCallback(async () => {
    const data = await condoApi.getAssemblyFinancialReport({
      ...(periodKey.trim() ? { period_key: periodKey.trim() } : {}),
      as_of_date: asOfDate,
      hide_individual_salaries: hideSalaries ? 1 : 0
    });
    setReport(data);
  }, [asOfDate, periodKey, hideSalaries]);

  useEffect(() => {
    void loadReport();
  }, [loadReport, dataRefreshTick]);

  const handleSummarizeWithAi = async () => {
    setSummarizingAi(true);
    try {
      const res = await condoApi.aiSummarizeAssemblyReport({
        ...(periodKey.trim() ? { period_key: periodKey.trim() } : {}),
        as_of_date: asOfDate,
        hide_individual_salaries: hideSalaries ? 1 : 0
      });
      setAiSummary(res);
      void refreshAiStatus();
    } finally {
      setSummarizingAi(false);
    }
  };

  const handleExport = async (reportType: string, fileFormat: "xlsx" | "csv") => {
    await condoApi.downloadFinancialReport({
      report_type: reportType,
      file_format: fileFormat,
      ...(periodKey.trim() ? { period_key: periodKey.trim() } : {}),
      as_of_date: asOfDate,
      hide_individual_salaries: hideSalaries ? 1 : 0
    });
    notify(`Reporte '${reportType}' descargado en formato ${fileFormat.toUpperCase()}.`, "success");
  };

  return (
    <Stack spacing={3}>
      <Stack
        direction={{ xs: "column", md: "row" }}
        justifyContent="space-between"
        alignItems={{ xs: "flex-start", md: "center" }}
        spacing={2}
      >
        <Box>
          <Typography variant="h5" fontWeight={700}>
            Reportes Financieros para Asamblea
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            Conciliación de ingresos/egresos, gastos por categoría, fondos, morosidad y pasivo laboral en XLSX y CSV.
          </Typography>
        </Box>
        <Stack direction="row" spacing={1} flexWrap="wrap" alignItems="center">
          <TextField
            size="small"
            label="Período (opcional)"
            placeholder="YYYY-MM"
            value={periodKey}
            onChange={(e) => setPeriodKey(e.target.value)}
            sx={{ width: 135 }}
          />
          <TextField
            size="small"
            label="Corte"
            type="date"
            InputLabelProps={{ shrink: true }}
            value={asOfDate}
            onChange={(e) => setAsOfDate(e.target.value)}
          />
          <Button variant="contained" startIcon={<DownloadIcon />} onClick={() => void handleExport("assembly", "xlsx")}>
            Paquete XLSX
          </Button>
          <Button variant="outlined" startIcon={<DownloadIcon />} onClick={() => void handleExport("assembly", "csv")}>
            Resumen CSV
          </Button>
          {aiStatus?.available && (
            <Button
              variant="outlined"
              color="secondary"
              startIcon={summarizingAi ? <CircularProgress size={16} /> : <AutoAwesomeIcon />}
              disabled={summarizingAi}
              onClick={() => void handleSummarizeWithAi()}
            >
              {summarizingAi ? "Generando..." : "Resumen Ejecutivo IA"}
            </Button>
          )}
        </Stack>
      </Stack>

      {aiSummary && (
        <Paper
          variant="outlined"
          sx={{ p: 2.5, bgcolor: "#FAFBFD", borderColor: "#CBDDE3", borderRadius: 2 }}
        >
          <Stack spacing={1.5}>
            <Stack direction="row" justifyContent="space-between" alignItems="center" spacing={1}>
              <Stack direction="row" spacing={1} alignItems="center">
                <AutoAwesomeIcon color="primary" fontSize="small" />
                <Typography variant="subtitle1" fontWeight={700}>
                  {aiSummary.headline || "Resumen Ejecutivo para Asamblea"}
                </Typography>
              </Stack>
              <Button
                size="small"
                startIcon={<ContentCopyIcon />}
                onClick={() => {
                  const full = [
                    aiSummary.headline,
                    "",
                    aiSummary.narrative_summary,
                    ...(aiSummary.highlights.length
                      ? ["", "Puntos clave:", ...aiSummary.highlights.map((h) => `• ${h}`)]
                      : []),
                    ...(aiSummary.risks.length
                      ? ["", "Puntos de atención:", ...aiSummary.risks.map((r) => `• ${r}`)]
                      : [])
                  ].join("\n");
                  void navigator.clipboard
                    ?.writeText(full)
                    .then(() => notify("Resumen ejecutivo copiado al portapapeles.", "success"));
                }}
              >
                Copiar para Acta
              </Button>
            </Stack>
            <Typography variant="body2" sx={{ whiteSpace: "pre-wrap" }}>
              {aiSummary.narrative_summary}
            </Typography>
            {aiSummary.highlights.length > 0 && (
              <Alert severity="success" variant="outlined">
                <strong>Puntos clave:</strong>
                <Box component="ul" sx={{ m: 0, pl: 2 }}>
                  {aiSummary.highlights.map((h, idx) => (
                    <li key={idx}>{h}</li>
                  ))}
                </Box>
              </Alert>
            )}
            {aiSummary.risks.length > 0 && (
              <Alert severity="warning" variant="outlined">
                <strong>Puntos de atención:</strong>
                <Box component="ul" sx={{ m: 0, pl: 2 }}>
                  {aiSummary.risks.map((r, idx) => (
                    <li key={idx}>{r}</li>
                  ))}
                </Box>
              </Alert>
            )}
          </Stack>
        </Paper>
      )}

      <Paper variant="outlined" sx={{ borderColor: "#E1E8EC" }}>
        <Tabs value={tab} onChange={(_, v: number) => setTab(v)} sx={{ borderBottom: "1px solid #E1E8EC", px: 2 }}>
          <Tab label="Ingresos vs. Egresos" />
          <Tab label="Gastos por Categoría" />
          <Tab label="Fondos y Tesorería" />
          <Tab label="Pasivo Laboral LOTTT" />
        </Tabs>

        {report && tab === 0 && (
          <TableContainer sx={{ p: 2 }}>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Base</TableCell>
                  <TableCell>Indicador</TableCell>
                  <TableCell align="right">Valor</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                <TableRow>
                  <TableCell>Caja</TableCell>
                  <TableCell>Ingresos Equiv. USD</TableCell>
                  <TableCell align="right">{formatMoney(report.income_vs_expense.cash_basis.income_total_equiv_usd)}</TableCell>
                </TableRow>
                <TableRow>
                  <TableCell>Caja</TableCell>
                  <TableCell>Egresos Equiv. USD</TableCell>
                  <TableCell align="right">{formatMoney(report.income_vs_expense.cash_basis.expense_total_equiv_usd)}</TableCell>
                </TableRow>
                <TableRow>
                  <TableCell>Caja</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Flujo Neto Equiv. USD</TableCell>
                  <TableCell align="right" sx={{ fontWeight: 700 }}>
                    {formatMoney(report.income_vs_expense.cash_basis.net_cash_equiv_usd)}
                  </TableCell>
                </TableRow>
                <TableRow>
                  <TableCell>Devengado</TableCell>
                  <TableCell>Facturado en Avisos USD</TableCell>
                  <TableCell align="right">{formatMoney(report.income_vs_expense.accrual_basis.billed_notices_usd)}</TableCell>
                </TableRow>
                <TableRow>
                  <TableCell>Devengado</TableCell>
                  <TableCell>Tasa de Cobranza</TableCell>
                  <TableCell align="right">{report.income_vs_expense.accrual_basis.collection_rate_percent}%</TableCell>
                </TableRow>
                <TableRow>
                  <TableCell>Devengado</TableCell>
                  <TableCell>Total Gastos Sometidos USD</TableCell>
                  <TableCell align="right">{formatMoney(report.income_vs_expense.accrual_basis.total_expenses_usd)}</TableCell>
                </TableRow>
              </TableBody>
            </Table>
          </TableContainer>
        )}

        {report && tab === 1 && (
          <TableContainer sx={{ p: 2 }}>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Categoría</TableCell>
                  <TableCell align="right">Gastos</TableCell>
                  <TableCell align="right">Común USD</TableCell>
                  <TableCell align="right">Exclusivo USD</TableCell>
                  <TableCell align="right">Total USD</TableCell>
                  <TableCell align="right">%</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {report.expenses_by_category.categories.map((c) => (
                  <TableRow key={c.category}>
                    <TableCell sx={{ fontWeight: 600 }}>{c.category}</TableCell>
                    <TableCell align="right">{c.count}</TableCell>
                    <TableCell align="right">{formatMoney(c.common_usd)}</TableCell>
                    <TableCell align="right">{formatMoney(c.exclusive_usd)}</TableCell>
                    <TableCell align="right" sx={{ fontWeight: 600 }}>
                      {formatMoney(c.total_usd)}
                    </TableCell>
                    <TableCell align="right">{c.share_percent}%</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        )}

        {report && tab === 2 && (
          <TableContainer sx={{ p: 2 }}>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Fondo</TableCell>
                  <TableCell>Tipo</TableCell>
                  <TableCell align="right">Obligación USD</TableCell>
                  <TableCell align="right">Efectivo Equiv. USD</TableCell>
                  <TableCell align="right">Variación</TableCell>
                  <TableCell align="right">Cobertura</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {report.funds_reconciliation.funds.map((f) => (
                  <TableRow key={f.fund_name}>
                    <TableCell sx={{ fontWeight: 600 }}>{f.fund_name}</TableCell>
                    <TableCell>{f.fund_type}</TableCell>
                    <TableCell align="right">{formatMoney(f.accounting_balance_usd)}</TableCell>
                    <TableCell align="right">{formatMoney(f.available_cash_equiv_usd)}</TableCell>
                    <TableCell align="right">{formatMoney(f.liquidity_variance_usd)}</TableCell>
                    <TableCell align="right">{f.coverage_percent}%</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        )}

        {report && tab === 3 && (
          <Box sx={{ p: 2 }}>
            <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1.5 }}>
              <FormControlLabel
                control={<Switch checked={hideSalaries} onChange={(e) => setHideSalaries(e.target.checked)} />}
                label="Modo Junta / Asamblea (ocultar sueldos individuales)"
              />
              <Button size="small" startIcon={<DownloadIcon />} onClick={() => void handleExport("labor_liability", "xlsx")}>
                Exportar Pasivo XLSX
              </Button>
            </Stack>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Concepto Consolidado</TableCell>
                  <TableCell align="right">Monto USD</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                <TableRow>
                  <TableCell>Garantía Acumulada (Art. 142a/b)</TableCell>
                  <TableCell align="right">{formatMoney(report.labor_liability.summary.total_accumulated_guarantee_usd)}</TableCell>
                </TableRow>
                <TableRow>
                  <TableCell>Retroactividad Comparativa (Art. 142c)</TableCell>
                  <TableCell align="right">{formatMoney(report.labor_liability.summary.total_retroactive_prestaciones_usd)}</TableCell>
                </TableRow>
                <TableRow>
                  <TableCell sx={{ fontWeight: 700 }}>Pasivo Laboral Neto Total</TableCell>
                  <TableCell align="right" sx={{ fontWeight: 700 }}>
                    {formatMoney(report.labor_liability.summary.total_net_liability_usd)}
                  </TableCell>
                </TableRow>
                <TableRow>
                  <TableCell>Efectivo Disponible en Fondo Prestaciones</TableCell>
                  <TableCell align="right">{formatMoney(report.labor_liability.summary.payroll_fund_cash_usd)}</TableCell>
                </TableRow>
                <TableRow>
                  <TableCell>Cobertura del Fondo</TableCell>
                  <TableCell align="right">{report.labor_liability.summary.coverage_percent}%</TableCell>
                </TableRow>
              </TableBody>
            </Table>
          </Box>
        )}
      </Paper>
    </Stack>
  );
}
