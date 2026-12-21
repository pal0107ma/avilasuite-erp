import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  AlertTitle,
  Box,
  Button,
  Card,
  CardActions,
  CardContent,
  Chip,
  InputAdornment,
  Paper,
  Skeleton,
  Stack,
  TextField,
  Typography
} from "@mui/material";
import ApartmentIcon from "@mui/icons-material/Apartment";
import ArrowForwardIcon from "@mui/icons-material/ArrowForward";
import LocationOnOutlinedIcon from "@mui/icons-material/LocationOnOutlined";
import RefreshIcon from "@mui/icons-material/Refresh";
import SearchIcon from "@mui/icons-material/Search";
import { ApiClientError } from "../api/httpClient";
import { managersApi } from "../api/managersApi";
import { useNotify } from "../components/NotificationContext";
import { useTenant } from "../context/TenantContext";
import type { ManagerCondominiumItem } from "../types/launcher";
import { filterCondominiums, isSafePanelUrl } from "../utils/condominiumFilter";

export function CondominiumsPage() {
  const { tenant, tenantError, isLoading: tenantLoading, refresh: refreshTenant } = useTenant();
  const { notify } = useNotify();
  const [items, setItems] = useState<ManagerCondominiumItem[]>([]);
  const [legalName, setLegalName] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiClientError | null>(null);
  const [search, setSearch] = useState("");

  const loadCondominiums = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await managersApi.listCondominiums({ suppressGlobalError: true });
      setItems(response.items);
      setLegalName(response.legal_name);
    } catch (err: unknown) {
      setItems([]);
      if (err instanceof ApiClientError) {
        setError(err);
      } else {
        setError(
          new ApiClientError({
            status: 0,
            code: "UNKNOWN_ERROR",
            message:
              err instanceof Error
                ? err.message
                : "No se pudieron cargar los condominios de tu gestora."
          })
        );
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadCondominiums();
  }, [loadCondominiums]);

  const handleRefresh = async () => {
    await Promise.all([refreshTenant(), loadCondominiums()]);
  };

  const handleOpenPanel = (condo: ManagerCondominiumItem) => {
    if (!isSafePanelUrl(condo.panel_url)) {
      notify("La URL configurada para el panel de este condominio no es válida.", "error");
      return;
    }
    window.location.assign(condo.panel_url);
  };

  const filteredItems = useMemo(() => filterCondominiums(items, search), [items, search]);

  const activeError = error ?? tenantError;
  const isDomainNotRegistered =
    activeError?.status === 404 || activeError?.code === "DOMAIN_NOT_REGISTERED";
  const isDomainInactive =
    activeError?.status === 403 ||
    activeError?.code === "DOMAIN_INACTIVE" ||
    (tenant !== null && tenant.status !== "active");

  const resolvedLegalName = tenant?.legal_name || legalName;
  const isBusy = loading || tenantLoading;

  return (
    <Stack spacing={3}>
      <Stack
        direction={{ xs: "column", sm: "row" }}
        justifyContent="space-between"
        alignItems={{ xs: "flex-start", sm: "center" }}
        spacing={2}
      >
        <Box>
          <Stack direction="row" spacing={1.5} alignItems="center" flexWrap="wrap">
            <Typography variant="h5" fontWeight={700}>
              Condominios
            </Typography>
            {!isBusy && !isDomainNotRegistered && !isDomainInactive && !activeError && (
              <Chip
                size="small"
                label={`${items.length} ${items.length === 1 ? "activo" : "activos"}`}
                color="primary"
                variant="outlined"
              />
            )}
          </Stack>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            {resolvedLegalName
              ? `Selecciona un condominio administrado por ${resolvedLegalName} para abrir su panel con tu sesión SSO.`
              : "Selecciona un condominio para abrir su panel administrativo con tu sesión SSO."}
          </Typography>
        </Box>

        <Button
          variant="outlined"
          startIcon={<RefreshIcon />}
          disabled={isBusy}
          onClick={() => void handleRefresh()}
        >
          Actualizar
        </Button>
      </Stack>

      {isDomainNotRegistered ? (
        <Alert
          severity="warning"
          variant="outlined"
          sx={{ bgcolor: "background.paper" }}
          action={
            <Button color="inherit" size="small" onClick={() => void handleRefresh()}>
              Reintentar
            </Button>
          }
        >
          <AlertTitle>Compañía gestora no registrada</AlertTitle>
          Este dominio de seguridad aún no está registrado en el Sistema Central de ÁvilaSuite.
          Contacta al administrador de la plataforma para completar el alta de la gestora y volver a
          intentar.
        </Alert>
      ) : isDomainInactive ? (
        <Alert
          severity="error"
          variant="outlined"
          sx={{ bgcolor: "background.paper" }}
          action={
            <Button color="inherit" size="small" onClick={() => void handleRefresh()}>
              Reintentar
            </Button>
          }
        >
          <AlertTitle>Cuenta de gestora suspendida o inactiva</AlertTitle>
          La compañía gestora{resolvedLegalName ? ` (${resolvedLegalName})` : ""} se encuentra
          actualmente suspendida o inactiva en ÁvilaSuite. Comunícate con el equipo de soporte para
          restablecer el acceso a los paneles.
        </Alert>
      ) : activeError ? (
        <Alert
          severity="error"
          variant="outlined"
          sx={{ bgcolor: "background.paper" }}
          action={
            <Button color="inherit" size="small" onClick={() => void handleRefresh()}>
              Reintentar
            </Button>
          }
        >
          <AlertTitle>No se pudieron cargar los condominios</AlertTitle>
          {activeError.message}
        </Alert>
      ) : (
        <>
          <Paper variant="outlined" sx={{ p: 2 }}>
            <TextField
              size="small"
              fullWidth
              placeholder="Buscar por nombre del condominio, RIF o ubicación..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              slotProps={{
                input: {
                  startAdornment: (
                    <InputAdornment position="start">
                      <SearchIcon fontSize="small" color="action" />
                    </InputAdornment>
                  )
                }
              }}
            />
          </Paper>

          {isBusy ? (
            <Box
              sx={{
                display: "grid",
                gridTemplateColumns: {
                  xs: "1fr",
                  sm: "repeat(2, minmax(0, 1fr))",
                  lg: "repeat(3, minmax(0, 1fr))"
                },
                gap: 2.5
              }}
            >
              {[1, 2, 3].map((idx) => (
                <Card key={idx} variant="outlined">
                  <CardContent>
                    <Skeleton variant="text" width="70%" height={30} />
                    <Skeleton variant="text" width="45%" sx={{ mt: 1 }} />
                    <Skeleton variant="text" width="85%" sx={{ mt: 0.5 }} />
                  </CardContent>
                  <CardActions sx={{ px: 2, pb: 2 }}>
                    <Skeleton variant="rounded" width="100%" height={36} />
                  </CardActions>
                </Card>
              ))}
            </Box>
          ) : items.length === 0 ? (
            <Paper variant="outlined" sx={{ p: 5, textAlign: "center" }}>
              <ApartmentIcon sx={{ fontSize: 44, color: "text.secondary", opacity: 0.6, mb: 1 }} />
              <Typography variant="h6" fontWeight={600}>
                Sin condominios activos todavía
              </Typography>
              <Typography variant="body2" color="text.secondary" sx={{ mt: 0.75, maxWidth: 460, mx: "auto" }}>
                Tu compañía gestora aún no tiene condominios en estado activo registrados en el
                Sistema Central. Cuando se habilite el primer condominio aparecerá aquí
                automáticamente.
              </Typography>
            </Paper>
          ) : filteredItems.length === 0 ? (
            <Paper variant="outlined" sx={{ p: 4, textAlign: "center" }}>
              <Typography variant="subtitle1" fontWeight={600}>
                No hay coincidencias para &ldquo;{search}&rdquo;
              </Typography>
              <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
                Intenta con otro nombre, RIF o ubicación.
              </Typography>
              <Button size="small" sx={{ mt: 1.5 }} onClick={() => setSearch("")}>
                Limpiar búsqueda
              </Button>
            </Paper>
          ) : (
            <Box
              sx={{
                display: "grid",
                gridTemplateColumns: {
                  xs: "1fr",
                  sm: "repeat(2, minmax(0, 1fr))",
                  lg: "repeat(3, minmax(0, 1fr))"
                },
                gap: 2.5
              }}
            >
              {filteredItems.map((condo) => (
                <Card
                  key={condo.id}
                  variant="outlined"
                  sx={{
                    display: "flex",
                    flexDirection: "column",
                    borderColor: "#E1E8EC",
                    transition: "border-color 0.15s ease, box-shadow 0.15s ease",
                    "&:hover": {
                      borderColor: "primary.light",
                      boxShadow: "0 4px 16px rgba(24, 42, 51, 0.08)"
                    }
                  }}
                >
                  <CardContent sx={{ flexGrow: 1, pb: 1.5 }}>
                    <Stack
                      direction="row"
                      justifyContent="space-between"
                      alignItems="flex-start"
                      spacing={1.5}
                    >
                      <Typography variant="h6" fontWeight={600} sx={{ lineHeight: 1.3 }}>
                        {condo.name}
                      </Typography>
                      <Chip
                        size="small"
                        label="Activo"
                        color="success"
                        variant="outlined"
                        sx={{ flexShrink: 0 }}
                      />
                    </Stack>

                    <Stack spacing={0.75} sx={{ mt: 1.75 }}>
                      <Typography
                        variant="body2"
                        color="text.secondary"
                        sx={{ fontFamily: "monospace", fontWeight: 500 }}
                      >
                        RIF: {condo.rif}
                      </Typography>
                      <Stack direction="row" spacing={0.75} alignItems="center">
                        <LocationOnOutlinedIcon
                          fontSize="small"
                          sx={{ color: "text.secondary", fontSize: 17 }}
                        />
                        <Typography variant="body2" color="text.secondary">
                          {condo.location}
                        </Typography>
                      </Stack>
                    </Stack>
                  </CardContent>

                  <CardActions sx={{ px: 2, pb: 2, pt: 0.5 }}>
                    <Button
                      fullWidth
                      variant="contained"
                      endIcon={<ArrowForwardIcon />}
                      onClick={() => handleOpenPanel(condo)}
                    >
                      Abrir panel
                    </Button>
                  </CardActions>
                </Card>
              ))}
            </Box>
          )}
        </>
      )}
    </Stack>
  );
}
