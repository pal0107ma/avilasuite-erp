import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode
} from "react";
import { condoApi } from "../api/condoApi";
import { ApiClientError } from "../api/httpClient";
import { useAuth } from "../auth/AuthContext";
import type { SessionContextResponse } from "../types/condo";

interface CondoContextValue {
  context: SessionContextResponse | null;
  isLoading: boolean;
  error: ApiClientError | null;
  refresh: () => Promise<void>;
}

const CondoContext = createContext<CondoContextValue | null>(null);

export function CondoProvider({ children }: { children: ReactNode }) {
  const { isAuthenticated } = useAuth();
  const [context, setContext] = useState<SessionContextResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<ApiClientError | null>(null);

  const refresh = useCallback(async () => {
    if (!isAuthenticated) {
      setContext(null);
      setError(null);
      return;
    }
    setIsLoading(true);
    setError(null);
    try {
      const data = await condoApi.getSessionContext({ suppressGlobalError: true });
      setContext(data);
    } catch (err: unknown) {
      if (err instanceof ApiClientError) {
        setError(err);
      } else {
        setError(
          new ApiClientError({
            status: 0,
            code: "UNKNOWN_ERROR",
            message: err instanceof Error ? err.message : "No se pudo cargar el contexto del condominio."
          })
        );
      }
    } finally {
      setIsLoading(false);
    }
  }, [isAuthenticated]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const value = useMemo(
    () => ({ context, isLoading, error, refresh }),
    [context, isLoading, error, refresh]
  );

  return <CondoContext.Provider value={value}>{children}</CondoContext.Provider>;
}

export function useCondo(): CondoContextValue {
  const ctx = useContext(CondoContext);
  if (!ctx) throw new Error("useCondo debe usarse dentro de CondoProvider.");
  return ctx;
}
