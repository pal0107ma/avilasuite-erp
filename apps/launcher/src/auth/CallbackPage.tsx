import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import type { User } from "oidc-client-ts";
import { Alert, Box, Button, CircularProgress, Stack, Typography } from "@mui/material";
import { sanitizeReturnTo } from "../utils/condominiumFilter";
import { userManager } from "./oidcConfig";

// Deduplicates OIDC code exchange across React 18 StrictMode double-invocation in dev mode.
// Sending the same authorization code twice triggers Keycloak's replay protection and revokes the session.
const pendingCallbacks = new Map<string, Promise<User>>();

function runCallbackOnce(callbackKey: string): Promise<User> {
  const existing = pendingCallbacks.get(callbackKey);
  if (existing) return existing;

  const promise = userManager.signinRedirectCallback().finally(() => {
    window.setTimeout(() => {
      pendingCallbacks.delete(callbackKey);
    }, 5000);
  });
  pendingCallbacks.set(callbackKey, promise);
  return promise;
}

export function CallbackPage() {
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let mounted = true;
    const callbackKey = `${window.location.pathname}${window.location.search}`;

    runCallbackOnce(callbackKey)
      .then((user) => {
        if (!mounted) return;
        const state = user.state as { returnTo?: string } | null | undefined;
        navigate(sanitizeReturnTo(state?.returnTo), { replace: true });
      })
      .catch((err: unknown) => {
        if (mounted) {
          setError(err instanceof Error ? err.message : "No se pudo completar el inicio de sesión.");
        }
      });

    return () => {
      mounted = false;
    };
  }, [navigate]);

  if (error) {
    return (
      <Box sx={{ minHeight: "100vh", display: "grid", placeItems: "center", p: 3 }}>
        <Stack spacing={2} sx={{ maxWidth: 420 }}>
          <Alert severity="error">{error}</Alert>
          <Button variant="contained" onClick={() => void userManager.signinRedirect()}>
            Reintentar inicio de sesión
          </Button>
        </Stack>
      </Box>
    );
  }

  return (
    <Box sx={{ minHeight: "100vh", display: "grid", placeItems: "center" }}>
      <Stack spacing={2} alignItems="center">
        <CircularProgress />
        <Typography color="text.secondary">Completando autenticación...</Typography>
      </Stack>
    </Box>
  );
}
