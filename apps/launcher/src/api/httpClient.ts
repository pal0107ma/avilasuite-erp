import axios, {
  AxiosError,
  type AxiosInstance,
  type InternalAxiosRequestConfig
} from "axios";
import type { ApiErrorResponse } from "../types/launcher";
import {
  getBearerToken,
  notifyApiError,
  notifyAuthExpired,
  renewBearerTokenOnce,
  type NormalizedApiError
} from "./authBridge";

declare module "axios" {
  export interface AxiosRequestConfig {
    _retried?: boolean;
    suppressGlobalError?: boolean;
  }
}

export class ApiClientError extends Error implements NormalizedApiError {
  public readonly status: number;
  public readonly code: string;
  public readonly details?: Array<{ field: string; message: string }>;

  constructor(err: NormalizedApiError) {
    super(err.message);
    this.name = "ApiClientError";
    this.status = err.status;
    this.code = err.code;
    this.details = err.details;
  }
}

function normalizeAxiosError(error: AxiosError<Partial<ApiErrorResponse>>): NormalizedApiError {
  if (!error.response) {
    return {
      status: 0,
      code: "NETWORK_ERROR",
      message: "No se pudo conectar con el servidor. Verifica tu conexión o el estado del gateway."
    };
  }

  const { status, data } = error.response;
  const fallbackMessages: Record<number, string> = {
    400: "Los datos enviados contienen errores de validación.",
    401: "Tu sesión ha expirado o no es válida.",
    403: "No tienes permisos para realizar esta acción.",
    404: "El recurso solicitado no fue encontrado.",
    409: "Conflicto: ya existe un registro con los mismos datos únicos.",
    500: "Error interno del servidor."
  };

  const kcErrorMessage =
    typeof (data as Record<string, unknown> | undefined)?.errorMessage === "string"
      ? String((data as Record<string, unknown>).errorMessage)
      : undefined;

  return {
    status,
    code: data?.code || `HTTP_${status}`,
    message: data?.message || kcErrorMessage || fallbackMessages[status] || `Error HTTP ${status}.`,
    details: data?.details
  };
}

export function createAuthenticatedClient(baseURL: string): AxiosInstance {
  const client = axios.create({
    baseURL: baseURL.replace(/\/$/, ""),
    timeout: 15000,
    headers: {
      "Content-Type": "application/json"
    }
  });

  client.interceptors.request.use(async (config: InternalAxiosRequestConfig) => {
    const token = await getBearerToken();
    if (token) {
      config.headers = config.headers ?? {};
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  });

  client.interceptors.response.use(
    (response) => response,
    async (error: AxiosError<Partial<ApiErrorResponse>>) => {
      const originalConfig = error.config;

      if (error.response?.status === 401 && originalConfig && !originalConfig._retried) {
        originalConfig._retried = true;
        const refreshedToken = await renewBearerTokenOnce();
        if (refreshedToken) {
          originalConfig.headers = originalConfig.headers ?? {};
          originalConfig.headers.Authorization = `Bearer ${refreshedToken}`;
          return client.request(originalConfig);
        }
        notifyAuthExpired();
      }

      const normalized = normalizeAxiosError(error);
      if (!originalConfig?.suppressGlobalError) {
        notifyApiError(normalized);
      }

      return Promise.reject(new ApiClientError(normalized));
    }
  );

  return client;
}
