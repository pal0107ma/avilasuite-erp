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
import type { AiStatusResponse, SessionContextResponse } from "../types/condo";

interface CondoContextValue {
  context: SessionContextResponse | null;
  aiStatus: AiStatusResponse | null;
  isLoading: boolean;
  error: ApiClientError | null;
  dataRefreshTick: number;
  refresh: () => Promise<void>;
  refreshAiStatus: () => Promise<void>;
  notifyDataChanged: () => void;
}

const CondoContext = createContext<CondoContextValue | null>(null);

export function CondoProvider({ children }: { children: ReactNode }) {
  const { isAuthenticated } = useAuth();
  const [context, setContext] = useState<SessionContextResponse | null>(null);
  const [aiStatus, setAiStatus] = useState<AiStatusResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<ApiClientError | null>(null);
  const [dataRefreshTick, setDataRefreshTick] = useState(0);

  const refresh = useCallback(async () => {
    if (!isAuthenticated) {
      setContext(null);
      setAiStatus(null);
      setError(null);
      return;
    }
    setIsLoading(true);
    setError(null);
    try {
      const data = await condoApi.getSessionContext({ suppressGlobalError: true });
      setContext(data);
      if (data.ai_status) {
        setAiStatus(data.ai_status);
      }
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

  const refreshAiStatus = useCallback(async () => {
    if (!isAuthenticated) return;
    try {
      const st = await condoApi.getAiStatus();
      setAiStatus(st);
    } catch {
      // Silencioso para no interrumpir la navegación si falla el refresh de cuota
    }
  }, [isAuthenticated]);

  const notifyDataChanged = useCallback(() => {
    setDataRefreshTick((prev) => prev + 1);
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const value = useMemo(
    () => ({
      context,
      aiStatus,
      isLoading,
      error,
      dataRefreshTick,
      refresh,
      refreshAiStatus,
      notifyDataChanged
    }),
    [context, aiStatus, isLoading, error, dataRefreshTick, refresh, refreshAiStatus, notifyDataChanged]
  );

  return <CondoContext.Provider value={value}>{children}</CondoContext.Provider>;
}

export function useCondo(): CondoContextValue {
  const ctx = useContext(CondoContext);
  if (!ctx) throw new Error("useCondo debe usarse dentro de CondoProvider.");
  return ctx;
}
