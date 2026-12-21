import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode
} from "react";
import { ApiClientError, setResolvedErpApiBase } from "../api/httpClient";
import { managersApi } from "../api/managersApi";
import { useAuth } from "../auth/AuthContext";
import type { ResolvedCondominiumResponse } from "../types/condo";
import { buildDiscoveryCacheKey, isValidApiBaseUrl } from "../utils/formatters";

const fallbackApiBase = (import.meta.env.VITE_ERP_API_URL || "http://localhost:9081").replace(
  /\/$/,
  ""
);
const allowLocalFallback = import.meta.env.VITE_ALLOW_LOCAL_FALLBACK === "true";

interface CondoDiscoveryContextValue {
  condominium: ResolvedCondominiumResponse | null;
  apiBaseUrl: string | null;
  isLocalFallback: boolean;
  isLoading: boolean;
  error: ApiClientError | null;
  refresh: () => Promise<void>;
}

const CondoDiscoveryContext = createContext<CondoDiscoveryContextValue | null>(null);

function readCachedDiscovery(cacheKey: string): ResolvedCondominiumResponse | null {
  try {
    const raw = window.sessionStorage.getItem(cacheKey);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as ResolvedCondominiumResponse;
    if (parsed && isValidApiBaseUrl(parsed.api_base) && parsed.site) {
      return parsed;
    }
  } catch {
    // ignore storage errors
  }
  return null;
}

function writeCachedDiscovery(cacheKey: string, data: ResolvedCondominiumResponse): void {
  try {
    window.sessionStorage.setItem(cacheKey, JSON.stringify(data));
  } catch {
    // ignore storage errors
  }
}

export function CondoDiscoveryProvider({ children }: { children: ReactNode }) {
  const { isAuthenticated, user } = useAuth();
  const [condominium, setCondominium] = useState<ResolvedCondominiumResponse | null>(null);
  const [apiBaseUrl, setApiBaseUrl] = useState<string | null>(null);
  const [isLocalFallback, setIsLocalFallback] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<ApiClientError | null>(null);

  const host = window.location.host.toLowerCase();
  const userSub = user?.profile.sub || "anon";
  const cacheKey = buildDiscoveryCacheKey(host, userSub);

  const resolve = useCallback(
    async (bypassCache = false) => {
      if (!isAuthenticated) {
        setCondominium(null);
        setApiBaseUrl(null);
        setIsLocalFallback(false);
        setError(null);
        setIsLoading(false);
        return;
      }

      if (!bypassCache) {
        const cached = readCachedDiscovery(cacheKey);
        if (cached) {
          setResolvedErpApiBase(cached.api_base);
          setCondominium(cached);
          setApiBaseUrl(cached.api_base);
          setIsLocalFallback(false);
          setError(null);
          setIsLoading(false);
          return;
        }
      }

      setIsLoading(true);
      setError(null);
      try {
        const resolved = await managersApi.resolveCondominiumByHost(host);
        if (!isValidApiBaseUrl(resolved.api_base)) {
          throw new ApiClientError({
            status: 502,
            code: "INVALID_API_BASE",
            message: "La URL de API devuelta por el Sistema Central no es válida."
          });
        }
        writeCachedDiscovery(cacheKey, resolved);
        setResolvedErpApiBase(resolved.api_base);
        setCondominium(resolved);
        setApiBaseUrl(resolved.api_base);
        setIsLocalFallback(false);
      } catch (err: unknown) {
        const apiErr =
          err instanceof ApiClientError
            ? err
            : new ApiClientError({
                status: 0,
                code: "UNKNOWN_DISCOVERY_ERROR",
                message:
                  err instanceof Error
                    ? err.message
                    : "No se pudo resolver la configuración del condominio."
              });

        // Solo usar fallback local en desarrollo cuando Central no está levantado (status 0)
        if (allowLocalFallback && apiErr.status === 0 && isValidApiBaseUrl(fallbackApiBase)) {
          setResolvedErpApiBase(fallbackApiBase);
          setCondominium(null);
          setApiBaseUrl(fallbackApiBase);
          setIsLocalFallback(true);
          setError(null);
        } else {
          setCondominium(null);
          setApiBaseUrl(null);
          setIsLocalFallback(false);
          setError(apiErr);
        }
      } finally {
        setIsLoading(false);
      }
    },
    [cacheKey, host, isAuthenticated]
  );

  useEffect(() => {
    void resolve(false);
  }, [resolve]);

  const refresh = useCallback(async () => {
    await resolve(true);
  }, [resolve]);

  const value = useMemo<CondoDiscoveryContextValue>(
    () => ({
      condominium,
      apiBaseUrl,
      isLocalFallback,
      isLoading,
      error,
      refresh
    }),
    [condominium, apiBaseUrl, isLocalFallback, isLoading, error, refresh]
  );

  return (
    <CondoDiscoveryContext.Provider value={value}>{children}</CondoDiscoveryContext.Provider>
  );
}

export function useCondoDiscovery(): CondoDiscoveryContextValue {
  const ctx = useContext(CondoDiscoveryContext);
  if (!ctx) {
    throw new Error("useCondoDiscovery debe usarse dentro de CondoDiscoveryProvider.");
  }
  return ctx;
}
