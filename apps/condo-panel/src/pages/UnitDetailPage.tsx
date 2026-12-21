import { useCallback, useEffect, useMemo, useState } from "react";
import { Link as RouterLink, useNavigate, useParams } from "react-router-dom";
import { Controller, useForm } from "react-hook-form";
import { joiResolver } from "@hookform/resolvers/joi";
import {
  Alert,
  Box,
  Breadcrumbs,
  Button,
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
  IconButton,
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
import ArrowBackIcon from "@mui/icons-material/ArrowBack";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import DownloadIcon from "@mui/icons-material/Download";
import PersonRemoveIcon from "@mui/icons-material/PersonRemove";
import SaveIcon from "@mui/icons-material/Save";
import SwapHorizIcon from "@mui/icons-material/SwapHoriz";
import { condoApi } from "../api/condoApi";
import { useNotify } from "../components/NotificationContext";
import {
  createAssignUnitOwnerSchema,
  editUnitSchema,
  transferOwnershipSchema,
  type AssignUnitOwnerFormValues,
  type EditUnitFormValues,
  type TransferOwnershipFormValues
} from "../schemas/condoSchemas";
import type { OwnerItem, UnitDetailResponse, UnitOwnershipRecord } from "../types/condo";
import { formatMoney, todayIso } from "../utils/formatters";

interface SelectedOwnerDraft {
  owner_id: string;
  ownership_percent: string;
  is_primary: boolean;
}

function validateCoOwnersList(list: SelectedOwnerDraft[]): string | null {
  if (list.length === 0) {
    return "Debe seleccionar al menos un propietario registrado.";
  }
  let total = 0;
  for (const item of list) {
    const pct = Number(item.ownership_percent);
    if (!Number.isFinite(pct) || pct <= 0 || pct > 100) {
      return "Cada copropietario debe tener una participación mayor a 0% y menor o igual a 100%.";
    }
    total += pct;
  }
  if (total > 100.0001) {
    return `La suma de participaciones (${total.toFixed(2)}%) no puede superar 100%.`;
  }
  return null;
}

export function UnitDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { notify } = useNotify();

  const [unit, setUnit] = useState<UnitDetailResponse | null>(null);
  const [ownersCatalog, setOwnersCatalog] = useState<OwnerItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);

  const [ownershipTab, setOwnershipTab] = useState(0);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const editForm = useForm<EditUnitFormValues>({
    resolver: joiResolver(editUnitSchema),
    mode: "onTouched",
    defaultValues: { unit_code: "", tower_block: "", floor: "", area_m2: "", status: "Activa" }
  });

  const activeLinks = useMemo(
    () => (unit?.ownership_records || []).filter((r) => r.status === "Activo"),
    [unit]
  );
  const historicLinks = useMemo(
    () => (unit?.ownership_records || []).filter((r) => r.status === "Histórico"),
    [unit]
  );
  const activePercentSum = useMemo(
    () => activeLinks.reduce((acc, r) => acc + Number(r.ownership_percent || 0), 0),
    [activeLinks]
  );
  const remainingPercent = useMemo(
    () => Math.max(0, Number((100 - activePercentSum).toFixed(2))),
    [activePercentSum]
  );

  const assignSchema = useMemo(
    () => createAssignUnitOwnerSchema(remainingPercent > 0 ? remainingPercent : 100),
    [remainingPercent]
  );
  const assignForm = useForm<AssignUnitOwnerFormValues>({
    resolver: joiResolver(assignSchema),
    mode: "onTouched",
    defaultValues: {
      owner_id: "",
      ownership_percent: "100",
      is_primary: false,
      start_date: todayIso(),
      notes: ""
    }
  });

  const [transferOwners, setTransferOwners] = useState<SelectedOwnerDraft[]>([]);
  const [transferOwnersError, setTransferOwnersError] = useState<string | null>(null);
  const [transferPickOwnerId, setTransferPickOwnerId] = useState("");
  const transferForm = useForm<TransferOwnershipFormValues>({
    resolver: joiResolver(transferOwnershipSchema),
    mode: "onTouched",
    defaultValues: { transfer_date: todayIso(), notes: "" }
  });

  const ownersById = useMemo(
    () => new Map(ownersCatalog.map((o) => [o.name, o])),
    [ownersCatalog]
  );

  const loadUnit = useCallback(async () => {
    if (!id) {
      setNotFound(true);
      setLoading(false);
      return;
    }
    setLoading(true);
    setNotFound(false);
    try {
      const [unitData, ownersRes] = await Promise.all([
        condoApi.getUnit(id, todayIso(), { suppressGlobalError: true }),
        condoApi.listOwners({ status: "Activo" })
      ]);
      setUnit(unitData);
      setOwnersCatalog(ownersRes.items);
      editForm.reset({
        unit_code: unitData.unit_code || "",
        tower_block: unitData.tower_block || "",
        floor: unitData.floor || "",
        area_m2: String(unitData.area_m2),
        status: unitData.status === "Inactiva" ? "Inactiva" : "Activa"
      });
      const actSum = unitData.ownership_records
        .filter((r) => r.status === "Activo")
        .reduce((acc, r) => acc + Number(r.ownership_percent || 0), 0);
      const rem = Math.max(0, Number((100 - actSum).toFixed(2)));
      assignForm.reset({
        owner_id: "",
        ownership_percent: rem > 0 ? String(rem) : "",
        is_primary: actSum === 0,
        start_date: todayIso(),
        notes: ""
      });
    } catch {
      setUnit(null);
      setNotFound(true);
    } finally {
      setLoading(false);
    }
  }, [id, editForm, assignForm]);

  useEffect(() => {
    void loadUnit();
  }, [loadUnit]);

  const onSaveEdit = async (values: EditUnitFormValues) => {
    if (!unit) return;
    await condoApi.updateUnitById(unit.name, {
      unit_code: values.unit_code.trim().toUpperCase(),
      tower_block: values.tower_block.trim(),
      floor: values.floor.trim(),
      area_m2: Number(values.area_m2),
      status: values.status
    });
    notify(`Unidad ${values.unit_code.trim().toUpperCase()} actualizada.`, "success");
    await loadUnit();
  };

  const onAssignOwner = async (values: AssignUnitOwnerFormValues) => {
    if (!unit) return;
    await condoApi.assignUnitOwner({
      unit_code: unit.name,
      owner_id: values.owner_id,
      ownership_percent: Number(values.ownership_percent),
      is_primary: values.is_primary ? 1 : 0,
      start_date: values.start_date,
      notes: values.notes.trim()
    });
    notify(`Propietario vinculado a ${unit.unit_code}.`, "success");
    await loadUnit();
  };

  const handleRemoveOwnerLink = async (record: UnitOwnershipRecord) => {
    if (!unit) return;
    await condoApi.removeUnitOwner({
      ownership_name: record.name,
      end_date: todayIso(),
      notes: "Desvinculado desde detalle de la unidad"
    });
    notify(`${record.full_name} pasó a historial en ${unit.unit_code}.`, "info");
    await loadUnit();
  };

  const handleAddTransferOwner = () => {
    if (!transferPickOwnerId) return;
    if (transferOwners.some((o) => o.owner_id === transferPickOwnerId)) return;
    const next = [
      ...transferOwners,
      {
        owner_id: transferPickOwnerId,
        ownership_percent: "",
        is_primary: transferOwners.length === 0
      }
    ];
    const even = Number((100 / next.length).toFixed(2));
    setTransferOwners(
      next.map((item, idx) => ({
        ...item,
        ownership_percent:
          idx === next.length - 1
            ? String(Number((100 - even * (next.length - 1)).toFixed(2)))
            : String(even)
      }))
    );
    setTransferOwnersError(null);
    setTransferPickOwnerId("");
  };

  const onConfirmTransfer = async (values: TransferOwnershipFormValues) => {
    if (!unit) return;
    const err = validateCoOwnersList(transferOwners);
    if (err) {
      setTransferOwnersError(err);
      return;
    }
    setTransferOwnersError(null);

    await condoApi.transferOwnership({
      unit_code: unit.name,
      transfer_date: values.transfer_date,
      notes: values.notes.trim(),
      new_owners: transferOwners.map((o) => ({
        owner_id: o.owner_id,
        ownership_percent: Number(o.ownership_percent),
        is_primary: o.is_primary ? 1 : 0
      }))
    });
    notify(`Traspaso registrado en ${unit.unit_code}.`, "success");
    setTransferOwners([]);
    transferForm.reset({ transfer_date: todayIso(), notes: "" });
    setOwnershipTab(0);
    await loadUnit();
  };

  const handleConfirmDelete = async () => {
    if (!unit) return;
    setDeleting(true);
    try {
      await condoApi.deleteUnit(unit.name);
      notify(`Unidad ${unit.unit_code} eliminada.`, "success");
      navigate("/units");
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

  if (notFound || !unit) {
    return (
      <Stack spacing={2} alignItems="flex-start">
        <Alert severity="warning" sx={{ width: "100%" }}>
          No se encontró la unidad solicitada.
        </Alert>
        <Button startIcon={<ArrowBackIcon />} component={RouterLink} to="/units">
          Volver a unidades
        </Button>
      </Stack>
    );
  }

  const availableOwnersToAdd = ownersCatalog.filter(
    (o) => !activeLinks.some((l) => l.owner_id === o.name)
  );

  return (
    <Stack spacing={3}>
      <Stack spacing={1.5}>
        <Breadcrumbs aria-label="breadcrumb">
          <Link component={RouterLink} underline="hover" color="inherit" to="/units">
            Unidades
          </Link>
          <Typography color="text.primary" variant="body2" fontWeight={600}>
            {unit.unit_code}
          </Typography>
        </Breadcrumbs>

        <Stack
          direction={{ xs: "column", md: "row" }}
          justifyContent="space-between"
          alignItems={{ xs: "flex-start", md: "center" }}
          spacing={2}
        >
          <Stack spacing={0.75}>
            <Stack direction="row" spacing={1.5} alignItems="center" flexWrap="wrap">
              <Typography variant="h5" fontWeight={700}>
                Unidad {unit.unit_code}
              </Typography>
              <Chip
                size="small"
                label={unit.status}
                color={unit.status === "Activa" ? "success" : "default"}
                variant="outlined"
              />
            </Stack>
            <Typography variant="caption" color="text.secondary" sx={{ fontFamily: "monospace" }}>
              ID: {unit.name}
            </Typography>
            <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
              <Chip size="small" label={`Área: ${Number(unit.area_m2).toFixed(2)} m²`} variant="outlined" />
              <Chip
                size="small"
                color="primary"
                label={`Alícuota Calc.: ${Number(unit.aliquot_percent).toFixed(4)}%`}
                variant="outlined"
              />
              <Chip
                size="small"
                color={unit.current_balance_usd > 0 ? "warning" : "success"}
                label={`Saldo: ${formatMoney(unit.current_balance_usd)}`}
                variant="outlined"
              />
              <Chip
                size="small"
                label={`Saldo a Favor: ${formatMoney(unit.credit_balance_usd)}`}
                variant="outlined"
              />
            </Stack>
          </Stack>

          <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
            <Button
              variant="outlined"
              startIcon={<ArrowBackIcon />}
              component={RouterLink}
              to="/units"
            >
              Volver
            </Button>
            <Button
              variant="outlined"
              startIcon={<DownloadIcon />}
              onClick={() =>
                void condoApi.downloadFinancialReport({
                  report_type: "unit_statement",
                  file_format: "xlsx",
                  unit_code: unit.name,
                  as_of_date: unit.statement.as_of_date
                })
              }
            >
              Exportar XLSX
            </Button>
            <Tooltip title={!unit.can_delete ? unit.delete_block_reason || "" : ""}>
              <span>
                <Button
                  variant="outlined"
                  color="error"
                  startIcon={<DeleteOutlineIcon />}
                  disabled={!unit.can_delete}
                  onClick={() => setDeleteOpen(true)}
                >
                  Eliminar
                </Button>
              </span>
            </Tooltip>
          </Stack>
        </Stack>

        {!unit.can_delete && unit.delete_block_reason && (
          <Alert severity="info" variant="outlined">
            {unit.delete_block_reason}
          </Alert>
        )}
      </Stack>

      {/* Tarjeta 1: Datos del inmueble */}
      <Paper variant="outlined" sx={{ p: 3, borderColor: "#E1E8EC" }}>
        <form onSubmit={(e) => void editForm.handleSubmit(onSaveEdit)(e)} noValidate>
          <Stack spacing={2.5}>
            <Box>
              <Typography variant="subtitle1" fontWeight={700}>
                Datos del Inmueble
              </Typography>
              <Typography variant="body2" color="text.secondary">
                La unidad guarda únicamente su superficie (m²); su alícuota (%) se recalcula automáticamente sobre las unidades activas ({Number(unit.total_area_m2).toFixed(2)} m² totales).
              </Typography>
            </Box>
            <Divider />
            <Grid container spacing={2}>
              <Grid size={{ xs: 12, sm: 6, md: 2.4 }}>
                <Controller
                  name="unit_code"
                  control={editForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Código de Unidad"
                      required
                      fullWidth
                      size="small"
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Grid>
              <Grid size={{ xs: 12, sm: 6, md: 2.4 }}>
                <Controller
                  name="tower_block"
                  control={editForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Torre / Bloque"
                      fullWidth
                      size="small"
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Grid>
              <Grid size={{ xs: 12, sm: 6, md: 2.4 }}>
                <Controller
                  name="floor"
                  control={editForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Piso"
                      fullWidth
                      size="small"
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Grid>
              <Grid size={{ xs: 12, sm: 6, md: 2.4 }}>
                <Controller
                  name="area_m2"
                  control={editForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Área (m²)"
                      type="number"
                      required
                      fullWidth
                      size="small"
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Grid>
              <Grid size={{ xs: 12, sm: 6, md: 2.4 }}>
                <Controller
                  name="status"
                  control={editForm.control}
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
                      <MenuItem value="Activa">Activa</MenuItem>
                      <MenuItem value="Inactiva">Inactiva</MenuItem>
                    </TextField>
                  )}
                />
              </Grid>
            </Grid>
            <Stack direction="row" justifyContent="flex-end">
              <Button
                type="submit"
                variant="contained"
                startIcon={<SaveIcon />}
                disabled={editForm.formState.isSubmitting || !editForm.formState.isDirty}
              >
                Guardar cambios
              </Button>
            </Stack>
          </Stack>
        </form>
      </Paper>

      {/* Tarjeta 2: Titularidad N:M, Traspasos e Historial */}
      <Paper variant="outlined" sx={{ borderColor: "#E1E8EC" }}>
        <Tabs
          value={ownershipTab}
          onChange={(_, v: number) => setOwnershipTab(v)}
          sx={{ borderBottom: "1px solid #E1E8EC", px: 2 }}
        >
          <Tab label={`Copropietarios Activos (${activeLinks.length})`} />
          <Tab
            label="Traspaso Total (LPH)"
            icon={<SwapHorizIcon fontSize="small" />}
            iconPosition="start"
          />
          <Tab label={`Historial (${historicLinks.length})`} />
        </Tabs>

        <Box sx={{ p: 2.5 }}>
          {ownershipTab === 0 && (
            <Stack spacing={2.5}>
              <Alert severity={activePercentSum === 100 ? "success" : "info"} variant="outlined">
                Participación asignada actualmente: <strong>{activePercentSum.toFixed(2)}%</strong>
                {activePercentSum < 100
                  ? ` (disponible para copropietarios: ${remainingPercent.toFixed(2)}%)`
                  : " (100% asignado)"}
              </Alert>

              {activeLinks.length === 0 ? (
                <Typography variant="body2" color="text.secondary">
                  Esta unidad no tiene propietarios vinculados actualmente.
                </Typography>
              ) : (
                <TableContainer>
                  <Table size="small">
                    <TableHead>
                      <TableRow>
                        <TableCell>Propietario</TableCell>
                        <TableCell>Cédula / RIF</TableCell>
                        <TableCell align="right">Participación</TableCell>
                        <TableCell>Desde</TableCell>
                        <TableCell align="right">Acción</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {activeLinks.map((row) => (
                        <TableRow key={row.name} hover>
                          <TableCell>
                            <Stack direction="row" spacing={1} alignItems="center">
                              <Link
                                component={RouterLink}
                                to={`/owners/${encodeURIComponent(row.owner_id)}`}
                                underline="hover"
                                fontWeight={600}
                              >
                                {row.full_name}
                              </Link>
                              {row.is_primary === 1 && (
                                <Chip size="small" label="Principal" color="primary" variant="outlined" />
                              )}
                            </Stack>
                          </TableCell>
                          <TableCell sx={{ fontFamily: "monospace" }}>{row.cedula || "—"}</TableCell>
                          <TableCell align="right">{row.ownership_percent.toFixed(2)}%</TableCell>
                          <TableCell>{row.start_date}</TableCell>
                          <TableCell align="right">
                            <Button
                              size="small"
                              color="warning"
                              startIcon={<PersonRemoveIcon />}
                              onClick={() => void handleRemoveOwnerLink(row)}
                            >
                              Dar de Baja
                            </Button>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </TableContainer>
              )}

              <Divider />
              <Typography variant="subtitle2" fontWeight={700}>
                Agregar Propietario / Copropietario
              </Typography>
              {availableOwnersToAdd.length === 0 ? (
                <Alert
                  severity="info"
                  variant="outlined"
                  action={
                    <Button size="small" onClick={() => navigate("/owners")}>
                      Crear Propietario
                    </Button>
                  }
                >
                  No hay más propietarios activos disponibles para vincular.
                </Alert>
              ) : remainingPercent <= 0 ? (
                <Alert severity="warning" variant="outlined">
                  El 100% de la unidad ya está asignado. Da de baja a un copropietario o usa la pestaña Traspaso Total.
                </Alert>
              ) : (
                <form onSubmit={(e) => void assignForm.handleSubmit(onAssignOwner)(e)} noValidate>
                  <Stack spacing={1.5}>
                    <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                      <Controller
                        name="owner_id"
                        control={assignForm.control}
                        render={({ field, fieldState }) => (
                          <TextField
                            {...field}
                            select
                            size="small"
                            label="Propietario Registrado"
                            fullWidth
                            error={Boolean(fieldState.error)}
                            helperText={fieldState.error?.message}
                          >
                            {availableOwnersToAdd.map((o) => (
                              <MenuItem key={o.name} value={o.name}>
                                {o.full_name} {o.cedula ? `(${o.cedula})` : ""}
                              </MenuItem>
                            ))}
                          </TextField>
                        )}
                      />
                      <Controller
                        name="ownership_percent"
                        control={assignForm.control}
                        render={({ field, fieldState }) => (
                          <TextField
                            {...field}
                            size="small"
                            label="Participación (%)"
                            type="number"
                            sx={{ width: { sm: 160 } }}
                            error={Boolean(fieldState.error)}
                            helperText={fieldState.error?.message}
                          />
                        )}
                      />
                      <Controller
                        name="start_date"
                        control={assignForm.control}
                        render={({ field, fieldState }) => (
                          <TextField
                            {...field}
                            size="small"
                            label="Fecha Inicio"
                            type="date"
                            InputLabelProps={{ shrink: true }}
                            sx={{ width: { sm: 170 } }}
                            error={Boolean(fieldState.error)}
                            helperText={fieldState.error?.message}
                          />
                        )}
                      />
                    </Stack>
                    <Stack direction="row" justifyContent="space-between" alignItems="center">
                      <Controller
                        name="is_primary"
                        control={assignForm.control}
                        render={({ field }) => (
                          <FormControlLabel
                            control={
                              <Checkbox
                                size="small"
                                checked={field.value}
                                onChange={(e) => field.onChange(e.target.checked)}
                              />
                            }
                            label="Marcar como titular principal"
                          />
                        )}
                      />
                      <Button
                        type="submit"
                        variant="contained"
                        size="small"
                        disabled={assignForm.formState.isSubmitting}
                      >
                        Vincular a Unidad
                      </Button>
                    </Stack>
                  </Stack>
                </form>
              )}
            </Stack>
          )}

          {ownershipTab === 1 && (
            <form onSubmit={(e) => void transferForm.handleSubmit(onConfirmTransfer)(e)} noValidate>
              <Stack spacing={2}>
                <Alert severity="info" variant="outlined">
                  La deuda vigente ({formatMoney(unit.current_balance_usd)}) y el saldo a favor
                  permanecen ligados a la unidad según la Ley de Propiedad Horizontal. Los titulares
                  actuales pasarán a estado <strong>Histórico</strong> con el saldo de corte registrado.
                </Alert>

                {transferOwnersError && (
                  <Alert severity="error" variant="outlined">
                    {transferOwnersError}
                  </Alert>
                )}

                <Stack direction="row" spacing={1}>
                  <TextField
                    select
                    size="small"
                    label="Seleccionar nuevo propietario"
                    fullWidth
                    value={transferPickOwnerId}
                    onChange={(e) => setTransferPickOwnerId(e.target.value)}
                  >
                    {ownersCatalog
                      .filter((o) => !transferOwners.some((sel) => sel.owner_id === o.name))
                      .map((o) => (
                        <MenuItem key={o.name} value={o.name}>
                          {o.full_name} {o.cedula ? `(${o.cedula})` : ""}
                        </MenuItem>
                      ))}
                  </TextField>
                  <Button
                    variant="outlined"
                    onClick={handleAddTransferOwner}
                    disabled={!transferPickOwnerId}
                  >
                    Agregar
                  </Button>
                </Stack>

                {transferOwners.length > 0 && (
                  <Stack spacing={1}>
                    {transferOwners.map((item, idx) => {
                      const info = ownersById.get(item.owner_id);
                      return (
                        <Paper key={item.owner_id} variant="outlined" sx={{ p: 1.25 }}>
                          <Stack direction="row" spacing={1.5} alignItems="center">
                            <Box sx={{ flexGrow: 1 }}>
                              <Typography variant="body2" fontWeight={600}>
                                {info?.full_name || item.owner_id}
                              </Typography>
                            </Box>
                            <TextField
                              size="small"
                              label="%"
                              type="number"
                              sx={{ width: 90 }}
                              value={item.ownership_percent}
                              onChange={(e) => {
                                setTransferOwnersError(null);
                                setTransferOwners((prev) =>
                                  prev.map((row, i) =>
                                    i === idx ? { ...row, ownership_percent: e.target.value } : row
                                  )
                                );
                              }}
                            />
                            <FormControlLabel
                              control={
                                <Checkbox
                                  size="small"
                                  checked={item.is_primary}
                                  onChange={(e) =>
                                    setTransferOwners((prev) =>
                                      prev.map((row, i) =>
                                        i === idx ? { ...row, is_primary: e.target.checked } : row
                                      )
                                    )
                                  }
                                />
                              }
                              label={<Typography variant="caption">Principal</Typography>}
                            />
                            <IconButton
                              size="small"
                              color="error"
                              onClick={() => {
                                setTransferOwnersError(null);
                                setTransferOwners((prev) => prev.filter((_, i) => i !== idx));
                              }}
                            >
                              <DeleteOutlineIcon fontSize="small" />
                            </IconButton>
                          </Stack>
                        </Paper>
                      );
                    })}
                  </Stack>
                )}

                <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                  <Controller
                    name="transfer_date"
                    control={transferForm.control}
                    render={({ field, fieldState }) => (
                      <TextField
                        {...field}
                        label="Fecha de Traspaso"
                        type="date"
                        InputLabelProps={{ shrink: true }}
                        sx={{ minWidth: 180 }}
                        error={Boolean(fieldState.error)}
                        helperText={fieldState.error?.message}
                      />
                    )}
                  />
                  <Controller
                    name="notes"
                    control={transferForm.control}
                    render={({ field, fieldState }) => (
                      <TextField
                        {...field}
                        label="Observaciones (ej. documento de venta)"
                        fullWidth
                        error={Boolean(fieldState.error)}
                        helperText={fieldState.error?.message}
                      />
                    )}
                  />
                </Stack>

                <Box>
                  <Button
                    type="submit"
                    variant="contained"
                    disabled={transferForm.formState.isSubmitting}
                  >
                    Confirmar Traspaso
                  </Button>
                </Box>
              </Stack>
            </form>
          )}

          {ownershipTab === 2 && (
            <TableContainer>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Propietario</TableCell>
                    <TableCell align="right">%</TableCell>
                    <TableCell>Vigencia</TableCell>
                    <TableCell align="right">Saldo Corte USD</TableCell>
                    <TableCell align="right">Favor Corte</TableCell>
                    <TableCell>Notas</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {historicLinks.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={6} align="center" sx={{ py: 3, color: "text.secondary" }}>
                        Sin registros históricos de titularidad todavía.
                      </TableCell>
                    </TableRow>
                  ) : (
                    historicLinks.map((row) => (
                      <TableRow key={row.name} hover>
                        <TableCell>
                          <Link
                            component={RouterLink}
                            to={`/owners/${encodeURIComponent(row.owner_id)}`}
                            underline="hover"
                            fontWeight={600}
                          >
                            {row.full_name}
                          </Link>
                          {row.cedula ? ` (${row.cedula})` : ""}
                        </TableCell>
                        <TableCell align="right">{row.ownership_percent.toFixed(2)}%</TableCell>
                        <TableCell>
                          {row.start_date} → {row.end_date || "—"}
                        </TableCell>
                        <TableCell align="right">{formatMoney(row.cutoff_balance_usd)}</TableCell>
                        <TableCell align="right">{formatMoney(row.cutoff_credit_usd)}</TableCell>
                        <TableCell>{row.notes || "—"}</TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </TableContainer>
          )}
        </Box>
      </Paper>

      {/* Tarjeta 3: Estado de Cuenta */}
      <Paper variant="outlined" sx={{ p: 3, borderColor: "#E1E8EC" }}>
        <Stack spacing={2}>
          <Stack
            direction={{ xs: "column", sm: "row" }}
            justifyContent="space-between"
            alignItems={{ sm: "center" }}
            spacing={1}
          >
            <Box>
              <Typography variant="subtitle1" fontWeight={700}>
                Estado de Cuenta (al {unit.statement.as_of_date})
              </Typography>
              <Typography variant="body2" color="text.secondary">
                Movimientos contables asociados a la unidad.
              </Typography>
            </Box>
            <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
              <Chip
                size="small"
                label={`Pendiente: ${formatMoney(unit.statement.outstanding_usd)}`}
                color="warning"
              />
              <Chip
                size="small"
                label={`Saldo a Favor: ${formatMoney(unit.statement.credit_balance_usd)}`}
                color="success"
              />
              <Chip size="small" label={`Tramo: ${unit.statement.aging_bucket}`} variant="outlined" />
            </Stack>
          </Stack>
          <Divider />
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Fecha</TableCell>
                  <TableCell>Tipo</TableCell>
                  <TableCell>Descripción</TableCell>
                  <TableCell align="right">Cargo</TableCell>
                  <TableCell align="right">Abono</TableCell>
                  <TableCell align="right">Saldo</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {unit.statement.ledger.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={6} align="center" sx={{ py: 3, color: "text.secondary" }}>
                      Sin movimientos registrados para esta unidad.
                    </TableCell>
                  </TableRow>
                ) : (
                  unit.statement.ledger.map((row, idx) => (
                    <TableRow key={`${row.reference}-${idx}`}>
                      <TableCell>{row.date}</TableCell>
                      <TableCell>{row.entry_type}</TableCell>
                      <TableCell>{row.description}</TableCell>
                      <TableCell align="right">{formatMoney(row.debit_usd)}</TableCell>
                      <TableCell align="right">{formatMoney(row.credit_usd)}</TableCell>
                      <TableCell align="right" sx={{ fontWeight: 600 }}>
                        {formatMoney(row.running_balance_usd)}
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </TableContainer>
        </Stack>
      </Paper>

      <Dialog open={deleteOpen} onClose={() => setDeleteOpen(false)} maxWidth="xs" fullWidth>
        <DialogTitle>Eliminar Unidad {unit.unit_code}</DialogTitle>
        <DialogContent>
          <Stack spacing={1.5}>
            <Typography variant="body2">
              ¿Seguro que deseas eliminar permanentemente la unidad <strong>{unit.unit_code}</strong>?
              Las alícuotas del resto de unidades activas se recalcularán automáticamente.
            </Typography>
            {unit.active_links_count > 0 && (
              <Alert severity="warning" variant="outlined">
                Esta unidad tiene <strong>{unit.active_links_count}</strong> vínculo(s) activo(s) sin
                historial que también se eliminarán al confirmar.
              </Alert>
            )}
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDeleteOpen(false)}>Cancelar</Button>
          <Button
            variant="contained"
            color="error"
            disabled={deleting}
            onClick={() => void handleConfirmDelete()}
          >
            Eliminar Unidad
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
