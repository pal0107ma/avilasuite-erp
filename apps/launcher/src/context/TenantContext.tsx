import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode
} from "react";
import { ApiClientError } from "../api/httpClient";
import { managersApi } from "../api/managersApi";
import type { ManagerProfileResponse } from "../types/launcher";

export interface TenantContextValue {
  tenant: ManagerProfileResponse | null;
  tenantError: ApiClientError | null;
  isLoading: boolean;
  refresh: () => Promise<void>;
}

const TenantContext = createContext<TenantContextValue | null>(null);

export function TenantProvider({ children }: { children: ReactNode }) {
  const [tenant, setTenant] = useState<ManagerProfileResponse | null>(null);
  const [tenantError, setTenantError] = useState<ApiClientError | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const refresh = useCallback(async () => {
    setIsLoading(true);
    setTenantError(null);
    try {
      const profile = await managersApi.getMe({ suppressGlobalError: true });
      setTenant(profile);
    } catch (err: unknown) {
      setTenant(null);
      if (err instanceof ApiClientError) {
        setTenantError(err);
      } else {
        setTenantError(
          new ApiClientError({
            status: 0,
            code: "UNKNOWN_ERROR",
            message:
              err instanceof Error
                ? err.message
                : "No se pudo consultar la información de la compañía gestora."
          })
        );
      }
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const value = useMemo<TenantContextValue>(
    () => ({
      tenant,
      tenantError,
      isLoading,
      refresh
    }),
    [tenant, tenantError, isLoading, refresh]
  );

  return <TenantContext.Provider value={value}>{children}</TenantContext.Provider>;
}

export function useTenant(): TenantContextValue {
  const ctx = useContext(TenantContext);
  if (!ctx) {
    throw new Error("useTenant debe usarse dentro de TenantProvider.");
  }
  return ctx;
}
