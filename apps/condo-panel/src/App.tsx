import { useEffect, useRef } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import {
  Alert,
  AlertTitle,
  Box,
  Button,
  CircularProgress,
  CssBaseline,
  Stack,
  ThemeProvider,
  Typography
} from "@mui/material";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import { CallbackPage } from "./auth/CallbackPage";
import { Layout } from "./components/Layout";
import { NotificationProvider } from "./components/NotificationContext";
import { CondoProvider } from "./context/CondoContext";
import { CondoDiscoveryProvider, useCondoDiscovery } from "./context/CondoDiscoveryContext";
import { AccountingPage } from "./pages/AccountingPage";
import { CollectionsPage } from "./pages/CollectionsPage";
import { DashboardPage } from "./pages/DashboardPage";
import { OwnerDetailPage } from "./pages/OwnerDetailPage";
import { OwnersPage } from "./pages/OwnersPage";
import { PayrollPage } from "./pages/PayrollPage";
import { ReportsPage } from "./pages/ReportsPage";
import { SettlementsPage } from "./pages/SettlementsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { TreasuryPage } from "./pages/TreasuryPage";
import { UnitDetailPage } from "./pages/UnitDetailPage";
import { UnitsPage } from "./pages/UnitsPage";
import { avilaTheme } from "./theme";

function DiscoveredRoutes() {
  const { apiBaseUrl, isLoading, error, refresh } = useCondoDiscovery();
  const { launcherUrl, logout } = useAuth();

  if (isLoading) {
    return (
      <Box sx={{ minHeight: "100vh", display: "grid", placeItems: "center" }}>
        <Stack spacing={2} alignItems="center">
          <CircularProgress />
          <Typography color="text.secondary">Resolviendo condominio en el Sistema Central...</Typography>
        </Stack>
      </Box>
    );
  }

  if (error || !apiBaseUrl) {
    const isNotFound =
      error?.status === 404 ||
      error?.code === "CONDOMINIUM_NOT_FOUND" ||
      error?.code === "DOMAIN_NOT_REGISTERED";
    const isInactive =
      error?.status === 403 ||
      error?.code === "CONDOMINIUM_INACTIVE" ||
      error?.code === "DOMAIN_INACTIVE";

    return (
      <Box sx={{ minHeight: "100vh", display: "grid", placeItems: "center", p: 3 }}>
        <Stack spacing={2.5} sx={{ maxWidth: 520, width: "100%" }}>
          <Alert severity={isNotFound ? "warning" : "error"} variant="outlined">
            <AlertTitle>
              {isNotFound
                ? "Condominio no registrado"
                : isInactive
                  ? "Condominio o gestora inactiva"
                  : "No se pudo resolver el condominio"}
            </AlertTitle>
            {error?.message ||
              "Este panel no corresponde a un condominio activo autorizado para tu compañía gestora."}
          </Alert>
          <Stack direction="row" spacing={1.5}>
            <Button variant="contained" onClick={() => void refresh()}>
              Reintentar
            </Button>
            <Button variant="outlined" onClick={() => window.location.assign(launcherUrl)}>
              Volver al Launcher
            </Button>
            <Button variant="text" color="inherit" onClick={() => void logout()}>
              Cerrar sesión
            </Button>
          </Stack>
        </Stack>
      </Box>
    );
  }

  return (
    <CondoProvider>
      <Layout>
        <Routes>
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/units" element={<UnitsPage />} />
          <Route path="/units/:id" element={<UnitDetailPage />} />
          <Route path="/owners" element={<OwnersPage />} />
          <Route path="/owners/:id" element={<OwnerDetailPage />} />
          <Route path="/settlements" element={<SettlementsPage />} />
          <Route path="/collections" element={<CollectionsPage />} />
          <Route path="/treasury" element={<TreasuryPage />} />
          <Route path="/accounting" element={<AccountingPage />} />
          <Route path="/payroll" element={<PayrollPage />} />
          <Route path="/reports" element={<ReportsPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="*" element={<Navigate to="/dashboard" replace />} />
        </Routes>
      </Layout>
    </CondoProvider>
  );
}

function ProtectedRoutes() {
  const { isAuthenticated, isLoading, isLoggingOut, login } = useAuth();
  const location = useLocation();
  const loginTriggeredRef = useRef(false);

  useEffect(() => {
    if (!isLoading && !isAuthenticated && !isLoggingOut && !loginTriggeredRef.current) {
      loginTriggeredRef.current = true;
      void login(`${location.pathname}${location.search}`);
    }
  }, [isLoading, isAuthenticated, isLoggingOut, login, location.pathname, location.search]);

  if (isLoading || isLoggingOut || !isAuthenticated) {
    return (
      <Box sx={{ minHeight: "100vh", display: "grid", placeItems: "center" }}>
        <Stack spacing={2} alignItems="center">
          <CircularProgress />
          <Typography color="text.secondary">
            {isLoggingOut
              ? "Cerrando sesión..."
              : isLoading
                ? "Verificando sesión SSO..."
                : "Redirigiendo a ÁvilaSuite Condominios..."}
          </Typography>
        </Stack>
      </Box>
    );
  }

  return (
    <CondoDiscoveryProvider>
      <DiscoveredRoutes />
    </CondoDiscoveryProvider>
  );
}

export function App() {
  return (
    <ThemeProvider theme={avilaTheme}>
      <CssBaseline />
      <NotificationProvider>
        <AuthProvider>
          <BrowserRouter>
            <Routes>
              <Route path="/callback" element={<CallbackPage />} />
              <Route path="/*" element={<ProtectedRoutes />} />
            </Routes>
          </BrowserRouter>
        </AuthProvider>
      </NotificationProvider>
    </ThemeProvider>
  );
}
