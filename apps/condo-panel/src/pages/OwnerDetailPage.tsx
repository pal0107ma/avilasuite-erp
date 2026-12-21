import { useCallback, useEffect, useState } from "react";
import { Link as RouterLink, useNavigate, useParams } from "react-router-dom";
import { Controller, useForm } from "react-hook-form";
import { joiResolver } from "@hookform/resolvers/joi";
import {
  Alert,
  Box,
  Breadcrumbs,
  Button,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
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
import ArrowBackIcon from "@mui/icons-material/ArrowBack";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import SaveIcon from "@mui/icons-material/Save";
import { condoApi } from "../api/condoApi";
import { useNotify } from "../components/NotificationContext";
import { ownerFormSchema, type OwnerFormValues } from "../schemas/condoSchemas";
import type { OwnerDetailResponse } from "../types/condo";
import { formatMoney } from "../utils/formatters";

export function OwnerDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { notify } = useNotify();

  const [owner, setOwner] = useState<OwnerDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [unitsTab, setUnitsTab] = useState(0);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const {
    control,
    handleSubmit,
    reset,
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

  const loadOwner = useCallback(async () => {
    if (!id) {
      setNotFound(true);
      setLoading(false);
      return;
    }
    setLoading(true);
    setNotFound(false);
    try {
      const data = await condoApi.getOwner(id, { suppressGlobalError: true });
      setOwner(data);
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
      cedula: values.cedula.trim().toUpperCase(),
      email: values.email.trim().toLowerCase(),
      phone: values.phone.replace(/\s+/g, "").trim(),
      address: values.address.trim(),
      notes: values.notes.trim(),
      status: values.status
    });
    notify("Propietario actualizado.", "success");
    await loadOwner();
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
            </Stack>
            <Typography variant="caption" color="text.secondary" sx={{ fontFamily: "monospace" }}>
              ID: {owner.name} · Cédula/RIF: {owner.cedula || "—"}
            </Typography>
          </Stack>

          <Stack direction="row" spacing={1.5} flexWrap="wrap">
            <Button
              variant="outlined"
              startIcon={<ArrowBackIcon />}
              component={RouterLink}
              to="/owners"
            >
              Volver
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
      </Stack>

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
                      label="Cédula / RIF"
                      placeholder="V-32145380 o J-12345678-9"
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
                      helperText={fieldState.error?.message}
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
          value={unitsTab}
          onChange={(_, v: number) => setUnitsTab(v)}
          sx={{ borderBottom: "1px solid #E1E8EC", px: 2 }}
        >
          <Tab label={`Unidades Activas (${owner.active_units.length})`} />
          <Tab label={`Historial de Titularidad (${owner.historic_units.length})`} />
        </Tabs>

        {unitsTab === 0 && (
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

        {unitsTab === 1 && (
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
      </Paper>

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
    </Stack>
  );
}
