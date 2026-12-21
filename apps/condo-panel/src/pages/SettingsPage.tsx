import { useCallback, useEffect, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { joiResolver } from "@hookform/resolvers/joi";
import {
  Box,
  Button,
  Chip,
  CircularProgress,
  Divider,
  FormControlLabel,
  MenuItem,
  Paper,
  Stack,
  Switch,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Typography
} from "@mui/material";
import AddIcon from "@mui/icons-material/Add";
import SaveIcon from "@mui/icons-material/Save";
import SyncIcon from "@mui/icons-material/Sync";
import { condoApi } from "../api/condoApi";
import { useNotify } from "../components/NotificationContext";
import { useCondo } from "../context/CondoContext";
import {
  createExchangeRateSchema,
  updateSettingsSchema,
  type CreateExchangeRateFormValues,
  type UpdateSettingsFormValues
} from "../schemas/condoSchemas";
import type { ExchangeRateItem } from "../types/condo";
import { todayIso } from "../utils/formatters";

export function SettingsPage() {
  const { notify } = useNotify();
  const { refresh: refreshCondo } = useCondo();
  const [settingsLoaded, setSettingsLoaded] = useState(false);
  const [rates, setRates] = useState<ExchangeRateItem[]>([]);
  const [syncingBcv, setSyncingBcv] = useState(false);
  const [effectiveBcvUrl, setEffectiveBcvUrl] = useState(
    "https://ve.dolarapi.com/v1/dolares/oficial"
  );
  const [lastSyncAt, setLastSyncAt] = useState<string>("");
  const [lastSyncStatus, setLastSyncStatus] = useState<string>("");

  const settingsForm = useForm<UpdateSettingsFormValues>({
    resolver: joiResolver(updateSettingsSchema),
    mode: "onTouched",
    defaultValues: {
      condominium_name: "",
      rif: "",
      email_sender: "",
      reserve_fund_percent: 10,
      cutoff_day: 25,
      due_days: 10,
      lottt_profit_sharing_days: 30,
      lottt_annual_interest_rate: 0,
      auto_sync_bcv_rate: true,
      bcv_rate_api_url: ""
    }
  });

  const rateForm = useForm<CreateExchangeRateFormValues>({
    resolver: joiResolver(createExchangeRateSchema),
    mode: "onTouched",
    defaultValues: {
      rate_date: todayIso(),
      rate: "",
      source: "BCV",
      notes: ""
    }
  });

  const loadData = useCallback(async () => {
    const [s, r] = await Promise.all([condoApi.getSettings(), condoApi.listExchangeRates()]);
    settingsForm.reset({
      condominium_name: s.condominium_name || "",
      rif: s.rif || "",
      email_sender: s.email_sender || "",
      reserve_fund_percent: s.reserve_fund_percent ?? 10,
      cutoff_day: s.cutoff_day ?? 25,
      due_days: s.due_days ?? 10,
      lottt_profit_sharing_days: s.lottt_profit_sharing_days ?? 30,
      lottt_annual_interest_rate: s.lottt_annual_interest_rate ?? 0,
      auto_sync_bcv_rate:
        s.auto_sync_bcv_rate === undefined ? true : Boolean(Number(s.auto_sync_bcv_rate)),
      bcv_rate_api_url: s.bcv_rate_api_url || ""
    });
    setEffectiveBcvUrl(
      s.effective_bcv_rate_api_url || "https://ve.dolarapi.com/v1/dolares/oficial"
    );
    setLastSyncAt(s.bcv_last_sync_at || "");
    setLastSyncStatus(s.bcv_last_sync_status || "");
    setSettingsLoaded(true);
    setRates(r.items);
  }, [settingsForm]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const onSaveSettings = async (values: UpdateSettingsFormValues) => {
    await condoApi.updateSettings({
      condominium_name: values.condominium_name.trim(),
      rif: values.rif.trim().toUpperCase(),
      email_sender: values.email_sender.trim().toLowerCase(),
      reserve_fund_percent: Number(values.reserve_fund_percent),
      cutoff_day: Number(values.cutoff_day),
      due_days: Number(values.due_days),
      lottt_profit_sharing_days: Number(values.lottt_profit_sharing_days),
      lottt_annual_interest_rate: Number(values.lottt_annual_interest_rate),
      auto_sync_bcv_rate: values.auto_sync_bcv_rate ? 1 : 0,
      bcv_rate_api_url: values.bcv_rate_api_url.trim()
    });
    notify("Parámetros del condominio actualizados.", "success");
    await Promise.all([loadData(), refreshCondo()]);
  };

  const onSyncBcvNow = async () => {
    setSyncingBcv(true);
    try {
      const res = await condoApi.syncBcvExchangeRate(true);
      notify(
        res.message,
        res.status === "created" ? "success" : "info"
      );
      await Promise.all([loadData(), refreshCondo()]);
    } finally {
      setSyncingBcv(false);
    }
  };

  const onAddRate = async (values: CreateExchangeRateFormValues) => {
    await condoApi.createExchangeRate({
      rate_date: values.rate_date,
      rate: Number(values.rate),
      source: values.source,
      notes: values.notes.trim()
    });
    notify("Tasa USD/VES registrada.", "success");
    rateForm.reset({ rate_date: todayIso(), rate: "", source: "BCV", notes: "" });
    await Promise.all([loadData(), refreshCondo()]);
  };

  return (
    <Stack spacing={3}>
      <Box>
        <Typography variant="h5" fontWeight={700}>
          Configuración y Tasa de Cambio
        </Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
          Identidad del condominio, reglas de cierre mensual, parámetros LOTTT y registro de tasas BCV.
        </Typography>
      </Box>

      {settingsLoaded && (
        <Paper variant="outlined" sx={{ p: 3, borderColor: "#E1E8EC" }}>
          <form onSubmit={(e) => void settingsForm.handleSubmit(onSaveSettings)(e)} noValidate>
            <Stack spacing={2.5}>
              <Typography variant="subtitle1" fontWeight={700}>
                Parámetros Generales y LOTTT
              </Typography>
              <Stack direction={{ xs: "column", md: "row" }} spacing={2}>
                <Controller
                  name="condominium_name"
                  control={settingsForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Nombre del Condominio"
                      fullWidth
                      required
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="rif"
                  control={settingsForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="RIF"
                      placeholder="J-12345678-9"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="email_sender"
                  control={settingsForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Correo Remitente"
                      type="email"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Stack>
              <Stack direction={{ xs: "column", md: "row" }} spacing={2}>
                <Controller
                  name="reserve_fund_percent"
                  control={settingsForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="% Fondo de Reserva"
                      type="number"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="cutoff_day"
                  control={settingsForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Día de Corte (1-28)"
                      type="number"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="due_days"
                  control={settingsForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Días de Vencimiento"
                      type="number"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="lottt_profit_sharing_days"
                  control={settingsForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Días Utilidades LOTTT"
                      type="number"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="lottt_annual_interest_rate"
                  control={settingsForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Tasa Anual Interés BCV (%)"
                      type="number"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Stack>
              <Divider />
              <Stack spacing={1.5}>
                <Typography variant="subtitle2" fontWeight={700}>
                  Sincronización Automática de Tasa BCV (08:00 y 13:00 VET)
                </Typography>
                <Controller
                  name="auto_sync_bcv_rate"
                  control={settingsForm.control}
                  render={({ field }) => (
                    <FormControlLabel
                      control={
                        <Switch
                          checked={Boolean(field.value)}
                          onChange={(e) => field.onChange(e.target.checked)}
                        />
                      }
                      label="Registrar automáticamente la tasa oficial BCV cada día (no sobrescribe tasas manuales)"
                    />
                  )}
                />
                <Controller
                  name="bcv_rate_api_url"
                  control={settingsForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="URL API Tasa BCV (Override opcional)"
                      placeholder="https://ve.dolarapi.com/v1/dolares/oficial"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={
                        fieldState.error?.message ||
                        `Endpoint efectivo actual: ${effectiveBcvUrl}`
                      }
                    />
                  )}
                />
                {(lastSyncAt || lastSyncStatus) && (
                  <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
                    <Chip
                      size="small"
                      variant="outlined"
                      label={`Última sincronización: ${lastSyncAt || "—"}`}
                    />
                    {lastSyncStatus && (
                      <Typography variant="caption" color="text.secondary">
                        {lastSyncStatus}
                      </Typography>
                    )}
                  </Stack>
                )}
              </Stack>
              <Box>
                <Button
                  type="submit"
                  variant="contained"
                  startIcon={<SaveIcon />}
                  disabled={settingsForm.formState.isSubmitting}
                >
                  Guardar Configuración
                </Button>
              </Box>
            </Stack>
          </form>
        </Paper>
      )}

      <Paper variant="outlined" sx={{ p: 3, borderColor: "#E1E8EC" }}>
        <Stack spacing={2}>
          <Stack
            direction={{ xs: "column", sm: "row" }}
            justifyContent="space-between"
            alignItems={{ xs: "flex-start", sm: "center" }}
            spacing={1.5}
          >
            <Typography variant="subtitle1" fontWeight={700}>
              Tasas de Cambio USD / VES
            </Typography>
            <Button
              variant="outlined"
              size="small"
              startIcon={syncingBcv ? <CircularProgress size={16} /> : <SyncIcon />}
              disabled={syncingBcv}
              onClick={() => void onSyncBcvNow()}
            >
              {syncingBcv ? "Sincronizando BCV..." : "Sincronizar BCV ahora"}
            </Button>
          </Stack>
          <form onSubmit={(e) => void rateForm.handleSubmit(onAddRate)(e)} noValidate>
            <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} alignItems="flex-start">
              <Controller
                name="rate_date"
                control={rateForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    size="small"
                    label="Fecha"
                    type="date"
                    InputLabelProps={{ shrink: true }}
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
              <Controller
                name="rate"
                control={rateForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    size="small"
                    label="Tasa VES por 1 USD"
                    type="number"
                    required
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
              <Controller
                name="source"
                control={rateForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    size="small"
                    select
                    label="Fuente"
                    sx={{ minWidth: 130 }}
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  >
                    <MenuItem value="BCV">BCV</MenuItem>
                    <MenuItem value="Manual">Manual</MenuItem>
                  </TextField>
                )}
              />
              <Button
                type="submit"
                variant="contained"
                startIcon={<AddIcon />}
                disabled={rateForm.formState.isSubmitting}
                sx={{ mt: { sm: 0.25 } }}
              >
                Registrar Tasa
              </Button>
            </Stack>
          </form>

          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Fecha</TableCell>
                <TableCell>Fuente</TableCell>
                <TableCell align="right">Tasa VES/USD</TableCell>
                <TableCell>Notas</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {rates.map((r) => (
                <TableRow key={r.name}>
                  <TableCell>{r.rate_date}</TableCell>
                  <TableCell>{r.source}</TableCell>
                  <TableCell align="right" sx={{ fontWeight: 600 }}>
                    {Number(r.rate).toFixed(4)}
                  </TableCell>
                  <TableCell>{r.notes || "—"}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Stack>
      </Paper>
    </Stack>
  );
}
