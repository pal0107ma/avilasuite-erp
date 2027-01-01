import { useCallback, useEffect, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { joiResolver } from "@hookform/resolvers/joi";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Checkbox,
  Chip,
  CircularProgress,
  Collapse,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Grid,
  IconButton,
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
  Tooltip,
  Typography
} from "@mui/material";
import AccountBalanceIcon from "@mui/icons-material/AccountBalance";
import CheckCircleOutlineIcon from "@mui/icons-material/CheckCircleOutline";
import UndoIcon from "@mui/icons-material/Undo";
import VisibilityIcon from "@mui/icons-material/Visibility";
import { condoApi } from "../api/condoApi";
import { useCondo } from "../context/CondoContext";
import { useNotify } from "./NotificationContext";
import type { ReceiptViewerTarget } from "./ReceiptViewerDialog";
import {
  reconcileAccountSchema,
  type ReconcileAccountFormValues
} from "../schemas/condoSchemas";
import type {
  TreasuryAccountItem,
  TreasuryAccountStatementEntry,
  TreasuryAccountStatementResponse,
  TreasuryReconcileBalanceResponse
} from "../types/condo";
import { formatMoney, todayIso } from "../utils/formatters";

interface AccountStatementDialogProps {
  account: TreasuryAccountItem | null;
  onClose: () => void;
  onChanged: () => Promise<void>;
  onViewReceipt: (target: ReceiptViewerTarget) => void;
}

export function AccountStatementDialog({
  account,
  onClose,
  onChanged,
  onViewReceipt
}: AccountStatementDialogProps) {
  const { notify } = useNotify();
  const { context } = useCondo();
  const [statement, setStatement] = useState<TreasuryAccountStatementResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [filterType, setFilterType] = useState("");
  const [filterReconciled, setFilterReconciled] = useState("");
  const [filterFrom, setFilterFrom] = useState("");
  const [filterTo, setFilterTo] = useState("");
  const [reconcileOpen, setReconcileOpen] = useState(false);
  const [reconcilePreview, setReconcilePreview] =
    useState<TreasuryReconcileBalanceResponse | null>(null);
  const [busyMovement, setBusyMovement] = useState<string | null>(null);

  const latestBcvRate = context?.latest_exchange_rate?.rate ?? 0;

  const recForm = useForm<ReconcileAccountFormValues>({
    resolver: joiResolver(reconcileAccountSchema),
    mode: "onTouched",
    defaultValues: {
      statement_date: todayIso(),
      actual_balance: "",
      adjustment_category: "",
      exchange_rate: "",
      reference_number: "",
      notes: ""
    }
  });

  const loadStatement = useCallback(async () => {
    if (!account) return;
    setLoading(true);
    try {
      const res = await condoApi.getTreasuryAccountStatement({
        account_id: account.name,
        ...(filterType ? { movement_type: filterType } : {}),
        ...(filterFrom ? { from_date: filterFrom } : {}),
        ...(filterTo ? { to_date: filterTo } : {}),
        ...(filterReconciled !== "" ? { reconciled: filterReconciled } : {}),
        limit: 250
      });
      setStatement(res);
    } finally {
      setLoading(false);
    }
  }, [account, filterType, filterFrom, filterTo, filterReconciled]);

  useEffect(() => {
    if (account) {
      setReconcileOpen(false);
      setReconcilePreview(null);
      recForm.reset({
        statement_date: todayIso(),
        actual_balance: String(account.current_balance ?? 0),
        adjustment_category: "",
        exchange_rate: latestBcvRate > 0 ? String(latestBcvRate) : "",
        reference_number: "",
        notes: ""
      });
      void loadStatement();
    }
  }, [account, loadStatement, recForm, latestBcvRate]);

  const handleToggleReconciled = async (entry: TreasuryAccountStatementEntry) => {
    setBusyMovement(entry.name);
    try {
      await condoApi.toggleTreasuryMovementReconciled(entry.name, !entry.is_reconciled);
      await loadStatement();
      await onChanged();
    } finally {
      setBusyMovement(null);
    }
  };

  const handleRevertMovement = async (entry: TreasuryAccountStatementEntry) => {
    if (!window.confirm(`¿Revertir el movimiento ${entry.name} (${entry.movement_type})?`)) return;
    setBusyMovement(entry.name);
    try {
      await condoApi.cancelTreasuryMovement(entry.name);
      notify(`Movimiento ${entry.name} revertido y asiento cancelado.`, "success");
      await loadStatement();
      await onChanged();
    } finally {
      setBusyMovement(null);
    }
  };

  const handleCompareBalance = async (values: ReconcileAccountFormValues) => {
    if (!account) return;
    const res = await condoApi.reconcileTreasuryAccountBalance({
      account_id: account.name,
      statement_date: values.statement_date,
      actual_balance: Number(values.actual_balance),
      create_adjustment: 0
    });
    setReconcilePreview(res);
    if (res.balanced) {
      notify("¡Excelente! El saldo real coincide exactamente con los libros a esa fecha.", "success");
    } else {
      recForm.setValue(
        "adjustment_category",
        res.difference > 0 ? "Ajuste / Sobrante de Arqueo" : "Comisión Bancaria / IGTF"
      );
    }
  };

  const handleCreateAdjustment = async () => {
    if (!account || !reconcilePreview || reconcilePreview.balanced) return;
    const values = recForm.getValues();
    const res = await condoApi.reconcileTreasuryAccountBalance({
      account_id: account.name,
      statement_date: values.statement_date,
      actual_balance: Number(values.actual_balance),
      create_adjustment: 1,
      adjustment_category: values.adjustment_category || undefined,
      exchange_rate:
        account.currency === "VES" && values.exchange_rate ? Number(values.exchange_rate) : undefined,
      reference_number: values.reference_number.trim() || undefined,
      notes: values.notes.trim() || undefined
    });
    setReconcilePreview(res);
    notify("Ajuste de arqueo/conciliación contabilizado y conciliado.", "success");
    await loadStatement();
    await onChanged();
  };

  const currency = statement?.account.currency || account?.currency || "USD";

  return (
    <Dialog open={Boolean(account)} onClose={onClose} maxWidth="lg" fullWidth>
      <DialogTitle>
        <Stack direction="row" justifyContent="space-between" alignItems="center" flexWrap="wrap" gap={1}>
          <Box>
            <Typography variant="h6" fontWeight={700}>
              Extracto y Conciliación — {account?.account_name}
            </Typography>
            <Typography variant="caption" color="text.secondary">
              {account?.account_type} · {currency}
              {account?.custodian_owner_name ? ` · Custodio: ${account.custodian_owner_name}` : ""}
              {account?.status === "Inactiva" ? " · Cuenta Cerrada / Inactiva" : ""}
            </Typography>
          </Box>
          {account?.status === "Activa" && (
            <Button
              size="small"
              variant={reconcileOpen ? "contained" : "outlined"}
              color="primary"
              startIcon={<AccountBalanceIcon />}
              onClick={() => setReconcileOpen((prev) => !prev)}
            >
              {reconcileOpen ? "Ocultar Arqueo" : "Arqueo / Conciliar Saldo"}
            </Button>
          )}
        </Stack>
      </DialogTitle>

      <DialogContent dividers>
        <Stack spacing={2.5}>
          {/* KPIs de la cuenta */}
          <Grid container spacing={2}>
            <Grid size={{ xs: 12, sm: 4 }}>
              <Card variant="outlined">
                <CardContent sx={{ py: 1.5, "&:last-child": { pb: 1.5 } }}>
                  <Typography variant="caption" color="text.secondary">
                    Saldo en Libros ({currency})
                  </Typography>
                  <Typography variant="h5" fontWeight={700} color="primary.main">
                    {formatMoney(statement?.book_balance ?? account?.current_balance ?? 0, currency)}
                  </Typography>
                  <Typography variant="caption" color="text.secondary">
                    {statement?.movement_count ?? 0} movimiento(s) totales
                  </Typography>
                </CardContent>
              </Card>
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <Card variant="outlined">
                <CardContent sx={{ py: 1.5, "&:last-child": { pb: 1.5 } }}>
                  <Typography variant="caption" color="text.secondary">
                    Saldo Conciliado ({currency})
                  </Typography>
                  <Typography variant="h5" fontWeight={700} color="success.main">
                    {formatMoney(statement?.reconciled_balance ?? 0, currency)}
                  </Typography>
                  <Typography variant="caption" color="text.secondary">
                    Movimientos marcados como verificados
                  </Typography>
                </CardContent>
              </Card>
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <Card variant="outlined">
                <CardContent sx={{ py: 1.5, "&:last-child": { pb: 1.5 } }}>
                  <Typography variant="caption" color="text.secondary">
                    Pendientes por Conciliar
                  </Typography>
                  <Typography
                    variant="h5"
                    fontWeight={700}
                    color={(statement?.unreconciled_count ?? 0) > 0 ? "warning.main" : "success.main"}
                  >
                    {statement?.unreconciled_count ?? 0}
                  </Typography>
                  <Typography variant="caption" color="text.secondary">
                    Entradas: +{formatMoney(statement?.total_inflows ?? 0, currency)} · Salidas: -
                    {formatMoney(statement?.total_outflows ?? 0, currency)}
                  </Typography>
                </CardContent>
              </Card>
            </Grid>
          </Grid>

          {/* Panel colapsable de Arqueo / Conciliación */}
          <Collapse in={reconcileOpen}>
            <Paper variant="outlined" sx={{ p: 2, bgcolor: "#F8FAFB", borderColor: "#CBDDE3" }}>
              <form onSubmit={(e) => void recForm.handleSubmit(handleCompareBalance)(e)} noValidate>
                <Stack spacing={1.75}>
                  <Typography variant="subtitle2" fontWeight={700}>
                    Arqueo de Caja / Comparación contra Estado de Cuenta Bancario
                  </Typography>
                  <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} alignItems="flex-start">
                    <Controller
                      name="statement_date"
                      control={recForm.control}
                      render={({ field, fieldState }) => (
                        <TextField
                          {...field}
                          size="small"
                          label="Fecha de Corte"
                          type="date"
                          InputLabelProps={{ shrink: true }}
                          error={Boolean(fieldState.error)}
                          helperText={fieldState.error?.message}
                        />
                      )}
                    />
                    <Controller
                      name="actual_balance"
                      control={recForm.control}
                      render={({ field, fieldState }) => (
                        <TextField
                          {...field}
                          size="small"
                          label={`Saldo Real (Banco o Conteo ${currency})`}
                          type="number"
                          sx={{ minWidth: 230 }}
                          error={Boolean(fieldState.error)}
                          helperText={fieldState.error?.message}
                        />
                      )}
                    />
                    <Button type="submit" variant="outlined" size="medium">
                      Comparar Saldo
                    </Button>
                  </Stack>

                  {reconcilePreview && (
                    <Alert
                      severity={reconcilePreview.balanced ? "success" : "warning"}
                      variant="outlined"
                      icon={reconcilePreview.balanced ? <CheckCircleOutlineIcon /> : undefined}
                    >
                      Saldo en libros al {reconcilePreview.statement_date}:{" "}
                      <strong>{formatMoney(reconcilePreview.book_balance_at_date, currency)}</strong> ·
                      Saldo real: <strong>{formatMoney(reconcilePreview.actual_balance, currency)}</strong> ·
                      Diferencia:{" "}
                      <strong>
                        {reconcilePreview.difference >= 0 ? "+" : ""}
                        {formatMoney(reconcilePreview.difference, currency)}
                      </strong>
                    </Alert>
                  )}

                  {reconcilePreview && !reconcilePreview.balanced && (
                    <Stack spacing={1.5}>
                      <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                        <Controller
                          name="adjustment_category"
                          control={recForm.control}
                          render={({ field }) => (
                            <TextField
                              {...field}
                              select
                              size="small"
                              label="Categoría del Ajuste"
                              fullWidth
                            >
                              {reconcilePreview.difference > 0 ? (
                                [
                                  <MenuItem key="sob" value="Ajuste / Sobrante de Arqueo">
                                    Ajuste / Sobrante de Arqueo
                                  </MenuItem>,
                                  <MenuItem key="int" value="Intereses Bancarios">
                                    Intereses Bancarios
                                  </MenuItem>,
                                  <MenuItem key="otr" value="Otros Ingresos">
                                    Otros Ingresos
                                  </MenuItem>
                                ]
                              ) : (
                                [
                                  <MenuItem key="com" value="Comisión Bancaria / IGTF">
                                    Comisión Bancaria / IGTF (5.1.07)
                                  </MenuItem>,
                                  <MenuItem key="fal" value="Ajuste / Faltante de Arqueo">
                                    Ajuste / Faltante de Arqueo
                                  </MenuItem>,
                                  <MenuItem key="og" value="Otros Gastos Operativos">
                                    Otros Gastos Operativos
                                  </MenuItem>
                                ]
                              )}
                            </TextField>
                          )}
                        />
                        {currency === "VES" && (
                          <Controller
                            name="exchange_rate"
                            control={recForm.control}
                            render={({ field }) => (
                              <TextField
                                {...field}
                                size="small"
                                label="Tasa USD/VES"
                                type="number"
                                sx={{ minWidth: 150 }}
                              />
                            )}
                          />
                        )}
                        <Controller
                          name="reference_number"
                          control={recForm.control}
                          render={({ field }) => (
                            <TextField
                              {...field}
                              size="small"
                              label="Referencia"
                              placeholder="ARQUEO"
                              sx={{ minWidth: 150 }}
                            />
                          )}
                        />
                      </Stack>
                      <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} alignItems="center">
                        <Controller
                          name="notes"
                          control={recForm.control}
                          render={({ field }) => (
                            <TextField
                              {...field}
                              size="small"
                              label="Motivo del Ajuste"
                              placeholder="Ej. Comisión de mantenimiento mensual del banco"
                              fullWidth
                            />
                          )}
                        />
                        <Button
                          variant="contained"
                          color="warning"
                          sx={{ whiteSpace: "nowrap" }}
                          onClick={() => void handleCreateAdjustment()}
                        >
                          Registrar Ajuste ({formatMoney(Math.abs(reconcilePreview.difference), currency)})
                        </Button>
                      </Stack>
                    </Stack>
                  )}
                </Stack>
              </form>
            </Paper>
          </Collapse>

          {/* Filtros del extracto */}
          <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} flexWrap="wrap" useFlexGap>
            <TextField
              select
              size="small"
              label="Tipo"
              value={filterType}
              onChange={(e) => setFilterType(e.target.value)}
              sx={{ minWidth: 150 }}
            >
              <MenuItem value="">Todos los tipos</MenuItem>
              <MenuItem value="Ingreso">Ingreso</MenuItem>
              <MenuItem value="Egreso">Egreso</MenuItem>
              <MenuItem value="Transferencia">Transferencia</MenuItem>
              <MenuItem value="Conversión">Conversión</MenuItem>
              <MenuItem value="Saldo Inicial">Saldo Inicial</MenuItem>
            </TextField>
            <TextField
              select
              size="small"
              label="Conciliación"
              value={filterReconciled}
              onChange={(e) => setFilterReconciled(e.target.value)}
              sx={{ minWidth: 160 }}
            >
              <MenuItem value="">Todos</MenuItem>
              <MenuItem value="1">Solo conciliados</MenuItem>
              <MenuItem value="0">Solo pendientes</MenuItem>
            </TextField>
            <TextField
              size="small"
              label="Desde"
              type="date"
              InputLabelProps={{ shrink: true }}
              value={filterFrom}
              onChange={(e) => setFilterFrom(e.target.value)}
            />
            <TextField
              size="small"
              label="Hasta"
              type="date"
              InputLabelProps={{ shrink: true }}
              value={filterTo}
              onChange={(e) => setFilterTo(e.target.value)}
            />
          </Stack>

          {/* Tabla de movimientos con saldo corrido */}
          {loading ? (
            <Stack alignItems="center" py={4}>
              <CircularProgress size={26} />
            </Stack>
          ) : (
            <TableContainer sx={{ maxHeight: 420 }}>
              <Table size="small" stickyHeader>
                <TableHead>
                  <TableRow>
                    <TableCell padding="checkbox">Conc.</TableCell>
                    <TableCell>Fecha</TableCell>
                    <TableCell>Tipo / Categoría</TableCell>
                    <TableCell>Concepto / Contraparte</TableCell>
                    <TableCell align="right">Movimiento</TableCell>
                    <TableCell align="right">Saldo Corrido</TableCell>
                    <TableCell align="right">Acciones</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {!statement || statement.entries.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={7} align="center" sx={{ py: 3 }}>
                        Sin movimientos para los filtros seleccionados.
                      </TableCell>
                    </TableRow>
                  ) : (
                    statement.entries.map((entry) => {
                      const isIn = entry.direction === "in";
                      const isBusy = busyMovement === entry.name;
                      return (
                        <TableRow key={entry.name} hover>
                          <TableCell padding="checkbox">
                            <Tooltip
                              title={
                                entry.is_reconciled
                                  ? `Conciliado por ${entry.reconciled_by || "admin"}`
                                  : "Marcar como conciliado"
                              }
                            >
                              <Checkbox
                                size="small"
                                checked={Boolean(entry.is_reconciled)}
                                disabled={isBusy}
                                onChange={() => void handleToggleReconciled(entry)}
                              />
                            </Tooltip>
                          </TableCell>
                          <TableCell sx={{ whiteSpace: "nowrap" }}>{entry.movement_date}</TableCell>
                          <TableCell>
                            <Stack spacing={0.25} alignItems="flex-start">
                              <Chip size="small" label={entry.movement_type} variant="outlined" />
                              {entry.movement_category && (
                                <Typography variant="caption" color="text.secondary">
                                  {entry.movement_category}
                                </Typography>
                              )}
                            </Stack>
                          </TableCell>
                          <TableCell>
                            <Typography variant="body2">
                              {entry.notes ||
                                (entry.counterparty_account_name
                                  ? `${isIn ? "Desde" : "Hacia"} ${entry.counterparty_account_name}`
                                  : entry.name)}
                            </Typography>
                            <Typography variant="caption" color="text.secondary">
                              {[
                                entry.reference_number ? `Ref. ${entry.reference_number}` : "",
                                entry.bank_fee_amount > 0
                                  ? `Comisión/IGTF: ${formatMoney(entry.bank_fee_amount, currency)}`
                                  : ""
                              ]
                                .filter(Boolean)
                                .join(" · ")}
                            </Typography>
                          </TableCell>
                          <TableCell
                            align="right"
                            sx={{
                              fontWeight: 700,
                              whiteSpace: "nowrap",
                              color: isIn ? "success.main" : "error.main"
                            }}
                          >
                            {isIn ? "+" : "-"}
                            {formatMoney(entry.amount, currency)}
                          </TableCell>
                          <TableCell align="right" sx={{ fontWeight: 600, whiteSpace: "nowrap" }}>
                            {formatMoney(entry.running_balance, currency)}
                          </TableCell>
                          <TableCell align="right" sx={{ whiteSpace: "nowrap" }}>
                            <Stack direction="row" spacing={0.25} justifyContent="flex-end">
                              {entry.receipt_s3_key && (
                                <Tooltip title="Ver comprobante">
                                  <IconButton
                                    size="small"
                                    onClick={() =>
                                      onViewReceipt({
                                        doctype: "Treasury Movement",
                                        docname: entry.name,
                                        category: "treasury",
                                        title: `Comprobante — ${entry.name}`,
                                        subtitle: `${entry.movement_type} · ${entry.movement_date}`,
                                        s3Key: entry.receipt_s3_key
                                      })
                                    }
                                  >
                                    <VisibilityIcon fontSize="small" />
                                  </IconButton>
                                </Tooltip>
                              )}
                              <Tooltip
                                title={
                                  entry.can_cancel
                                    ? "Revertir movimiento"
                                    : entry.is_reconciled
                                      ? "Desmarca conciliación antes de revertir"
                                      : `Revertir desde ${entry.reference_doctype || "módulo origen"}`
                                }
                              >
                                <span>
                                  <IconButton
                                    size="small"
                                    color="error"
                                    disabled={!entry.can_cancel || isBusy}
                                    onClick={() => void handleRevertMovement(entry)}
                                  >
                                    <UndoIcon fontSize="small" />
                                  </IconButton>
                                </span>
                              </Tooltip>
                            </Stack>
                          </TableCell>
                        </TableRow>
                      );
                    })
                  )}
                </TableBody>
              </Table>
            </TableContainer>
          )}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cerrar</Button>
      </DialogActions>
    </Dialog>
  );
}
