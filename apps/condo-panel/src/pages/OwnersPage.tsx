import { useCallback, useEffect, useState } from "react";
import { Link as RouterLink, useNavigate } from "react-router-dom";
import { Controller, useForm } from "react-hook-form";
import { joiResolver } from "@hookform/resolvers/joi";
import {
  Box,
  Button,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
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
  Typography
} from "@mui/material";
import AddIcon from "@mui/icons-material/Add";
import ChevronRightIcon from "@mui/icons-material/ChevronRight";
import { condoApi } from "../api/condoApi";
import { useNotify } from "../components/NotificationContext";
import { ownerFormSchema, type OwnerFormValues } from "../schemas/condoSchemas";
import type { OwnerItem } from "../types/condo";
import { formatMoney } from "../utils/formatters";

const EMPTY_FORM: OwnerFormValues = {
  full_name: "",
  cedula: "",
  email: "",
  phone: "",
  address: "",
  notes: "",
  status: "Activo"
};

export function OwnersPage() {
  const navigate = useNavigate();
  const { notify } = useNotify();
  const [owners, setOwners] = useState<OwnerItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [dialogOpen, setDialogOpen] = useState(false);

  const {
    control,
    handleSubmit,
    reset,
    formState: { isSubmitting }
  } = useForm<OwnerFormValues>({
    resolver: joiResolver(ownerFormSchema),
    mode: "onTouched",
    defaultValues: EMPTY_FORM
  });

  const loadOwners = useCallback(async () => {
    setLoading(true);
    try {
      const res = await condoApi.listOwners({
        status: statusFilter || undefined,
        search: search.trim() || undefined
      });
      setOwners(res.items);
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter]);

  useEffect(() => {
    void loadOwners();
  }, [loadOwners]);

  const openCreate = () => {
    reset(EMPTY_FORM);
    setDialogOpen(true);
  };

  const onSubmit = async (values: OwnerFormValues) => {
    const payload = {
      full_name: values.full_name.trim(),
      cedula: values.cedula.trim().toUpperCase().replace(/[-\s]/g, ""),
      email: values.email.trim().toLowerCase(),
      phone: values.phone.replace(/\s+/g, "").trim(),
      address: values.address.trim(),
      notes: values.notes.trim(),
      status: "Activo"
    };

    const created = await condoApi.createOwner(payload);
    notify(`Propietario ${payload.full_name} registrado.`, "success");
    setDialogOpen(false);
    await loadOwners();
    if (created?.name) {
      navigate(`/owners/${encodeURIComponent(created.name)}`);
    }
  };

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
            Propietarios
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            Selecciona un propietario para ver su detalle, editar sus datos, consultar sus unidades o eliminarlo.
          </Typography>
        </Box>
        <Button variant="contained" startIcon={<AddIcon />} onClick={openCreate}>
          Nuevo Propietario
        </Button>
      </Stack>

      <Paper variant="outlined" sx={{ p: 2, borderColor: "#E1E8EC" }}>
        <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
          <TextField
            size="small"
            label="Buscar por nombre, cédula/RIF, correo o teléfono"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            sx={{ flexGrow: 1 }}
          />
          <TextField
            size="small"
            select
            label="Estado"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            sx={{ minWidth: 160 }}
          >
            <MenuItem value="">Todos</MenuItem>
            <MenuItem value="Activo">Activos</MenuItem>
            <MenuItem value="Inactivo">Inactivos</MenuItem>
          </TextField>
        </Stack>
      </Paper>

      <TableContainer component={Paper} variant="outlined" sx={{ borderColor: "#E1E8EC" }}>
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell>Propietario</TableCell>
              <TableCell>Contacto</TableCell>
              <TableCell align="right">Unidades Activas</TableCell>
              <TableCell align="right">Deuda Consolidada</TableCell>
              <TableCell>Estado</TableCell>
              <TableCell align="right">Detalle</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {loading ? (
              <TableRow>
                <TableCell colSpan={6}>Cargando propietarios...</TableCell>
              </TableRow>
            ) : owners.length === 0 ? (
              <TableRow>
                <TableCell colSpan={6} align="center" sx={{ py: 4, color: "text.secondary" }}>
                  No hay propietarios registrados todavía.
                </TableCell>
              </TableRow>
            ) : (
              owners.map((o) => (
                <TableRow
                  key={o.name}
                  hover
                  sx={{ cursor: "pointer" }}
                  onClick={() => navigate(`/owners/${encodeURIComponent(o.name)}`)}
                >
                  <TableCell>
                    <Typography variant="body2" fontWeight={600}>
                      {o.full_name}
                    </Typography>
                    <Stack direction="row" spacing={0.75} alignItems="center" flexWrap="wrap">
                      <Typography variant="caption" color="text.secondary" sx={{ fontFamily: "monospace" }}>
                        {o.cedula || "—"}
                      </Typography>
                      {(o.custody_accounts_count || 0) > 0 && (
                        <Chip
                          size="small"
                          label={`Custodio (${o.custody_accounts_count})`}
                          color="secondary"
                          variant="outlined"
                        />
                      )}
                    </Stack>
                  </TableCell>
                  <TableCell>
                    {o.email ? <Typography variant="body2">{o.email}</Typography> : null}
                    {o.phone ? (
                      <Typography variant="caption" color="text.secondary" display="block">
                        {o.phone}
                      </Typography>
                    ) : null}
                    {!o.email && !o.phone ? "—" : null}
                  </TableCell>
                  <TableCell align="right">
                    {o.units.length > 0 ? (
                      o.units.length
                    ) : (
                      <Chip size="small" label="Sin unidades" variant="outlined" />
                    )}
                  </TableCell>
                  <TableCell
                    align="right"
                    sx={{
                      fontWeight: 600,
                      color: (o.total_balance_usd || 0) > 0 ? "error.main" : "text.secondary"
                    }}
                  >
                    {formatMoney(o.total_balance_usd || 0)}
                  </TableCell>
                  <TableCell>
                    <Chip
                      size="small"
                      label={o.status}
                      color={o.status === "Activo" ? "success" : "default"}
                      variant="outlined"
                    />
                  </TableCell>
                  <TableCell align="right" onClick={(e) => e.stopPropagation()}>
                    <Button
                      size="small"
                      endIcon={<ChevronRightIcon fontSize="small" />}
                      component={RouterLink}
                      to={`/owners/${encodeURIComponent(o.name)}`}
                    >
                      Ver detalle
                    </Button>
                  </TableCell>
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </TableContainer>

      <Dialog open={dialogOpen} onClose={() => setDialogOpen(false)} maxWidth="sm" fullWidth>
        <form onSubmit={(e) => void handleSubmit(onSubmit)(e)} noValidate>
          <DialogTitle>Registrar Propietario</DialogTitle>
          <DialogContent dividers>
            <Stack spacing={2} sx={{ mt: 0.5 }}>
              <Controller
                name="full_name"
                control={control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Nombre Completo / Razón Social"
                    required
                    autoFocus
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />

              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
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
                      error={Boolean(fieldState.error)}
                      helperText={
                        fieldState.error?.message ||
                        "Sin guiones: V/E sin cero inicial o J/G (ej. J000123456, G2000123450)"
                      }
                    />
                  )}
                />
                <Controller
                  name="phone"
                  control={control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Teléfono"
                      placeholder="0412-1234567 o +584121234567"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Stack>

              <Controller
                name="email"
                control={control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Correo Electrónico"
                    type="email"
                    fullWidth
                    error={Boolean(fieldState.error)}
                    helperText={
                      fieldState.error?.message ||
                      "Requerido para que el propietario pueda afiliarse al Portal de Propietarios (debe coincidir con su correo verificado)"
                    }
                  />
                )}
              />

              <Controller
                name="address"
                control={control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Dirección"
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />

              <Controller
                name="notes"
                control={control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Observaciones"
                    multiline
                    minRows={2}
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setDialogOpen(false)}>Cancelar</Button>
            <Button type="submit" variant="contained" disabled={isSubmitting}>
              Guardar
            </Button>
          </DialogActions>
        </form>
      </Dialog>
    </Stack>
  );
}
