import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Alert,
  Box,
  Button,
  Paper,
  Skeleton,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Typography
} from "@mui/material";
import DownloadIcon from "@mui/icons-material/Download";
import RefreshIcon from "@mui/icons-material/Refresh";
import { condoApi } from "../api/condoApi";
import { useNotify } from "../components/NotificationContext";
import { StatCard } from "../components/StatCard";
import { useCondo } from "../context/CondoContext";
import type { AssemblyFinancialReportResponse } from "../types/condo";
import { formatMoney, todayIso } from "../utils/formatters";

export function DashboardPage() {
  const navigate = useNavigate();
  const { context, refresh: refreshContext } = useCondo();
  const { notify } = useNotify();
  const [report, setReport] = useState<AssemblyFinancialReportResponse | null>(null);
  const [loading, setLoading] = useState(true);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const data = await condoApi.getAssemblyFinancialReport({
        as_of_date: todayIso(),
        hide_individual_salaries: 1
      });
      setReport(data);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleRefresh = async () => {
    await Promise.all([refreshContext(), loadData()]);
  };

  const handleExportAssembly = async () => {
    await condoApi.downloadFinancialReport({
      report_type: "assembly",
      file_format: "xlsx",
      as_of_date: todayIso(),
      hide_individual_salaries: 1
    });
    notify("Paquete financiero de asamblea (.xlsx) descargado.", "success");
  };

  const ex = report?.executive_summary;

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
            Resumen Ejecutivo
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            {context?.condominium.condominium_name || "Condominio"} · Corte al {todayIso()}
          </Typography>
        </Box>
        <Stack direction="row" spacing={1}>
          <Button variant="outlined" startIcon={<RefreshIcon />} onClick={() => void handleRefresh()}>
            Actualizar
          </Button>
          <Button variant="contained" startIcon={<DownloadIcon />} onClick={() => void handleExportAssembly()}>
            Exportar Asamblea XLSX
          </Button>
        </Stack>
      </Stack>

      {!context?.latest_exchange_rate && !loading && (
        <Alert
          severity="warning"
          variant="outlined"
          action={
            <Button size="small" color="inherit" onClick={() => navigate("/settings")}>
              Registrar tasa
            </Button>
          }
        >
          Aún no hay una tasa USD/VES registrada. Registra una tasa BCV en Configuración para habilitar conversiones automáticas.
        </Alert>
      )}

      {loading || !ex ? (
        <Box
          sx={{
            display: "grid",
            gridTemplateColumns: { xs: "1fr", sm: "repeat(2, 1fr)", lg: "repeat(4, 1fr)" },
            gap: 2
          }}
        >
          {[1, 2, 3, 4].map((i) => (
            <Skeleton key={i} variant="rounded" height={110} />
          ))}
        </Box>
      ) : (
        <>
          <Box
            sx={{
              display: "grid",
              gridTemplateColumns: { xs: "1fr", sm: "repeat(2, 1fr)", lg: "repeat(4, 1fr)" },
              gap: 2
            }}
          >
            <StatCard
              label="Cuentas por Cobrar"
              value={formatMoney(ex.accounts_receivable_usd, "USD")}
              helper={
                ex.accounts_receivable_ves
                  ? `${formatMoney(ex.accounts_receivable_ves, "VES")} · ${ex.delinquent_units}/${ex.total_units} morosas`
                  : `${ex.delinquent_units}/${ex.total_units} unidades morosas`
              }
              accent={Number(ex.overdue_receivable_usd) > 0 ? "warning" : "success"}
            />
            <StatCard
              label="Tesorería Total (Equiv. USD)"
              value={formatMoney(ex.total_treasury_equiv_usd, "USD")}
              helper={`Flujo neto caja: ${formatMoney(ex.net_cash_flow_equiv_usd, "USD")}`}
              accent="primary"
            />
            <StatCard
              label="Obligación Fondos"
              value={formatMoney(ex.total_funds_accounting_usd, "USD")}
              helper={`Saldos a favor unidades: ${formatMoney(ex.unit_credit_balances_usd, "USD")}`}
              accent="primary"
            />
            <StatCard
              label="Pasivo Laboral LOTTT"
              value={formatMoney(ex.total_labor_liability_usd, "USD")}
              helper={`Cobertura fondo: ${ex.labor_liability_coverage_percent}%`}
              accent={Number(ex.labor_liability_coverage_percent) < 100 ? "error" : "success"}
            />
          </Box>

          <Box
            sx={{
              display: "grid",
              gridTemplateColumns: { xs: "1fr", lg: "1fr 1fr" },
              gap: 2.5
            }}
          >
            <Paper variant="outlined" sx={{ p: 2.5, borderColor: "#E1E8EC" }}>
              <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1.5 }}>
                <Typography variant="subtitle1" fontWeight={700}>
                  Morosidad por Antigüedad
                </Typography>
                <Button size="small" onClick={() => navigate("/collections")}>
                  Ver cobranza
                </Button>
              </Stack>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Tramo</TableCell>
                    <TableCell align="right">Unidades</TableCell>
                    <TableCell align="right">Pendiente USD</TableCell>
                    <TableCell align="right">Vencido USD</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {Object.entries(report.delinquency.buckets).map(([bucket, info]) => (
                    <TableRow key={bucket}>
                      <TableCell>{bucket}</TableCell>
                      <TableCell align="right">{info.unit_count}</TableCell>
                      <TableCell align="right">{formatMoney(info.outstanding_usd)}</TableCell>
                      <TableCell align="right">{formatMoney(info.overdue_usd)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </Paper>

            <Paper variant="outlined" sx={{ p: 2.5, borderColor: "#E1E8EC" }}>
              <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1.5 }}>
                <Typography variant="subtitle1" fontWeight={700}>
                  Conciliación de Fondos
                </Typography>
                <Button size="small" onClick={() => navigate("/treasury")}>
                  Ver tesorería
                </Button>
              </Stack>
              {report.funds_reconciliation.funds.length === 0 ? (
                <Typography variant="body2" color="text.secondary">
                  No hay fondos registrados todavía.
                </Typography>
              ) : (
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      <TableCell>Fondo</TableCell>
                      <TableCell align="right">Obligación</TableCell>
                      <TableCell align="right">Efectivo Equiv.</TableCell>
                      <TableCell align="right">Cobertura</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {report.funds_reconciliation.funds.map((f) => (
                      <TableRow key={f.fund_name}>
                        <TableCell>{f.fund_name}</TableCell>
                        <TableCell align="right">{formatMoney(f.accounting_balance_usd)}</TableCell>
                        <TableCell align="right">{formatMoney(f.available_cash_equiv_usd)}</TableCell>
                        <TableCell align="right">{f.coverage_percent}%</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </Paper>
          </Box>
        </>
      )}
    </Stack>
  );
}
