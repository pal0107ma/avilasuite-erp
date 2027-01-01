import { useCallback, useEffect, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { joiResolver } from "@hookform/resolvers/joi";
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  Divider,
  FormControlLabel,
  LinearProgress,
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
import { useCondoDiscovery } from "../context/CondoDiscoveryContext";
import {
  createExchangeRateSchema,
  updateSettingsSchema,
  type CreateExchangeRateFormValues,
  type UpdateSettingsFormValues
} from "../schemas/condoSchemas";
import type {
  AiBillingSummaryResponse,
  AiStatusResponse,
  ExchangeRateItem
} from "../types/condo";
import { todayIso } from "../utils/formatters";

function formatCompactTokens(value: number): string {
  const n = Math.max(0, Math.round(value || 0));
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return String(n);
}

function formatUsd(value: number): string {
  return `$${Number(value || 0).toFixed(2)}`;
}

export function SettingsPage() {
  const { notify } = useNotify();
  const { refresh: refreshCondo, refreshAiStatus } = useCondo();
  const { condominium: discovered } = useCondoDiscovery();
  const [settingsLoaded, setSettingsLoaded] = useState(false);
  const [rates, setRates] = useState<ExchangeRateItem[]>([]);
  const [syncingBcv, setSyncingBcv] = useState(false);
  const [aiStatusInfo, setAiStatusInfo] = useState<AiStatusResponse | null>(null);
  const [aiBillingSummary, setAiBillingSummary] = useState<AiBillingSummaryResponse | null>(null);
  const [selectedAiPeriod, setSelectedAiPeriod] = useState<string>("");
  const [loadingAiBilling, setLoadingAiBilling] = useState(false);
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
      bcv_rate_api_url: "",
      ai_enabled: true,
      ai_extra_budget_usd: 0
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
      condominium_name: s.condominium_name || discovered?.name || "",
      rif: s.rif || discovered?.rif || "",
      email_sender: s.email_sender || "",
      reserve_fund_percent: s.reserve_fund_percent ?? 10,
      cutoff_day: s.cutoff_day ?? 25,
      due_days: s.due_days ?? 10,
      lottt_profit_sharing_days: s.lottt_profit_sharing_days ?? 30,
      lottt_annual_interest_rate: s.lottt_annual_interest_rate ?? 0,
      auto_sync_bcv_rate:
        s.auto_sync_bcv_rate === undefined ? true : Boolean(Number(s.auto_sync_bcv_rate)),
      bcv_rate_api_url: s.bcv_rate_api_url || "",
      ai_enabled: s.ai_enabled === undefined ? true : Boolean(Number(s.ai_enabled)),
      ai_extra_budget_usd: s.ai_extra_budget_usd ?? s.ai_status?.extra_budget_cap_usd ?? 0
    });
    setAiStatusInfo(s.ai_status || null);
    setEffectiveBcvUrl(
      s.effective_bcv_rate_api_url || "https://ve.dolarapi.com/v1/dolares/oficial"
    );
    setLastSyncAt(s.bcv_last_sync_at || "");
    setLastSyncStatus(s.bcv_last_sync_status || "");
    setSettingsLoaded(true);
    setRates(r.items);
    try {
      const summary = await condoApi.getAiBillingSummary(selectedAiPeriod || undefined, 25);
      setAiBillingSummary(summary);
      if (!selectedAiPeriod && summary.current?.period_key) {
        setSelectedAiPeriod(summary.current.period_key);
      }
    } catch {
      setAiBillingSummary(null);
    }
  }, [settingsForm, discovered?.name, discovered?.rif, selectedAiPeriod]);

  const onChangeAiBillingPeriod = async (nextPeriod: string) => {
    setSelectedAiPeriod(nextPeriod);
    setLoadingAiBilling(true);
    try {
      const summary = await condoApi.getAiBillingSummary(nextPeriod, 25);
      setAiBillingSummary(summary);
    } catch {
      notify("No se pudo cargar el detalle mensual de IA.", "warning");
    } finally {
      setLoadingAiBilling(false);
    }
  };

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
      bcv_rate_api_url: values.bcv_rate_api_url.trim(),
      ai_enabled: values.ai_enabled ? 1 : 0,
      ai_extra_budget_usd: Number(values.ai_extra_budget_usd || 0)
    });
    notify("Parámetros del condominio actualizados.", "success");
    await Promise.all([loadData(), refreshCondo(), refreshAiStatus()]);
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
          <form
            onSubmit={(e) =>
              void settingsForm.handleSubmit(onSaveSettings, (errors) => {
                const firstKey = Object.keys(errors)[0];
                const firstMsg = firstKey
                  ? (errors as Record<string, { message?: string }>)[firstKey]?.message
                  : undefined;
                notify(
                  firstMsg
                    ? `No se pudo guardar: ${firstMsg} (revisa los campos arriba).`
                    : "Revisa los campos obligatorios del formulario antes de guardar.",
                  "warning"
                );
              })(e)
            }
            noValidate
          >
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
              <Divider />
              <Stack spacing={1.5}>
                <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
                  <Typography variant="subtitle2" fontWeight={700}>
                    Asistente de Inteligencia Artificial y Presupuesto Mensual
                  </Typography>
                  {aiStatusInfo && (
                    <Chip
                      size="small"
                      color={
                        !aiStatusInfo.configured
                          ? "warning"
                          : aiStatusInfo.base_alert_level === "exhausted_100"
                            ? "error"
                            : aiStatusInfo.base_alert_level === "warning_80"
                              ? "warning"
                              : "success"
                      }
                      variant="outlined"
                      label={
                        aiStatusInfo.configured
                          ? `Cupo base ${aiStatusInfo.period_key}: ${formatCompactTokens(aiStatusInfo.base_tokens_used)} / ${formatCompactTokens(aiStatusInfo.base_tokens_limit)} tokens`
                          : "Servicio IA no configurado en servidor"
                      }
                    />
                  )}
                </Stack>
                <Controller
                  name="ai_enabled"
                  control={settingsForm.control}
                  render={({ field }) => (
                    <FormControlLabel
                      control={
                        <Switch
                          checked={Boolean(field.value)}
                          onChange={(e) => field.onChange(e.target.checked)}
                        />
                      }
                      label="Habilitar Copiloto IA y asistencia en gastos, cobranza, asientos y reportes"
                    />
                  )}
                />
                {aiStatusInfo && (
                  <Stack spacing={1.25} sx={{ p: 2, borderRadius: 2, bgcolor: "#F8FAFB", border: "1px solid #E1E8EC" }}>
                    <Box>
                      <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 0.5 }}>
                        <Typography variant="caption" fontWeight={700} color="text.secondary">
                          Cupo base mensual incluido ({aiStatusInfo.period_key})
                        </Typography>
                        <Typography variant="caption" fontWeight={700}>
                          {formatCompactTokens(aiStatusInfo.base_tokens_used)} /{" "}
                          {formatCompactTokens(aiStatusInfo.base_tokens_limit)} tokens (
                          {aiStatusInfo.base_usage_percent.toFixed(1)}%)
                        </Typography>
                      </Stack>
                      <LinearProgress
                        variant="determinate"
                        value={Math.min(100, aiStatusInfo.base_usage_percent)}
                        color={
                          aiStatusInfo.base_alert_level === "exhausted_100"
                            ? "error"
                            : aiStatusInfo.base_alert_level === "warning_80"
                              ? "warning"
                              : "primary"
                        }
                        sx={{ height: 8, borderRadius: 4 }}
                      />
                      <Typography variant="caption" color="text.secondary" sx={{ mt: 0.5, display: "block" }}>
                        Incluido en la mensualidad del condominio. Se reinicia automáticamente el día 1 de cada mes.
                      </Typography>
                    </Box>

                    {aiStatusInfo.extra_budget_cap_usd > 0 && (
                      <Box>
                        <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 0.5 }}>
                          <Typography variant="caption" fontWeight={700} color="text.secondary">
                            Consumo adicional postpago ({aiStatusInfo.period_key})
                          </Typography>
                          <Typography variant="caption" fontWeight={700}>
                            {formatUsd(aiStatusInfo.extra_spend_usd)} /{" "}
                            {formatUsd(aiStatusInfo.extra_budget_cap_usd)} USD (
                            {aiStatusInfo.extra_usage_percent.toFixed(1)}%)
                          </Typography>
                        </Stack>
                        <LinearProgress
                          variant="determinate"
                          value={Math.min(100, aiStatusInfo.extra_usage_percent)}
                          color={
                            aiStatusInfo.extra_alert_level === "exhausted_100"
                              ? "error"
                              : aiStatusInfo.extra_alert_level === "warning_80"
                                ? "warning"
                                : "secondary"
                          }
                          sx={{ height: 8, borderRadius: 4 }}
                        />
                        <Typography variant="caption" color="text.secondary" sx={{ mt: 0.5, display: "block" }}>
                          Estimado adicional del mes: {formatUsd(aiStatusInfo.extra_spend_usd)} + IVA (
                          {Math.round(aiStatusInfo.iva_rate * 100)}%):{" "}
                          {formatUsd(aiStatusInfo.estimated_extra_iva_usd)} ={" "}
                          <strong>{formatUsd(aiStatusInfo.estimated_extra_total_usd)} USD</strong>.
                        </Typography>
                      </Box>
                    )}

                    {aiStatusInfo.base_alert_level === "warning_80" && (
                      <Alert severity="warning" sx={{ py: 0.25, fontSize: 12.5 }}>
                        Has consumido más del 80% del cupo base incluido este mes.
                      </Alert>
                    )}
                    {aiStatusInfo.base_alert_level === "exhausted_100" &&
                      !aiStatusInfo.can_use_extra_budget && (
                        <Alert severity="error" sx={{ py: 0.25, fontSize: 12.5 }}>
                          Cupo base mensual agotado y tope adicional en {formatUsd(aiStatusInfo.extra_budget_cap_usd)}.
                          Amplía tu tope de crédito adicional USD para continuar usando IA este mes.
                        </Alert>
                      )}
                    {aiStatusInfo.extra_alert_level === "warning_80" && (
                      <Alert severity="warning" sx={{ py: 0.25, fontSize: 12.5 }}>
                        El consumo adicional de IA superó el 80% de tu tope mensual configurado.
                      </Alert>
                    )}
                    {aiStatusInfo.extra_alert_level === "exhausted_100" && (
                      <Alert severity="warning" sx={{ py: 0.25, fontSize: 12.5 }}>
                        Alcanzaste tu tope de crédito adicional USD. No se generarán cargos extra hasta que lo amplíes.
                      </Alert>
                    )}
                  </Stack>
                )}
                <Controller
                  name="ai_extra_budget_usd"
                  control={settingsForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Tope Mensual de Crédito Adicional IA (USD, sin IVA)"
                      type="number"
                      inputProps={{ min: 0, max: 10000, step: "0.50" }}
                      size="small"
                      sx={{ maxWidth: 380 }}
                      error={Boolean(fieldState.error)}
                      helperText={
                        fieldState.error?.message ||
                        "Solo se utiliza en análisis avanzados o si superas tus 5M tokens incluidos. En $0.00 nunca tendrás cargos adicionales."
                      }
                    />
                  )}
                />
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

      {aiBillingSummary && (
        <Paper variant="outlined" sx={{ p: 3, borderColor: "#E1E8EC" }}>
          <Stack spacing={2}>
            <Stack
              direction={{ xs: "column", sm: "row" }}
              justifyContent="space-between"
              alignItems={{ xs: "flex-start", sm: "center" }}
              spacing={1.5}
            >
              <Box>
                <Typography variant="subtitle1" fontWeight={700}>
                  Estado de Cuenta Mensual de IA (Por Condominio)
                </Typography>
                <Typography variant="caption" color="text.secondary">
                  Detalle de cupo base incluido y consumo adicional en USD (facturado al cierre del mes + IVA).
                </Typography>
              </Box>
              <TextField
                select
                size="small"
                label="Período"
                value={selectedAiPeriod || aiBillingSummary.current.period_key}
                onChange={(e) => void onChangeAiBillingPeriod(e.target.value)}
                sx={{ minWidth: 160 }}
              >
                {aiBillingSummary.periods.map((p) => (
                  <MenuItem key={p.period_key} value={p.period_key}>
                    {p.period_key}
                  </MenuItem>
                ))}
              </TextField>
            </Stack>

            {loadingAiBilling ? (
              <Box sx={{ py: 2, display: "flex", justifyContent: "center" }}>
                <CircularProgress size={22} />
              </Box>
            ) : (
              <>
                <Stack direction={{ xs: "column", md: "row" }} spacing={2}>
                  <Paper variant="outlined" sx={{ p: 1.5, flex: 1, borderColor: "#E1E8EC" }}>
                    <Typography variant="caption" color="text.secondary">
                      Cupo Base Incluido Usado
                    </Typography>
                    <Typography variant="h6" fontWeight={700}>
                      {formatCompactTokens(aiBillingSummary.current.base_tokens_used)} /{" "}
                      {formatCompactTokens(aiBillingSummary.current.base_tokens_limit)}
                    </Typography>
                    <Typography variant="caption" color="text.secondary">
                      {aiBillingSummary.current.requests_count} solicitudes registradas
                    </Typography>
                  </Paper>
                  <Paper variant="outlined" sx={{ p: 1.5, flex: 1, borderColor: "#E1E8EC" }}>
                    <Typography variant="caption" color="text.secondary">
                      Consumo Adicional (sin IVA)
                    </Typography>
                    <Typography variant="h6" fontWeight={700}>
                      {formatUsd(aiBillingSummary.current.extra_spend_usd)} USD
                    </Typography>
                    <Typography variant="caption" color="text.secondary">
                      Tope configurado: {formatUsd(aiBillingSummary.current.extra_budget_cap_usd)} USD
                    </Typography>
                  </Paper>
                  <Paper variant="outlined" sx={{ p: 1.5, flex: 1, borderColor: "#E1E8EC" }}>
                    <Typography variant="caption" color="text.secondary">
                      Total Adicional Estimado (con IVA {Math.round(aiBillingSummary.current.iva_rate * 100)}%)
                    </Typography>
                    <Typography variant="h6" fontWeight={700} color="primary.main">
                      {formatUsd(aiBillingSummary.current.estimated_extra_total_usd)} USD
                    </Typography>
                    <Typography variant="caption" color="text.secondary">
                      IVA estimado: {formatUsd(aiBillingSummary.current.estimated_extra_iva_usd)} USD
                    </Typography>
                  </Paper>
                </Stack>

                <Box>
                  <Typography variant="subtitle2" fontWeight={700} sx={{ mb: 1 }}>
                    Actividad reciente del período
                  </Typography>
                  {aiBillingSummary.activity.length === 0 ? (
                    <Typography variant="body2" color="text.secondary">
                      Sin actividad de IA registrada en este período.
                    </Typography>
                  ) : (
                    <Table size="small">
                      <TableHead>
                        <TableRow>
                          <TableCell>Fecha</TableCell>
                          <TableCell>Usuario</TableCell>
                          <TableCell>Operación</TableCell>
                          <TableCell align="right">Cupo base</TableCell>
                          <TableCell align="right">Crédito adicional (USD)</TableCell>
                        </TableRow>
                      </TableHead>
                      <TableBody>
                        {aiBillingSummary.activity.map((ev) => (
                          <TableRow key={ev.id}>
                            <TableCell>{ev.timestamp ? ev.timestamp.slice(0, 16) : "—"}</TableCell>
                            <TableCell>{ev.user || "—"}</TableCell>
                            <TableCell>{ev.action_label}</TableCell>
                            <TableCell align="right">
                              {ev.base_tokens_charged > 0
                                ? `${formatCompactTokens(ev.base_tokens_charged)} tokens`
                                : "—"}
                            </TableCell>
                            <TableCell align="right">
                              {ev.extra_usd > 0 ? `$${ev.extra_usd.toFixed(4)}` : "$0.00"}
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  )}
                </Box>
              </>
            )}
          </Stack>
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
