import { useMemo, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { joiResolver } from "@hookform/resolvers/joi";
import {
  Box,
  Button,
  Checkbox,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  IconButton,
  MenuItem,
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
import AddIcon from "@mui/icons-material/Add";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import EditIcon from "@mui/icons-material/Edit";
import { condoApi } from "../api/condoApi";
import { useNotify } from "./NotificationContext";
import {
  recurringTemplateSchema,
  type RecurringTemplateFormValues
} from "../schemas/condoSchemas";
import type {
  FundItem,
  RecurringExpenseTemplateItem,
  TreasuryAccountItem,
  UnitItem
} from "../types/condo";
import { formatMoney } from "../utils/formatters";

interface RecurringTemplatesTabProps {
  templates: RecurringExpenseTemplateItem[];
  units: UnitItem[];
  accounts: TreasuryAccountItem[];
  funds: FundItem[];
  onChanged: () => Promise<void>;
}

const EMPTY_TPL: RecurringTemplateFormValues = {
  template_name: "",
  status: "Activo",
  expense_type: "Común",
  allocation_basis: "Alícuota",
  target_tower: "",
  target_unit: "",
  apply_reserve_fund: true,
  category: "Servicios",
  supplier_name: "",
  description: "",
  original_currency: "USD",
  default_amount: "",
  is_variable_amount: false,
  default_day_of_month: 1,
  fund: "",
  charge_to_fund: false,
  exclude_from_settlement: false,
  default_payment_mode: "Por Pagar",
  default_treasury_account: ""
};

export function RecurringTemplatesTab({
  templates,
  units,
  accounts,
  funds,
  onChanged
}: RecurringTemplatesTabProps) {
  const { notify } = useNotify();
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editing, setEditing] = useState<RecurringExpenseTemplateItem | null>(null);

  const form = useForm<RecurringTemplateFormValues>({
    resolver: joiResolver(recurringTemplateSchema),
    mode: "onTouched",
    defaultValues: EMPTY_TPL
  });

  const activeTowers = useMemo(() => {
    const s = new Set<string>();
    for (const u of units) {
      const t = (u.tower_block || "").trim();
      if (t) s.add(t);
    }
    return Array.from(s).sort();
  }, [units]);

  const activeFunds = useMemo(() => funds.filter((f) => f.status === "Activo"), [funds]);
  const activeAccounts = useMemo(() => accounts.filter((a) => a.status === "Activa"), [accounts]);

  const expenseType = form.watch("expense_type");
  const allocationBasis = form.watch("allocation_basis");
  const chargeToFund = form.watch("charge_to_fund");
  const defaultPaymentMode = form.watch("default_payment_mode");

  const openCreate = () => {
    setEditing(null);
    form.reset(EMPTY_TPL);
    setDialogOpen(true);
  };

  const openEdit = (tpl: RecurringExpenseTemplateItem) => {
    setEditing(tpl);
    form.reset({
      template_name: tpl.template_name,
      status: tpl.status,
      expense_type: tpl.expense_type,
      allocation_basis: tpl.allocation_basis || "Alícuota",
      target_tower: tpl.target_tower || "",
      target_unit: tpl.target_unit || "",
      apply_reserve_fund: Boolean(tpl.apply_reserve_fund),
      category: tpl.category,
      supplier_name: tpl.supplier_name,
      description: tpl.description,
      original_currency: tpl.original_currency,
      default_amount: String(tpl.default_amount),
      is_variable_amount: Boolean(tpl.is_variable_amount),
      default_day_of_month: tpl.default_day_of_month || 1,
      fund: tpl.fund || "",
      charge_to_fund: Boolean(tpl.charge_to_fund),
      exclude_from_settlement: Boolean(tpl.exclude_from_settlement),
      default_payment_mode: tpl.default_payment_mode || "Por Pagar",
      default_treasury_account: tpl.default_treasury_account || ""
    });
    setDialogOpen(true);
  };

  const onSubmit = async (values: RecurringTemplateFormValues) => {
    const payload = {
      template_name: values.template_name.trim(),
      status: values.status,
      expense_type: values.expense_type,
      allocation_basis: values.expense_type === "Exclusivo" ? "Alícuota" : values.allocation_basis,
      target_tower:
        values.expense_type !== "Exclusivo" && values.allocation_basis.startsWith("Por Torre")
          ? values.target_tower
          : "",
      target_unit: values.expense_type === "Exclusivo" ? values.target_unit : "",
      apply_reserve_fund: values.expense_type === "Exclusivo" ? 0 : values.apply_reserve_fund ? 1 : 0,
      category: values.category.trim(),
      supplier_name: values.supplier_name.trim(),
      description: values.description.trim(),
      original_currency: values.original_currency,
      default_amount: Number(values.default_amount),
      is_variable_amount: values.is_variable_amount ? 1 : 0,
      default_day_of_month: Number(values.default_day_of_month || 1),
      charge_to_fund: values.charge_to_fund ? 1 : 0,
      fund: values.charge_to_fund ? values.fund : "",
      exclude_from_settlement: values.charge_to_fund ? (values.exclude_from_settlement ? 1 : 0) : 0,
      default_payment_mode: values.default_payment_mode,
      default_treasury_account:
        values.default_payment_mode === "Pagado" ? values.default_treasury_account : ""
    };

    if (editing) {
      await condoApi.updateRecurringExpenseTemplate({ template_id: editing.name, ...payload });
      notify("Plantilla recurrente actualizada.", "success");
    } else {
      await condoApi.createRecurringExpenseTemplate(payload);
      notify("Plantilla recurrente creada.", "success");
    }
    setDialogOpen(false);
    await onChanged();
  };

  const handleDelete = async (tpl: RecurringExpenseTemplateItem) => {
    const res = await condoApi.deleteRecurringExpenseTemplate(tpl.name);
    notify(
      res.deactivated
        ? `Plantilla "${tpl.template_name}" desactivada (posee gastos históricos vinculados).`
        : `Plantilla "${tpl.template_name}" eliminada.`,
      "info"
    );
    await onChanged();
  };

  return (
    <Box>
      <Stack
        direction="row"
        justifyContent="space-between"
        alignItems="center"
        sx={{ px: 2, py: 1.5, borderBottom: "1px solid #EEF3F6" }}
      >
        <Typography variant="body2" color="text.secondary">
          Define servicios mensuales fijos o variables (vigilancia, ascensor, electricidad, internet) para
          generarlos en 1 clic cada período.
        </Typography>
        <Button size="small" variant="contained" startIcon={<AddIcon />} onClick={openCreate}>
          Nueva Plantilla
        </Button>
      </Stack>

      <TableContainer>
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell>Plantilla</TableCell>
              <TableCell>Proveedor / Categoría</TableCell>
              <TableCell>Prorrateo</TableCell>
              <TableCell align="right">Monto Sugerido</TableCell>
              <TableCell>Día / Pago</TableCell>
              <TableCell>Estado</TableCell>
              <TableCell align="right">Acciones</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {templates.length === 0 ? (
              <TableRow>
                <TableCell colSpan={7}>
                  Sin plantillas recurrentes registradas. Crea la primera con "Nueva Plantilla".
                </TableCell>
              </TableRow>
            ) : (
              templates.map((t) => (
                <TableRow key={t.name} hover>
                  <TableCell>
                    <Typography variant="body2" fontWeight={600}>
                      {t.template_name}
                    </Typography>
                    <Typography variant="caption" color="text.secondary">
                      {t.description}
                    </Typography>
                  </TableCell>
                  <TableCell>
                    {t.supplier_name}
                    <Typography variant="caption" color="text.secondary" display="block">
                      {t.category}
                    </Typography>
                  </TableCell>
                  <TableCell>
                    <Stack direction="row" spacing={0.5} flexWrap="wrap" useFlexGap>
                      <Chip size="small" label={t.expense_type} variant="outlined" />
                      {t.allocation_basis && t.allocation_basis !== "Alícuota" && (
                        <Chip
                          size="small"
                          label={
                            t.target_tower ? `${t.allocation_basis} · ${t.target_tower}` : t.allocation_basis
                          }
                          color="info"
                          variant="outlined"
                        />
                      )}
                      {Boolean(t.charge_to_fund) && (
                        <Chip size="small" label={`Fondo: ${t.fund_name || t.fund}`} color="primary" variant="outlined" />
                      )}
                    </Stack>
                  </TableCell>
                  <TableCell align="right" sx={{ fontWeight: 600 }}>
                    {formatMoney(t.default_amount, t.original_currency)}
                    {Boolean(t.is_variable_amount) && (
                      <Typography variant="caption" color="warning.main" display="block">
                        Variable
                      </Typography>
                    )}
                  </TableCell>
                  <TableCell>
                    Día {t.default_day_of_month} · {t.default_payment_mode}
                  </TableCell>
                  <TableCell>
                    <Chip
                      size="small"
                      label={t.status}
                      color={t.status === "Activo" ? "success" : "default"}
                      variant="outlined"
                    />
                  </TableCell>
                  <TableCell align="right">
                    <Tooltip title="Editar plantilla">
                      <IconButton size="small" onClick={() => openEdit(t)}>
                        <EditIcon fontSize="small" />
                      </IconButton>
                    </Tooltip>
                    <Tooltip title="Eliminar o desactivar">
                      <IconButton size="small" color="error" onClick={() => void handleDelete(t)}>
                        <DeleteOutlineIcon fontSize="small" />
                      </IconButton>
                    </Tooltip>
                  </TableCell>
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </TableContainer>

      <Dialog open={dialogOpen} onClose={() => setDialogOpen(false)} maxWidth="sm" fullWidth>
        <form onSubmit={(e) => void form.handleSubmit(onSubmit)(e)} noValidate>
          <DialogTitle>
            {editing ? `Editar Plantilla — ${editing.template_name}` : "Nueva Plantilla Recurrente"}
          </DialogTitle>
          <DialogContent dividers>
            <Stack spacing={2}>
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="template_name"
                  control={form.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Nombre de la Plantilla"
                      fullWidth
                      required
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="status"
                  control={form.control}
                  render={({ field }) => (
                    <TextField {...field} select label="Estado" sx={{ minWidth: 130 }}>
                      <MenuItem value="Activo">Activo</MenuItem>
                      <MenuItem value="Inactivo">Inactivo</MenuItem>
                    </TextField>
                  )}
                />
              </Stack>

              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="expense_type"
                  control={form.control}
                  render={({ field }) => (
                    <TextField {...field} select label="Tipo de Gasto" fullWidth>
                      <MenuItem value="Común">Común</MenuItem>
                      <MenuItem value="Extraordinario">Extraordinario</MenuItem>
                      <MenuItem value="Exclusivo">Exclusivo</MenuItem>
                    </TextField>
                  )}
                />
                {expenseType !== "Exclusivo" ? (
                  <Controller
                    name="allocation_basis"
                    control={form.control}
                    render={({ field }) => (
                      <TextField {...field} select label="Prorrateo" fullWidth>
                        <MenuItem value="Alícuota">Alícuota</MenuItem>
                        <MenuItem value="Partes Iguales">Partes Iguales</MenuItem>
                        <MenuItem value="Por Torre (Alícuota)">Por Torre (Alícuota)</MenuItem>
                        <MenuItem value="Por Torre (Partes Iguales)">Por Torre (Partes Iguales)</MenuItem>
                      </TextField>
                    )}
                  />
                ) : (
                  <Controller
                    name="target_unit"
                    control={form.control}
                    render={({ field, fieldState }) => (
                      <TextField
                        {...field}
                        select
                        label="Unidad Exclusiva"
                        fullWidth
                        error={Boolean(fieldState.error)}
                        helperText={fieldState.error?.message}
                      >
                        {units.map((u) => (
                          <MenuItem key={u.name} value={u.name}>
                            {u.unit_code}
                          </MenuItem>
                        ))}
                      </TextField>
                    )}
                  />
                )}
              </Stack>

              {expenseType !== "Exclusivo" && allocationBasis.startsWith("Por Torre") && (
                <Controller
                  name="target_tower"
                  control={form.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      select={activeTowers.length > 0}
                      label="Torre Objetivo"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    >
                      {activeTowers.map((t) => (
                        <MenuItem key={t} value={t}>
                          {t}
                        </MenuItem>
                      ))}
                    </TextField>
                  )}
                />
              )}

              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="category"
                  control={form.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Categoría"
                      fullWidth
                      required
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="supplier_name"
                  control={form.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Proveedor"
                      fullWidth
                      required
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Stack>

              <Controller
                name="description"
                control={form.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Descripción"
                    fullWidth
                    required
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />

              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="original_currency"
                  control={form.control}
                  render={({ field }) => (
                    <TextField {...field} select label="Moneda" sx={{ minWidth: 110 }}>
                      <MenuItem value="USD">USD</MenuItem>
                      <MenuItem value="VES">VES</MenuItem>
                    </TextField>
                  )}
                />
                <Controller
                  name="default_amount"
                  control={form.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Monto Referencial"
                      type="number"
                      fullWidth
                      required
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="default_day_of_month"
                  control={form.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Día del Mes (1-28)"
                      type="number"
                      sx={{ minWidth: 140 }}
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Stack>

              <Stack direction="row" spacing={2} flexWrap="wrap">
                <Controller
                  name="is_variable_amount"
                  control={form.control}
                  render={({ field }) => (
                    <FormControlLabel
                      control={
                        <Checkbox
                          size="small"
                          checked={Boolean(field.value)}
                          onChange={(e) => field.onChange(e.target.checked)}
                        />
                      }
                      label="Monto variable (ej. luz/agua)"
                    />
                  )}
                />
                {expenseType !== "Exclusivo" && (
                  <Controller
                    name="apply_reserve_fund"
                    control={form.control}
                    render={({ field }) => (
                      <FormControlLabel
                        control={
                          <Checkbox
                            size="small"
                            checked={Boolean(field.value)}
                            onChange={(e) => field.onChange(e.target.checked)}
                          />
                        }
                        label="Aplica Fondo de Reserva"
                      />
                    )}
                  />
                )}
              </Stack>

              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="default_payment_mode"
                  control={form.control}
                  render={({ field }) => (
                    <TextField {...field} select label="Condición de Pago Sugerida" fullWidth>
                      <MenuItem value="Por Pagar">Por Pagar</MenuItem>
                      <MenuItem value="Pagado">Pagado al contado</MenuItem>
                    </TextField>
                  )}
                />
                {defaultPaymentMode === "Pagado" && (
                  <Controller
                    name="default_treasury_account"
                    control={form.control}
                    render={({ field, fieldState }) => (
                      <TextField
                        {...field}
                        select
                        label="Cuenta de Tesorería"
                        fullWidth
                        error={Boolean(fieldState.error)}
                        helperText={fieldState.error?.message}
                      >
                        {activeAccounts.map((acc) => (
                          <MenuItem key={acc.name} value={acc.name}>
                            {acc.account_name} ({acc.currency})
                          </MenuItem>
                        ))}
                      </TextField>
                    )}
                  />
                )}
              </Stack>

              <Controller
                name="charge_to_fund"
                control={form.control}
                render={({ field }) => (
                  <FormControlLabel
                    control={
                      <Checkbox
                        size="small"
                        checked={Boolean(field.value)}
                        onChange={(e) => {
                          field.onChange(e.target.checked);
                          if (e.target.checked) form.setValue("exclude_from_settlement", true);
                        }}
                      />
                    }
                    label="Ejecutar con cargo a Fondo del Condominio"
                  />
                )}
              />
              {chargeToFund && (
                <Stack spacing={1}>
                  <Controller
                    name="fund"
                    control={form.control}
                    render={({ field, fieldState }) => (
                      <TextField
                        {...field}
                        select
                        size="small"
                        label="Fondo"
                        fullWidth
                        error={Boolean(fieldState.error)}
                        helperText={fieldState.error?.message}
                      >
                        {activeFunds.map((f) => (
                          <MenuItem key={f.name} value={f.name}>
                            {f.fund_name} ({f.fund_type})
                          </MenuItem>
                        ))}
                      </TextField>
                    )}
                  />
                  <Controller
                    name="exclude_from_settlement"
                    control={form.control}
                    render={({ field }) => (
                      <FormControlLabel
                        control={
                          <Checkbox
                            size="small"
                            checked={Boolean(field.value)}
                            onChange={(e) => field.onChange(e.target.checked)}
                          />
                        }
                        label="Excluir del recibo mensual"
                      />
                    )}
                  />
                </Stack>
              )}
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setDialogOpen(false)}>Cancelar</Button>
            <Button type="submit" variant="contained" disabled={form.formState.isSubmitting}>
              Guardar Plantilla
            </Button>
          </DialogActions>
        </form>
      </Dialog>
    </Box>
  );
}
