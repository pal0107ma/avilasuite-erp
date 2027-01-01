import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Checkbox,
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
import AutoModeIcon from "@mui/icons-material/AutoMode";
import { condoApi } from "../api/condoApi";
import { useNotify } from "./NotificationContext";
import type { RecurringExpensePreviewItem, TreasuryAccountItem } from "../types/condo";

interface EditableRow {
  template_id: string;
  selected: boolean;
  already_generated: boolean;
  existing_expense: string | null;
  template_name: string;
  supplier_name: string;
  category: string;
  description: string;
  is_variable_amount: boolean;
  expense_date: string;
  original_currency: "USD" | "VES";
  original_amount: string;
  invoice_number: string;
  initial_payment_mode: "Por Pagar" | "Pagado";
  initial_payment_account: string;
}

interface GenerateRecurringExpensesDialogProps {
  open: boolean;
  periodKey: string;
  accounts: TreasuryAccountItem[];
  onClose: () => void;
  onGenerated: () => Promise<void>;
}

export function GenerateRecurringExpensesDialog({
  open,
  periodKey,
  accounts,
  onClose,
  onGenerated
}: GenerateRecurringExpensesDialogProps) {
  const { notify } = useNotify();
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [rows, setRows] = useState<EditableRow[]>([]);

  const activeAccounts = accounts.filter((a) => a.status === "Activa");

  useEffect(() => {
    if (!open) return;
    let active = true;
    setLoading(true);
    void condoApi
      .previewRecurringExpensesForPeriod(periodKey.trim())
      .then((res) => {
        if (!active) return;
        setRows(
          res.items.map((item: RecurringExpensePreviewItem) => ({
            template_id: item.name,
            selected: !item.already_generated,
            already_generated: item.already_generated,
            existing_expense: item.existing_expense ?? null,
            template_name: item.template_name,
            supplier_name: item.supplier_name,
            category: item.category,
            description: item.description,
            is_variable_amount: Boolean(item.is_variable_amount),
            expense_date: item.suggested_expense_date,
            original_currency: item.original_currency,
            original_amount: String(item.default_amount),
            invoice_number: "",
            initial_payment_mode: item.default_payment_mode,
            initial_payment_account: item.default_treasury_account || ""
          }))
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [open, periodKey]);

  const updateRow = (idx: number, patch: Partial<EditableRow>) => {
    setRows((prev) => prev.map((r, i) => (i === idx ? { ...r, ...patch } : r)));
  };

  const selectedRows = rows.filter((r) => r.selected && !r.already_generated);

  const handleGenerate = async () => {
    if (selectedRows.length === 0) {
      notify("Selecciona al menos una plantilla pendiente para generar.", "warning");
      return;
    }
    for (const r of selectedRows) {
      const amt = Number(r.original_amount);
      if (!Number.isFinite(amt) || amt <= 0) {
        notify(`El monto de "${r.template_name}" debe ser mayor a cero.`, "warning");
        return;
      }
      if (r.initial_payment_mode === "Pagado" && !r.initial_payment_account) {
        notify(`Selecciona cuenta de tesorería para "${r.template_name}" o cámbialo a Por Pagar.`, "warning");
        return;
      }
    }

    setSubmitting(true);
    try {
      const res = await condoApi.generateRecurringExpenses(
        periodKey.trim(),
        selectedRows.map((r) => ({
          template_id: r.template_id,
          expense_date: r.expense_date,
          original_currency: r.original_currency,
          original_amount: Number(r.original_amount),
          invoice_number: r.invoice_number.trim(),
          initial_payment_mode: r.initial_payment_mode,
          initial_payment_account: r.initial_payment_mode === "Pagado" ? r.initial_payment_account : undefined
        }))
      );
      notify(
        `Se generaron ${res.created_count} gasto(s) recurrentes para ${res.period_key}${
          res.skipped_count ? ` (${res.skipped_count} omitidos por duplicado)` : ""
        }.`,
        "success"
      );
      onClose();
      await onGenerated();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="lg" fullWidth>
      <DialogTitle>Generar Gastos Recurrentes — Período {periodKey}</DialogTitle>
      <DialogContent dividers>
        {loading ? (
          <Stack alignItems="center" py={4}>
            <CircularProgress size={28} />
          </Stack>
        ) : rows.length === 0 ? (
          <Alert severity="info" variant="outlined">
            No tienes plantillas recurrentes activas. Crea plantillas de servicios fijos (vigilancia,
            ascensor, limpieza, electricidad) en la pestaña <strong>Plantillas Recurrentes</strong>.
          </Alert>
        ) : (
          <Stack spacing={2}>
            <Typography variant="body2" color="text.secondary">
              Revisa y ajusta los montos variables (como electricidad o agua) y confirma los gastos a
              crear para <strong>{periodKey}</strong>. Las plantillas ya generadas en este período se omiten
              automáticamente.
            </Typography>
            <TableContainer>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell padding="checkbox" />
                    <TableCell>Plantilla / Proveedor</TableCell>
                    <TableCell>Fecha</TableCell>
                    <TableCell>Monto</TableCell>
                    <TableCell>N° Factura</TableCell>
                    <TableCell>Condición de Pago</TableCell>
                    <TableCell>Cuenta (si Pagado)</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {rows.map((r, idx) => (
                    <TableRow
                      key={r.template_id}
                      sx={r.already_generated ? { opacity: 0.55, bgcolor: "#F5F7F8" } : undefined}
                    >
                      <TableCell padding="checkbox">
                        <Checkbox
                          size="small"
                          disabled={r.already_generated}
                          checked={r.selected}
                          onChange={(e) => updateRow(idx, { selected: e.target.checked })}
                        />
                      </TableCell>
                      <TableCell>
                        <Stack spacing={0.25}>
                          <Typography variant="body2" fontWeight={600}>
                            {r.template_name}
                          </Typography>
                          <Typography variant="caption" color="text.secondary">
                            {r.supplier_name} · {r.category}
                          </Typography>
                          <Stack direction="row" spacing={0.5}>
                            {r.is_variable_amount && (
                              <Chip size="small" label="Monto variable" color="warning" variant="outlined" />
                            )}
                            {r.already_generated && (
                              <Chip
                                size="small"
                                label={`Ya generado (${r.existing_expense})`}
                                color="success"
                                variant="outlined"
                              />
                            )}
                          </Stack>
                        </Stack>
                      </TableCell>
                      <TableCell>
                        <TextField
                          size="small"
                          type="date"
                          disabled={r.already_generated || !r.selected}
                          value={r.expense_date}
                          onChange={(e) => updateRow(idx, { expense_date: e.target.value })}
                          sx={{ width: 145 }}
                        />
                      </TableCell>
                      <TableCell>
                        <Stack direction="row" spacing={0.75} alignItems="center">
                          <TextField
                            size="small"
                            type="number"
                            disabled={r.already_generated || !r.selected}
                            value={r.original_amount}
                            onChange={(e) => updateRow(idx, { original_amount: e.target.value })}
                            sx={{ width: 110 }}
                          />
                          <Typography variant="caption" fontWeight={600}>
                            {r.original_currency}
                          </Typography>
                        </Stack>
                      </TableCell>
                      <TableCell>
                        <TextField
                          size="small"
                          placeholder="Opcional"
                          disabled={r.already_generated || !r.selected}
                          value={r.invoice_number}
                          onChange={(e) => updateRow(idx, { invoice_number: e.target.value })}
                          sx={{ width: 120 }}
                        />
                      </TableCell>
                      <TableCell>
                        <TextField
                          select
                          size="small"
                          disabled={r.already_generated || !r.selected}
                          value={r.initial_payment_mode}
                          onChange={(e) =>
                            updateRow(idx, {
                              initial_payment_mode: e.target.value as "Por Pagar" | "Pagado"
                            })
                          }
                          sx={{ width: 125 }}
                        >
                          <MenuItem value="Por Pagar">Por Pagar</MenuItem>
                          <MenuItem value="Pagado">Pagado</MenuItem>
                        </TextField>
                      </TableCell>
                      <TableCell>
                        <TextField
                          select
                          size="small"
                          disabled={
                            r.already_generated || !r.selected || r.initial_payment_mode !== "Pagado"
                          }
                          value={r.initial_payment_account}
                          onChange={(e) => updateRow(idx, { initial_payment_account: e.target.value })}
                          sx={{ width: 175 }}
                        >
                          <MenuItem value="">— Seleccionar —</MenuItem>
                          {activeAccounts.map((acc) => (
                            <MenuItem key={acc.name} value={acc.name}>
                              {acc.account_name} ({acc.currency})
                            </MenuItem>
                          ))}
                        </TextField>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          </Stack>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cerrar</Button>
        <Button
          variant="contained"
          startIcon={submitting ? <CircularProgress size={16} color="inherit" /> : <AutoModeIcon />}
          disabled={submitting || loading || selectedRows.length === 0}
          onClick={() => void handleGenerate()}
        >
          {submitting
            ? "Generando..."
            : `Generar ${selectedRows.length} Gasto(s)`}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
