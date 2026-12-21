import { useCallback, useEffect, useMemo, useState } from "react";
import { Link as RouterLink, useNavigate } from "react-router-dom";
import { Controller, useForm } from "react-hook-form";
import { joiResolver } from "@hookform/resolvers/joi";
import {
  Alert,
  Box,
  Button,
  Checkbox,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  FormControlLabel,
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
  Typography
} from "@mui/material";
import AddIcon from "@mui/icons-material/Add";
import ChevronRightIcon from "@mui/icons-material/ChevronRight";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import PeopleIcon from "@mui/icons-material/People";
import { condoApi } from "../api/condoApi";
import { useNotify } from "../components/NotificationContext";
import { createUnitSchema, type CreateUnitFormValues } from "../schemas/condoSchemas";
import type { OwnerItem, UnitsListResponse } from "../types/condo";
import { formatMoney } from "../utils/formatters";

interface SelectedOwnerDraft {
  owner_id: string;
  ownership_percent: string;
  is_primary: boolean;
}

function validateCoOwnersList(list: SelectedOwnerDraft[]): string | null {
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

export function UnitsPage() {
  const navigate = useNavigate();
  const { notify } = useNotify();

  const [data, setData] = useState<UnitsListResponse | null>(null);
  const [ownersCatalog, setOwnersCatalog] = useState<OwnerItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState<string>("Activa");

  const [createOpen, setCreateOpen] = useState(false);
  const [initialOwners, setInitialOwners] = useState<SelectedOwnerDraft[]>([]);
  const [initialOwnersError, setInitialOwnersError] = useState<string | null>(null);
  const [pickOwnerId, setPickOwnerId] = useState("");

  const createForm = useForm<CreateUnitFormValues>({
    resolver: joiResolver(createUnitSchema),
    mode: "onTouched",
    defaultValues: { unit_code: "", tower_block: "", floor: "", area_m2: "" }
  });

  const loadUnits = useCallback(async () => {
    setLoading(true);
    try {
      const [unitRes, ownerRes] = await Promise.all([
        condoApi.listUnits(statusFilter || undefined),
        condoApi.listOwners({ status: "Activo" })
      ]);
      setData(unitRes);
      setOwnersCatalog(ownerRes.items);
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    void loadUnits();
  }, [loadUnits]);

  const ownersById = useMemo(
    () => new Map(ownersCatalog.map((o) => [o.name, o])),
    [ownersCatalog]
  );

  const handleOpenCreate = () => {
    createForm.reset({ unit_code: "", tower_block: "", floor: "", area_m2: "" });
    setInitialOwners([]);
    setInitialOwnersError(null);
    setPickOwnerId("");
    setCreateOpen(true);
  };

  const handleAddInitialOwner = () => {
    if (!pickOwnerId) return;
    if (initialOwners.some((o) => o.owner_id === pickOwnerId)) return;
    const next = [
      ...initialOwners,
      {
        owner_id: pickOwnerId,
        ownership_percent: "",
        is_primary: initialOwners.length === 0
      }
    ];
    const even = Number((100 / next.length).toFixed(2));
    setInitialOwners(
      next.map((item, idx) => ({
        ...item,
        ownership_percent:
          idx === next.length - 1
            ? String(Number((100 - even * (next.length - 1)).toFixed(2)))
            : String(even)
      }))
    );
    setInitialOwnersError(null);
    setPickOwnerId("");
  };

  const onCreateUnit = async (values: CreateUnitFormValues) => {
    const ownersErr = validateCoOwnersList(initialOwners);
    if (ownersErr) {
      setInitialOwnersError(ownersErr);
      return;
    }
    setInitialOwnersError(null);

    const code = values.unit_code.trim().toUpperCase();
    const created = await condoApi.createUnit({
      unit_code: code,
      tower_block: values.tower_block.trim(),
      floor: values.floor.trim(),
      area_m2: Number(values.area_m2),
      ...(initialOwners.length > 0
        ? {
            owners: initialOwners.map((o) => ({
              owner_id: o.owner_id,
              ownership_percent: Number(o.ownership_percent),
              is_primary: o.is_primary ? 1 : 0
            }))
          }
        : {})
    });
    notify(`Unidad ${code} creada.`, "success");
    setCreateOpen(false);
    await loadUnits();
    if (created?.name) {
      navigate(`/units/${encodeURIComponent(created.name)}`);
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
            Unidades y Alícuotas
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            Selecciona una unidad para editar su superficie, gestionar copropietarios/traspasos, ver su estado de cuenta o eliminarla.
          </Typography>
        </Box>
        <Stack direction="row" spacing={1}>
          <Button variant="outlined" startIcon={<PeopleIcon />} onClick={() => navigate("/owners")}>
            Propietarios
          </Button>
          <Button variant="contained" startIcon={<AddIcon />} onClick={handleOpenCreate}>
            Nueva Unidad
          </Button>
        </Stack>
      </Stack>

      {data && (
        <Stack
          direction={{ xs: "column", md: "row" }}
          spacing={2}
          alignItems={{ md: "center" }}
        >
          <Alert
            severity={data.active_units_count > 0 ? "success" : "info"}
            variant="outlined"
            sx={{ flexGrow: 1 }}
          >
            {data.active_units_count > 0 ? (
              <>
                <strong>{data.active_units_count}</strong> unidades activas · Superficie total:{" "}
                <strong>{Number(data.total_area_m2).toFixed(2)} m²</strong> · Alícuotas calculadas
                automáticamente por m² (<strong>{data.aliquot_summary.total_percent}%</strong>).
              </>
            ) : (
              "Sin unidades activas todavía. Cada unidad guarda su superficie en m² y su alícuota (%) se calcula automáticamente."
            )}
          </Alert>
          <TextField
            size="small"
            select
            label="Mostrar"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            sx={{ minWidth: 160 }}
          >
            <MenuItem value="Activa">Activas</MenuItem>
            <MenuItem value="Inactiva">Inactivas</MenuItem>
            <MenuItem value="">Todas</MenuItem>
          </TextField>
        </Stack>
      )}

      <TableContainer component={Paper} variant="outlined" sx={{ borderColor: "#E1E8EC" }}>
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell>Unidad</TableCell>
              <TableCell>Propietario(s)</TableCell>
              <TableCell align="right">Área (m²)</TableCell>
              <TableCell align="right">Alícuota Calc. (%)</TableCell>
              <TableCell align="right">Saldo USD</TableCell>
              <TableCell align="right">Detalle</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {loading ? (
              <TableRow>
                <TableCell colSpan={6}>Cargando unidades...</TableCell>
              </TableRow>
            ) : !data?.items.length ? (
              <TableRow>
                <TableCell colSpan={6} align="center" sx={{ py: 4, color: "text.secondary" }}>
                  Sin unidades registradas todavía.
                </TableCell>
              </TableRow>
            ) : (
              data.items.map((u) => (
                <TableRow
                  key={u.name}
                  hover
                  sx={{ cursor: "pointer" }}
                  onClick={() => navigate(`/units/${encodeURIComponent(u.name)}`)}
                >
                  <TableCell>
                    <Typography variant="body2" fontWeight={600}>
                      {u.unit_code}
                    </Typography>
                    {(u.tower_block || u.floor) && (
                      <Typography variant="caption" color="text.secondary" display="block">
                        {[u.tower_block && `Torre ${u.tower_block}`, u.floor && `Piso ${u.floor}`]
                          .filter(Boolean)
                          .join(" · ")}
                      </Typography>
                    )}
                  </TableCell>
                  <TableCell>
                    {u.owners.length === 0 ? (
                      <Chip size="small" label="Sin propietario" variant="outlined" />
                    ) : (
                      <Typography variant="body2">{u.owner_name}</Typography>
                    )}
                  </TableCell>
                  <TableCell align="right">{Number(u.area_m2).toFixed(2)}</TableCell>
                  <TableCell align="right">{Number(u.aliquot_percent).toFixed(4)}%</TableCell>
                  <TableCell align="right">
                    <Chip
                      size="small"
                      label={formatMoney(u.current_balance_usd)}
                      color={u.current_balance_usd > 0 ? "warning" : "success"}
                      variant="outlined"
                    />
                  </TableCell>
                  <TableCell align="right" onClick={(e) => e.stopPropagation()}>
                    <Button
                      size="small"
                      endIcon={<ChevronRightIcon fontSize="small" />}
                      component={RouterLink}
                      to={`/units/${encodeURIComponent(u.name)}`}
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

      <Dialog open={createOpen} onClose={() => setCreateOpen(false)} maxWidth="sm" fullWidth>
        <form onSubmit={(e) => void createForm.handleSubmit(onCreateUnit)(e)} noValidate>
          <DialogTitle>Registrar Unidad</DialogTitle>
          <DialogContent dividers>
            <Stack spacing={2} sx={{ mt: 0.5 }}>
              <Controller
                name="unit_code"
                control={createForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Código de Unidad (ej. A-01)"
                    required
                    autoFocus
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="tower_block"
                  control={createForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Torre / Bloque"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="floor"
                  control={createForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Piso"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="area_m2"
                  control={createForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Área (m²)"
                      type="number"
                      fullWidth
                      required
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Stack>

              <Divider />
              <Box>
                <Typography variant="subtitle2" fontWeight={700}>
                  Vincular Propietarios Existentes (opcional)
                </Typography>
                <Typography variant="caption" color="text.secondary">
                  Puedes vincular uno o varios copropietarios registrados aquí o hacerlo luego desde el detalle de la unidad.
                </Typography>
              </Box>

              {initialOwnersError && (
                <Alert severity="error" variant="outlined">
                  {initialOwnersError}
                </Alert>
              )}

              {ownersCatalog.length === 0 ? (
                <Alert
                  severity="info"
                  variant="outlined"
                  action={
                    <Button
                      size="small"
                      onClick={() => {
                        setCreateOpen(false);
                        navigate("/owners");
                      }}
                    >
                      Ir a Propietarios
                    </Button>
                  }
                >
                  No hay propietarios registrados todavía. Puedes guardar la unidad ahora y vincular propietarios después.
                </Alert>
              ) : (
                <>
                  <Stack direction="row" spacing={1}>
                    <TextField
                      select
                      size="small"
                      label="Seleccionar propietario"
                      fullWidth
                      value={pickOwnerId}
                      onChange={(e) => setPickOwnerId(e.target.value)}
                    >
                      {ownersCatalog
                        .filter((o) => !initialOwners.some((sel) => sel.owner_id === o.name))
                        .map((o) => (
                          <MenuItem key={o.name} value={o.name}>
                            {o.full_name} {o.cedula ? `(${o.cedula})` : ""}
                          </MenuItem>
                        ))}
                    </TextField>
                    <Button
                      variant="outlined"
                      onClick={handleAddInitialOwner}
                      disabled={!pickOwnerId}
                      sx={{ whiteSpace: "nowrap" }}
                    >
                      Vincular
                    </Button>
                  </Stack>

                  {initialOwners.length > 0 && (
                    <Stack spacing={1}>
                      {initialOwners.map((item, idx) => {
                        const info = ownersById.get(item.owner_id);
                        return (
                          <Paper
                            key={item.owner_id}
                            variant="outlined"
                            sx={{ p: 1.25, borderColor: "#E1E8EC" }}
                          >
                            <Stack direction="row" spacing={1.5} alignItems="center">
                              <Box sx={{ flexGrow: 1 }}>
                                <Typography variant="body2" fontWeight={600}>
                                  {info?.full_name || item.owner_id}
                                </Typography>
                                {info?.cedula && (
                                  <Typography variant="caption" color="text.secondary">
                                    {info.cedula}
                                  </Typography>
                                )}
                              </Box>
                              <TextField
                                size="small"
                                label="%"
                                type="number"
                                sx={{ width: 90 }}
                                value={item.ownership_percent}
                                onChange={(e) => {
                                  setInitialOwnersError(null);
                                  setInitialOwners((prev) =>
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
                                      setInitialOwners((prev) =>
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
                                  setInitialOwnersError(null);
                                  setInitialOwners((prev) => prev.filter((_, i) => i !== idx));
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
                </>
              )}
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setCreateOpen(false)}>Cancelar</Button>
            <Button
              type="submit"
              variant="contained"
              disabled={createForm.formState.isSubmitting}
            >
              Guardar
            </Button>
          </DialogActions>
        </form>
      </Dialog>
    </Stack>
  );
}
