import { useCallback, useEffect, useState } from "react";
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
  FormControlLabel,
  IconButton,
  Paper,
  Stack,
  Switch,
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
import MailOutlineIcon from "@mui/icons-material/MailOutline";
import SecurityIcon from "@mui/icons-material/Security";
import {
  keycloakAdminApi,
  type KeycloakRoleDTO,
  type KeycloakUserDTO
} from "../api/keycloakAdminApi";
import { useAuth } from "../auth/AuthContext";
import { useNotify } from "../components/NotificationContext";
import { createKeycloakUserSchema } from "../schemas/user.schema";
import type { CreateKeycloakUserInput } from "../types/launcher";

export function UsersPage() {
  const { user: currentUser, hasUserManagerRole } = useAuth();
  const { notify } = useNotify();
  const currentUserId = currentUser?.profile.sub;
  const [users, setUsers] = useState<KeycloakUserDTO[]>([]);
  const [roleMap, setRoleMap] = useState<Record<string, boolean>>({});
  const [userManagerRole, setUserManagerRole] = useState<KeycloakRoleDTO | null>(null);
  const [search, setSearch] = useState("");
  const [createOpen, setCreateOpen] = useState(false);

  const loadUsers = useCallback(async () => {
    if (!hasUserManagerRole) return;
    const [list, umRole] = await Promise.all([
      keycloakAdminApi.listUsers(search),
      keycloakAdminApi.getRealmRole("user-manager")
    ]);
    const otherUsers = currentUserId ? list.filter((u) => u.id !== currentUserId) : list;
    setUsers(otherUsers);
    setUserManagerRole(umRole);

    const roleEntries = await Promise.all(
      otherUsers.map(async (u) => {
        const roles = await keycloakAdminApi.getUserRealmRoles(u.id);
        return [u.id, roles.some((r) => r.name === "user-manager")] as const;
      })
    );
    setRoleMap(Object.fromEntries(roleEntries));
  }, [hasUserManagerRole, search, currentUserId]);

  useEffect(() => {
    void loadUsers();
  }, [loadUsers]);

  if (!hasUserManagerRole) {
    return (
      <Alert severity="warning">
        No tienes asignado el rol <code>user-manager</code> en <code>isolated/managers</code> para
        administrar usuarios de la compañía gestora.
      </Alert>
    );
  }

  const toggleEnabled = async (user: KeycloakUserDTO) => {
    await keycloakAdminApi.setUserEnabled(user, !user.enabled);
    notify(`Usuario ${!user.enabled ? "activado" : "desactivado"}.`, "success");
    void loadUsers();
  };

  const toggleUserManager = async (user: KeycloakUserDTO) => {
    if (!userManagerRole) return;
    const hasRole = Boolean(roleMap[user.id]);
    if (hasRole) {
      await keycloakAdminApi.revokeRealmRole(user.id, userManagerRole);
      notify("Rol user-manager revocado.", "info");
    } else {
      await keycloakAdminApi.assignRealmRole(user.id, userManagerRole);
      notify("Rol user-manager asignado.", "success");
    }
    void loadUsers();
  };

  const sendPasswordEmail = async (user: KeycloakUserDTO) => {
    await keycloakAdminApi.sendUpdatePasswordEmail(user.id);
    notify(`Correo de definición de contraseña enviado a ${user.email}.`, "success");
  };

  const handleDeleteUser = async (user: KeycloakUserDTO) => {
    const label = user.email || user.username;
    if (!window.confirm(`¿Eliminar definitivamente al usuario "${label}" de isolated/managers?`)) {
      return;
    }
    await keycloakAdminApi.deleteUser(user.id);
    notify(`Usuario ${label} eliminado.`, "success");
    void loadUsers();
  };

  return (
    <Stack spacing={3}>
      <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" spacing={2}>
        <Box>
          <Typography variant="h5" fontWeight={700}>
            Usuarios de la gestora
          </Typography>
          <Typography variant="body2" color="text.secondary">
            Gestión directa contra <code>isolated/managers</code> vía Keycloak Admin REST API (rol{" "}
            <code>user-manager</code>).
          </Typography>
        </Box>
        <Button variant="contained" startIcon={<AddIcon />} onClick={() => setCreateOpen(true)}>
          Nuevo usuario
        </Button>
      </Stack>

      <Paper variant="outlined" sx={{ p: 2 }}>
        <TextField
          size="small"
          fullWidth
          label="Buscar por correo o nombre"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </Paper>

      <TableContainer component={Paper} variant="outlined">
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell>Correo</TableCell>
              <TableCell>Nombre</TableCell>
              <TableCell>Rol user-manager</TableCell>
              <TableCell>Activo</TableCell>
              <TableCell align="right">Acciones</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {users.length === 0 && (
              <TableRow>
                <TableCell colSpan={5} align="center" sx={{ py: 4, color: "text.secondary" }}>
                  No hay otros usuarios registrados.
                </TableCell>
              </TableRow>
            )}
            {users.map((user) => (
              <TableRow key={user.id} hover>
                <TableCell>{user.email || user.username}</TableCell>
                <TableCell>
                  {[user.firstName, user.lastName].filter(Boolean).join(" ") || "—"}
                </TableCell>
                <TableCell>
                  <Chip
                    size="small"
                    label={roleMap[user.id] ? "Sí" : "No"}
                    color={roleMap[user.id] ? "primary" : "default"}
                  />
                </TableCell>
                <TableCell>
                  <Switch
                    size="small"
                    checked={user.enabled}
                    onChange={() => void toggleEnabled(user)}
                  />
                </TableCell>
                <TableCell align="right">
                  <Tooltip
                    title={
                      roleMap[user.id] ? "Revocar rol user-manager" : "Asignar rol user-manager"
                    }
                  >
                    <IconButton size="small" onClick={() => void toggleUserManager(user)}>
                      <SecurityIcon
                        fontSize="small"
                        color={roleMap[user.id] ? "primary" : "inherit"}
                      />
                    </IconButton>
                  </Tooltip>
                  <Tooltip title="Enviar correo UPDATE_PASSWORD (Resend SMTP)">
                    <IconButton size="small" onClick={() => void sendPasswordEmail(user)}>
                      <MailOutlineIcon fontSize="small" />
                    </IconButton>
                  </Tooltip>
                  <Tooltip title="Eliminar usuario">
                    <IconButton
                      size="small"
                      color="error"
                      onClick={() => void handleDeleteUser(user)}
                    >
                      <DeleteOutlineIcon fontSize="small" />
                    </IconButton>
                  </Tooltip>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>

      <CreateUserDialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={() => {
          setCreateOpen(false);
          void loadUsers();
        }}
      />
    </Stack>
  );
}

function CreateUserDialog({
  open,
  onClose,
  onCreated
}: {
  open: boolean;
  onClose: () => void;
  onCreated: () => void;
}) {
  const { notify } = useNotify();
  const {
    control,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting }
  } = useForm<CreateKeycloakUserInput>({
    resolver: joiResolver(createKeycloakUserSchema),
    defaultValues: {
      email: "",
      firstName: "",
      lastName: "",
      temporaryPassword: "",
      assignUserManagerRole: false,
      sendUpdatePasswordEmail: true
    }
  });

  useEffect(() => {
    if (open) reset();
  }, [open, reset]);

  const onSubmit = async (values: CreateKeycloakUserInput) => {
    await keycloakAdminApi.createUser(values);
    notify("Usuario creado en isolated/managers.", "success");
    onCreated();
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>Nuevo usuario de la gestora</DialogTitle>
      <form onSubmit={(e) => void handleSubmit(onSubmit)(e)} noValidate>
        <DialogContent dividers>
          <Stack spacing={2}>
            <Controller
              name="email"
              control={control}
              render={({ field }) => (
                <TextField
                  {...field}
                  label="Correo electrónico"
                  required
                  fullWidth
                  error={Boolean(errors.email)}
                  helperText={errors.email?.message}
                />
              )}
            />
            <Stack direction="row" spacing={2}>
              <Controller
                name="firstName"
                control={control}
                render={({ field }) => (
                  <TextField
                    {...field}
                    label="Nombre"
                    required
                    fullWidth
                    error={Boolean(errors.firstName)}
                    helperText={errors.firstName?.message}
                  />
                )}
              />
              <Controller
                name="lastName"
                control={control}
                render={({ field }) => (
                  <TextField
                    {...field}
                    label="Apellido"
                    required
                    fullWidth
                    error={Boolean(errors.lastName)}
                    helperText={errors.lastName?.message}
                  />
                )}
              />
            </Stack>
            <Controller
              name="temporaryPassword"
              control={control}
              render={({ field }) => (
                <TextField
                  {...field}
                  type="password"
                  label="Contraseña temporal (opcional)"
                  fullWidth
                  error={Boolean(errors.temporaryPassword)}
                  helperText={
                    errors.temporaryPassword?.message ||
                    "Déjalo vacío si el usuario definirá su clave por correo."
                  }
                />
              )}
            />
            <Controller
              name="assignUserManagerRole"
              control={control}
              render={({ field }) => (
                <FormControlLabel
                  control={<Checkbox checked={Boolean(field.value)} onChange={field.onChange} />}
                  label="Asignar rol user-manager (permite administrar usuarios desde el Launcher)"
                />
              )}
            />
            <Controller
              name="sendUpdatePasswordEmail"
              control={control}
              render={({ field }) => (
                <FormControlLabel
                  control={<Checkbox checked={Boolean(field.value)} onChange={field.onChange} />}
                  label="Enviar correo de invitación / UPDATE_PASSWORD (vía Resend SMTP)"
                />
              )}
            />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={onClose}>Cancelar</Button>
          <Button type="submit" variant="contained" disabled={isSubmitting}>
            Crear usuario
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}
