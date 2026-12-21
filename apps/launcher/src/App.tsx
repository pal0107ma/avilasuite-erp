import { useEffect, useRef, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Alert, Box, Button, CircularProgress, Stack, Typography } from "@mui/material";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import { CallbackPage } from "./auth/CallbackPage";
import { Layout } from "./components/Layout";
import { NotificationProvider } from "./components/NotificationContext";
import { TenantProvider } from "./context/TenantContext";
import { CondominiumsPage } from "./pages/CondominiumsPage";
import { UsersPage } from "./pages/UsersPage";

function AutoLoginRedirect() {
  const { login } = useAuth();
  const location = useLocation();
  const triggeredRef = useRef(false);
  const [error, setError] = useState<string | null>(null);

  const returnTo = `${location.pathname}${location.search}`;

  useEffect(() => {
    if (triggeredRef.current) return;
    triggeredRef.current = true;
    void login(returnTo).catch((err: unknown) => {
      setError(
        err instanceof Error ? err.message : "No se pudo redirigir al inicio de sesión de Keycloak."
      );
    });
  }, [login, returnTo]);

  if (error) {
    return (
      <Box sx={{ minHeight: "100vh", display: "grid", placeItems: "center", p: 3 }}>
        <Stack spacing={2} sx={{ maxWidth: 420 }}>
          <Alert severity="error">{error}</Alert>
          <Button
            variant="contained"
            onClick={() => {
              setError(null);
              void login(returnTo).catch((err: unknown) => {
                setError(
                  err instanceof Error
                    ? err.message
                    : "No se pudo redirigir al inicio de sesión de Keycloak."
                );
              });
            }}
          >
            Reintentar inicio de sesión
          </Button>
        </Stack>
      </Box>
    );
  }

  return (
    <Box sx={{ minHeight: "100vh", display: "grid", placeItems: "center", p: 3 }}>
      <Stack spacing={2} alignItems="center">
        <CircularProgress />
        <Typography variant="body2" color="text.secondary">
          Redirigiendo al inicio de sesión...
        </Typography>
      </Stack>
    </Box>
  );
}

function ProtectedRoutes() {
  const { isLoading, isLoggingOut, isAuthenticated } = useAuth();

  if (isLoading || isLoggingOut) {
    return (
      <Box sx={{ minHeight: "100vh", display: "grid", placeItems: "center", p: 3 }}>
        <Stack spacing={2} alignItems="center">
          <CircularProgress />
          {isLoggingOut && (
            <Typography variant="body2" color="text.secondary">
              Cerrando sesión...
            </Typography>
          )}
        </Stack>
      </Box>
    );
  }

  if (!isAuthenticated) {
    return <AutoLoginRedirect />;
  }

  return (
    <TenantProvider>
      <Layout>
        <Routes>
          <Route path="/" element={<Navigate to="/condominiums" replace />} />
          <Route path="/condominiums" element={<CondominiumsPage />} />
          <Route path="/users" element={<UsersPage />} />
          <Route path="*" element={<Navigate to="/condominiums" replace />} />
        </Routes>
      </Layout>
    </TenantProvider>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <NotificationProvider>
        <AuthProvider>
          <Routes>
            <Route path="/callback" element={<CallbackPage />} />
            <Route path="/*" element={<ProtectedRoutes />} />
          </Routes>
        </AuthProvider>
      </NotificationProvider>
    </BrowserRouter>
  );
}
