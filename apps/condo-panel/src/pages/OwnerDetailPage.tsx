import { useCallback, useEffect, useState } from "react";
import { Link as RouterLink, useNavigate, useParams } from "react-router-dom";
import { Controller, useForm } from "react-hook-form";
import { joiResolver } from "@hookform/resolvers/joi";
import {
  Alert,
  Box,
  Breadcrumbs,
  Button,
  Card,
  CardContent,
  Checkbox,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  FormControlLabel,
  Grid,
  Link,
  MenuItem,
  Paper,
  Stack,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tabs,
  TextField,
  Tooltip,
  Typography
} from "@mui/material";
import AddHomeIcon from "@mui/icons-material/AddHome";
import ArrowBackIcon from "@mui/icons-material/ArrowBack";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import SaveIcon from "@mui/icons-material/Save";
import VisibilityIcon from "@mui/icons-material/Visibility";
import { condoApi } from "../api/condoApi";
import { useNotify } from "../components/NotificationContext";
import {
  ReceiptViewerDialog,
  type ReceiptViewerTarget
} from "../components/ReceiptViewerDialog";
import { ownerFormSchema, type OwnerFormValues } from "../schemas/condoSchemas";
import type { OwnerDetailResponse, UnitItem } from "../types/condo";
import { formatMoney, todayIso } from "../utils/formatters";

export function OwnerDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { notify } = useNotify();

  const [owner, setOwner] = useState<OwnerDetailResponse | null>(null);
  const [unitsCatalog, setUnitsCatalog] = useState<UnitItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [detailTab, setDetailTab] = useState(0);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);

  // Asignación rápida de unidad
  const [assignOpen, setAssignOpen] = useState(false);
  const [assignUnitId, setAssignUnitId] = useState("");
  const [assignPercent, setAssignPercent] = useState("100");
  const [assignPrimary, setAssignPrimary] = useState(true);
  const [assignDate, setAssignDate] = useState(todayIso());
  const [assignNotes, setAssignNotes] = useState("");
  const [assigning, setAssigning] = useState(false);

  const [viewerTarget, setViewerTarget] = useState<ReceiptViewerTarget | null>(null);

  const {
    control,
    handleSubmit,
    reset,
    watch,
    formState: { isSubmitting, isDirty }
  } = useForm<OwnerFormValues>({
    resolver: joiResolver(ownerFormSchema),
    mode: "onTouched",
    defaultValues: {
      full_name: "",
      cedula: "",
      email: "",
      phone: "",
      address: "",
      notes: "",
      status: "Activo"
    }
  });

  const watchedCedula = watch("cedula");
  const cedulaChanged = Boolean(
    owner?.cedula &&
      watchedCedula.trim().toUpperCase().replace(/[-\s]/g, "") !==
        owner.cedula.trim().toUpperCase().replace(/[-\s]/g, "")
  );

  const watchedEmail = watch("email");
  const emailChanged = Boolean(
    owner?.email &&
      watchedEmail.trim().toLowerCase() !== owner.email.trim().toLowerCase()
  );

  const loadOwner = useCallback(async () => {
    if (!id) {
      setNotFound(true);
      setLoading(false);
      return;
    }
    setLoading(true);
    setNotFound(false);
    try {
      const [data, unitsRes] = await Promise.all([
        condoApi.getOwner(id, { suppressGlobalError: true }),
        condoApi.listUnits()
      ]);
      setOwner(data);
      setUnitsCatalog(unitsRes.items);
      reset({
        full_name: data.full_name || "",
        cedula: data.cedula || "",
        email: data.email || "",
        phone: data.phone || "",
        address: data.address || "",
        notes: data.notes || "",
        status: data.status === "Inactivo" ? "Inactivo" : "Activo"
      });
    } catch {
      setOwner(null);
      setNotFound(true);
    } finally {
      setLoading(false);
    }
  }, [id, reset]);

  useEffect(() => {
    void loadOwner();
  }, [loadOwner]);

  const onSubmit = async (values: OwnerFormValues) => {
    if (!owner) return;
    await condoApi.updateOwnerById(owner.name, {
      full_name: values.full_name.trim(),
      cedula: values.cedula.trim().toUpperCase().replace(/[-\s]/g, ""),
      email: values.email.trim().toLowerCase(),
      phone: values.phone.replace(/\s+/g, "").trim(),
      address: values.address.trim(),
      notes: values.notes.trim(),
      status: values.status
    });
    notify("Propietario actualizado.", "success");
    await loadOwner();
  };

  const handleAssignUnit = async () => {
    if (!owner || !assignUnitId) return;
    const pct = Number(assignPercent);
    if (!Number.isFinite(pct) || pct <= 0 || pct > 100) {
      notify("Indica un porcentaje de participación entre 0.01% y 100%.", "warning");
      return;
    }
    setAssigning(true);
    try {
      await condoApi.assignUnitOwner({
        unit_code: assignUnitId,
        owner_id: owner.name,
        ownership_percent: pct,
        is_primary: assignPrimary ? 1 : 0,
        start_date: assignDate || todayIso(),
        notes: assignNotes.trim()
      });
      notify("Unidad vinculada al propietario correctamente.", "success");
      setAssignOpen(false);
      setAssignUnitId("");
      setAssignPercent("100");
      setAssignNotes("");
      await loadOwner();
    } finally {
      setAssigning(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!owner) return;
    setDeleting(true);
    try {
      await condoApi.deleteOwner(owner.name);
      notify(`Propietario ${owner.full_name} eliminado.`, "success");
      navigate("/owners");
    } finally {
      setDeleting(false);
      setDeleteOpen(false);
    }
  };

  if (loading) {
    return (
      <Box sx={{ display: "grid", placeItems: "center", py: 8 }}>
        <CircularProgress />
      </Box>
    );
  }

  if (notFound || !owner) {
    return (
      <Stack spacing={2} alignItems="flex-start">
        <Alert severity="warning" sx={{ width: "100%" }}>
          No se encontró el propietario solicitado.
        </Alert>
        <Button startIcon={<ArrowBackIcon />} component={RouterLink} to="/owners">
          Volver a propietarios
        </Button>
      </Stack>
    );
  }

  const activeUnitIds = new Set(owner.active_units.map((u) => u.unit_id));
  const availableUnitsToAssign = unitsCatalog.filter(
    (u) => u.status === "Activa" && !activeUnitIds.has(u.name)
  );
  const custodyAccounts = owner.custody_accounts || [];
  const recentReports = owner.recent_payment_reports || [];

  return (
    <Stack spacing={3}>
      <Stack spacing={1.5}>
        <Breadcrumbs aria-label="breadcrumb">
          <Link component={RouterLink} underline="hover" color="inherit" to="/owners">
            Propietarios
          </Link>
          <Typography color="text.primary" variant="body2" fontWeight={600}>
            {owner.full_name}
          </Typography>
        </Breadcrumbs>

        <Stack
          direction={{ xs: "column", md: "row" }}
          justifyContent="space-between"
          alignItems={{ xs: "flex-start", md: "center" }}
          spacing={2}
        >
          <Stack spacing={0.5}>
            <Stack direction="row" spacing={1.5} alignItems="center" flexWrap="wrap">
              <Typography variant="h5" fontWeight={700}>
                {owner.full_name}
              </Typography>
              <Chip
                size="small"
                label={owner.status}
                color={owner.status === "Activo" ? "success" : "default"}
                variant="outlined"
              />
              {custodyAccounts.length > 0 && (
                <Chip
                  size="small"
                  label={`Custodio (${custodyAccounts.length})`}
                  color="secondary"
                  variant="outlined"
                />
              )}
            </Stack>
            <Typography variant="caption" color="text.secondary" sx={{ fontFamily: "monospace" }}>
              ID: {owner.name} · Cédula/RIF: {owner.cedula || "—"}
            </Typography>
          </Stack>

          <Stack direction="row" spacing={1.25} flexWrap="wrap">
            <Button
              variant="outlined"
              startIcon={<ArrowBackIcon />}
              component={RouterLink}
              to="/owners"
            >
              Volver
            </Button>
            <Button
              variant="contained"
              startIcon={<AddHomeIcon />}
              disabled={owner.status !== "Activo" || availableUnitsToAssign.length === 0}
              onClick={() => setAssignOpen(true)}
            >
              Asignar Unidad
            </Button>
            <Tooltip title={!owner.can_delete ? owner.delete_block_reason || "" : ""}>
              <span>
                <Button
                  variant="outlined"
                  color="error"
                  startIcon={<DeleteOutlineIcon />}
                  disabled={!owner.can_delete}
                  onClick={() => setDeleteOpen(true)}
                >
                  Eliminar
                </Button>
              </span>
            </Tooltip>
          </Stack>
        </Stack>

        {!owner.can_delete && owner.delete_block_reason && (
          <Alert severity="info" variant="outlined">
            {owner.delete_block_reason}
          </Alert>
        )}

        {owner.status === "Activo" && !owner.email && (
          <Alert severity="warning" variant="outlined">
            Este propietario no tiene correo electrónico registrado. Para afiliarse y acceder al
            Portal de Propietarios debe tener un correo registrado que coincida exactamente con su
            cuenta verificada en Keycloak.
          </Alert>
        )}
      </Stack>

      <Grid container spacing={2}>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <Card variant="outlined">
            <CardContent>
              <Typography variant="caption" color="text.secondary">
                Unidades Activas
              </Typography>
              <Typography variant="h5" fontWeight={700} color="primary.main">
                {owner.active_units.length}
              </Typography>
              <Typography variant="caption" color="text.secondary">
                {owner.historic_units.length} histórica(s)
              </Typography>
            </CardContent>
          </Card>
        </Grid>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <Card variant="outlined">
            <CardContent>
              <Typography variant="caption" color="text.secondary">
                Deuda Consolidada (USD)
              </Typography>
              <Typography
                variant="h5"
                fontWeight={700}
                color={(owner.consolidated_balance_usd || 0) > 0 ? "error.main" : "success.main"}
              >
                {formatMoney(owner.consolidated_balance_usd || 0)}
              </Typography>
              <Typography variant="caption" color="text.secondary">
                Suma de unidades activas
              </Typography>
            </CardContent>
          </Card>
        </Grid>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <Card variant="outlined">
            <CardContent>
              <Typography variant="caption" color="text.secondary">
                Saldo a Favor (USD)
              </Typography>
              <Typography variant="h5" fontWeight={700} color="success.main">
                {formatMoney(owner.consolidated_credit_usd || 0)}
              </Typography>
              <Typography variant="caption" color="text.secondary">
                Crédito disponible en unidades
              </Typography>
            </CardContent>
          </Card>
        </Grid>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <Card variant="outlined">
            <CardContent>
              <Typography variant="caption" color="text.secondary">
                Cuentas en Custodia
              </Typography>
              <Typography variant="h5" fontWeight={700} color="secondary.main">
                {custodyAccounts.length}
              </Typography>
              <Typography variant="caption" color="text.secondary">
                {recentReports.length} comprobante(s) recientes
              </Typography>
            </CardContent>
          </Card>
        </Grid>
      </Grid>

      <Paper variant="outlined" sx={{ p: 3, borderColor: "#E1E8EC" }}>
        <form onSubmit={(e) => void handleSubmit(onSubmit)(e)} noValidate>
          <Stack spacing={2.5}>
            <Box>
              <Typography variant="subtitle1" fontWeight={700}>
                Datos del Propietario
              </Typography>
              <Typography variant="body2" color="text.secondary">
                Actualiza la identidad, contacto o estado operativo del propietario.
              </Typography>
            </Box>
            <Divider />

            {cedulaChanged && (
              <Alert severity="warning" variant="outlined">
                <strong>Atención:</strong> Cambiar la Cédula / RIF desvinculará el inicio de sesión
                actual del propietario en la App de Propietarios (Keycloak identifica al titular
                por su cédula). Realiza este cambio solo para corregir un error de tipeo.
              </Alert>
            )}

            {emailChanged && (
              <Alert severity="warning" variant="outlined">
                Cambiar el correo electrónico revocará inmediatamente el acceso al Portal de
                Propietarios hasta que coincida exactamente con el correo verificado de su cuenta
                en Keycloak.
              </Alert>
            )}

            <Grid container spacing={2}>
              <Grid size={{ xs: 12, md: 6 }}>
                <Controller
                  name="full_name"
                  control={control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Nombre Completo / Razón Social"
                      required
                      fullWidth
                      size="small"
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Grid>
              <Grid size={{ xs: 12, md: 3 }}>
                <Controller
                  name="cedula"
                  control={control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      onChange={(e) =>
                        field.onChange(e.target.value.toUpperCase().replace(/[-\s]/g, ""))
                      }
                      label="Cédula / RIF"
                      placeholder="V32145380 o J000123456"
                      required
                      fullWidth
                      size="small"
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Grid>
              <Grid size={{ xs: 12, md: 3 }}>
                <Controller
                  name="status"
                  control={control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      select
                      label="Estado"
                      fullWidth
                      size="small"
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    >
                      <MenuItem value="Activo">Activo</MenuItem>
                      <MenuItem value="Inactivo">Inactivo</MenuItem>
                    </TextField>
                  )}
                />
              </Grid>
              <Grid size={{ xs: 12, md: 6 }}>
                <Controller
                  name="email"
                  control={control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Correo Electrónico"
                      type="email"
                      fullWidth
                      size="small"
                      error={Boolean(fieldState.error)}
                      helperText={
                        fieldState.error?.message ||
                        "Obligatorio para afiliarse al Portal de Propietarios (debe coincidir con Keycloak)"
                      }
                    />
                  )}
                />
              </Grid>
              <Grid size={{ xs: 12, md: 6 }}>
                <Controller
                  name="phone"
                  control={control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Teléfono"
                      placeholder="0412-1234567 o +584121234567"
                      fullWidth
                      size="small"
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Grid>
              <Grid size={{ xs: 12 }}>
                <Controller
                  name="address"
                  control={control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Dirección"
                      fullWidth
                      size="small"
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Grid>
              <Grid size={{ xs: 12 }}>
                <Controller
                  name="notes"
                  control={control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Observaciones"
                      multiline
                      minRows={2}
                      fullWidth
                      size="small"
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Grid>
            </Grid>

            <Stack direction="row" justifyContent="flex-end">
              <Button
                type="submit"
                variant="contained"
                startIcon={<SaveIcon />}
                disabled={isSubmitting || !isDirty}
              >
                Guardar cambios
              </Button>
            </Stack>
          </Stack>
        </form>
      </Paper>

      <Paper variant="outlined" sx={{ borderColor: "#E1E8EC" }}>
        <Tabs
          value={detailTab}
          onChange={(_, v: number) => setDetailTab(v)}
          variant="scrollable"
          scrollButtons="auto"
          sx={{ borderBottom: "1px solid #E1E8EC", px: 2 }}
        >
          <Tab label={`Unidades Activas (${owner.active_units.length})`} />
          <Tab label={`Historial de Titularidad (${owner.historic_units.length})`} />
          <Tab label={`Cuentas en Custodia (${custodyAccounts.length})`} />
          <Tab label={`Comprobantes Reportados (${recentReports.length})`} />
        </Tabs>

        {detailTab === 0 && (
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Unidad</TableCell>
                  <TableCell align="right">Área (m²)</TableCell>
                  <TableCell align="right">Participación</TableCell>
                  <TableCell>Rol</TableCell>
                  <TableCell>Desde</TableCell>
                  <TableCell align="right">Saldo Unidad USD</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {owner.active_units.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={6} align="center" sx={{ py: 3, color: "text.secondary" }}>
                      Este propietario no tiene unidades activas vinculadas.
                    </TableCell>
                  </TableRow>
                ) : (
                  owner.active_units.map((u) => (
                    <TableRow key={u.ownership_name} hover>
                      <TableCell>
                        <Link
                          component={RouterLink}
                          to={`/units/${encodeURIComponent(u.unit_id || u.unit_code)}`}
                          underline="hover"
                          fontWeight={600}
                        >
                          {u.unit_code}
                        </Link>
                        {u.tower_block && (
                          <Typography variant="caption" color="text.secondary" display="block">
                            Torre {u.tower_block}
                          </Typography>
                        )}
                      </TableCell>
                      <TableCell align="right">{Number(u.area_m2).toFixed(2)}</TableCell>
                      <TableCell align="right">{u.ownership_percent.toFixed(2)}%</TableCell>
                      <TableCell>
                        {u.is_primary === 1 ? (
                          <Chip size="small" label="Principal" color="primary" variant="outlined" />
                        ) : (
                          <Chip size="small" label="Copropietario" variant="outlined" />
                        )}
                      </TableCell>
                      <TableCell>{u.start_date}</TableCell>
                      <TableCell align="right">{formatMoney(u.current_balance_usd ?? 0)}</TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </TableContainer>
        )}

        {detailTab === 1 && (
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Unidad</TableCell>
                  <TableCell align="right">%</TableCell>
                  <TableCell>Vigencia</TableCell>
                  <TableCell align="right">Saldo Corte USD</TableCell>
                  <TableCell align="right">Favor Corte</TableCell>
                  <TableCell>Notas</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {owner.historic_units.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={6} align="center" sx={{ py: 3, color: "text.secondary" }}>
                      Sin registros históricos de titularidad.
                    </TableCell>
                  </TableRow>
                ) : (
                  owner.historic_units.map((u) => (
                    <TableRow key={u.ownership_name} hover>
                      <TableCell>
                        <Link
                          component={RouterLink}
                          to={`/units/${encodeURIComponent(u.unit_id || u.unit_code)}`}
                          underline="hover"
                          fontWeight={600}
                        >
                          {u.unit_code}
                        </Link>
                      </TableCell>
                      <TableCell align="right">{u.ownership_percent.toFixed(2)}%</TableCell>
                      <TableCell>
                        {u.start_date} → {u.end_date || "—"}
                      </TableCell>
                      <TableCell align="right">{formatMoney(u.cutoff_balance_usd ?? 0)}</TableCell>
                      <TableCell align="right">{formatMoney(u.cutoff_credit_usd ?? 0)}</TableCell>
                      <TableCell>{u.notes || "—"}</TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </TableContainer>
        )}

        {detailTab === 2 && (
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Cuenta en Custodia</TableCell>
                  <TableCell>Tipo</TableCell>
                  <TableCell>Estado</TableCell>
                  <TableCell align="right">Saldo Actual</TableCell>
                  <TableCell>Notas</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {custodyAccounts.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={5} align="center" sx={{ py: 3, color: "text.secondary" }}>
                      Este propietario no tiene cuentas de tesorería asignadas en custodia.
                    </TableCell>
                  </TableRow>
                ) : (
                  custodyAccounts.map((ca) => (
                    <TableRow key={ca.name} hover>
                      <TableCell sx={{ fontWeight: 600 }}>
                        <Link component={RouterLink} to="/treasury" underline="hover">
                          {ca.account_name}
                        </Link>
                      </TableCell>
                      <TableCell>{ca.account_type}</TableCell>
                      <TableCell>
                        <Chip
                          size="small"
                          label={ca.status}
                          color={ca.status === "Activa" ? "success" : "default"}
                          variant="outlined"
                        />
                      </TableCell>
                      <TableCell align="right" sx={{ fontWeight: 700 }}>
                        {formatMoney(ca.current_balance, ca.currency as "USD" | "VES")}
                      </TableCell>
                      <TableCell>{ca.notes || "—"}</TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </TableContainer>
        )}

        {detailTab === 3 && (
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Fecha</TableCell>
                  <TableCell>Unidad(es)</TableCell>
                  <TableCell>Método / Ref.</TableCell>
                  <TableCell align="right">Monto</TableCell>
                  <TableCell>Estado</TableCell>
                  <TableCell align="right">Comprobante</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {recentReports.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={6} align="center" sx={{ py: 3, color: "text.secondary" }}>
                      Este propietario aún no ha enviado comprobantes desde la App de Propietarios.
                    </TableCell>
                  </TableRow>
                ) : (
                  recentReports.map((rep) => (
                    <TableRow key={rep.name} hover>
                      <TableCell>
                        {rep.payment_date || (rep.submitted_at ? rep.submitted_at.slice(0, 10) : "—")}
                      </TableCell>
                      <TableCell sx={{ fontWeight: 600 }}>{rep.unit_code || rep.unit}</TableCell>
                      <TableCell>
                        {rep.is_receipt_only
                          ? "Solo comprobante"
                          : `${rep.payment_method || "—"}${rep.reference_number ? ` · ${rep.reference_number}` : ""}`}
                      </TableCell>
                      <TableCell align="right">
                        {rep.is_receipt_only || !rep.amount_original
                          ? "—"
                          : formatMoney(rep.amount_original, (rep.currency || "USD") as "USD" | "VES")}
                      </TableCell>
                      <TableCell>
                        <Chip
                          size="small"
                          label={rep.status === "Anulado" ? "Retirado" : rep.status}
                          color={
                            rep.status === "Aprobado"
                              ? "success"
                              : rep.status === "Rechazado" || rep.status === "Revertido"
                                ? "error"
                                : rep.status === "Pendiente"
                                  ? "warning"
                                  : "default"
                          }
                          variant="outlined"
                        />
                      </TableCell>
                      <TableCell align="right">
                        {rep.receipt_s3_key ? (
                          <Button
                            size="small"
                            variant="outlined"
                            startIcon={<VisibilityIcon />}
                            onClick={() =>
                              setViewerTarget({
                                doctype: "Owner Payment Report",
                                docname: rep.name,
                                category: "payments",
                                title: `Comprobante — ${rep.unit_code || rep.unit}`,
                                subtitle: `${owner.full_name} (${owner.cedula})`,
                                s3Key: rep.receipt_s3_key
                              })
                            }
                          >
                            Ver
                          </Button>
                        ) : (
                          "—"
                        )}
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </Paper>

      {/* Diálogo Asignar Unidad */}
      <Dialog open={assignOpen} onClose={assigning ? undefined : () => setAssignOpen(false)} maxWidth="xs" fullWidth>
        <DialogTitle>Asignar Unidad a {owner.full_name}</DialogTitle>
        <DialogContent dividers>
          <Stack spacing={2} sx={{ mt: 0.5 }}>
            <TextField
              select
              size="small"
              label="Unidad Activa *"
              value={assignUnitId}
              onChange={(e) => setAssignUnitId(e.target.value)}
              fullWidth
            >
              {availableUnitsToAssign.map((u) => (
                <MenuItem key={u.name} value={u.name}>
                  {u.unit_code} {u.tower_block ? `· Torre ${u.tower_block}` : ""} (
                  {u.owner_name || "Sin propietario"})
                </MenuItem>
              ))}
            </TextField>
            <Stack direction="row" spacing={1.5}>
              <TextField
                size="small"
                type="number"
                label="Participación (%)"
                value={assignPercent}
                onChange={(e) => setAssignPercent(e.target.value)}
                fullWidth
              />
              <TextField
                size="small"
                type="date"
                label="Fecha inicio"
                value={assignDate}
                onChange={(e) => setAssignDate(e.target.value)}
                InputLabelProps={{ shrink: true }}
                fullWidth
              />
            </Stack>
            <FormControlLabel
              control={
                <Checkbox
                  size="small"
                  checked={assignPrimary}
                  onChange={(e) => setAssignPrimary(e.target.checked)}
                />
              }
              label="Propietario principal de la unidad"
            />
            <TextField
              size="small"
              label="Notas (opcional)"
              value={assignNotes}
              onChange={(e) => setAssignNotes(e.target.value)}
              fullWidth
            />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setAssignOpen(false)} disabled={assigning}>
            Cancelar
          </Button>
          <Button
            variant="contained"
            disabled={assigning || !assignUnitId}
            onClick={() => void handleAssignUnit()}
          >
            {assigning ? "Asignando..." : "Vincular Unidad"}
          </Button>
        </DialogActions>
      </Dialog>

      <Dialog open={deleteOpen} onClose={() => setDeleteOpen(false)} maxWidth="xs" fullWidth>
        <DialogTitle>Eliminar Propietario</DialogTitle>
        <DialogContent>
          <Typography variant="body2">
            ¿Seguro que deseas eliminar permanentemente a <strong>{owner.full_name}</strong> (
            <code>{owner.cedula}</code>)? Esta acción no se puede deshacer.
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDeleteOpen(false)}>Cancelar</Button>
          <Button
            variant="contained"
            color="error"
            disabled={deleting}
            onClick={() => void handleConfirmDelete()}
          >
            Eliminar
          </Button>
        </DialogActions>
      </Dialog>

      <ReceiptViewerDialog
        target={viewerTarget}
        onClose={() => setViewerTarget(null)}
        onUpdated={loadOwner}
      />
    </Stack>
  );
}
