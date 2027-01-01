import axios, {
  AxiosError,
  type AxiosInstance,
  type InternalAxiosRequestConfig
} from "axios";
import { extractFrappeErrorMessage } from "../utils/formatters";
import {
  getBearerToken,
  notifyApiError,
  notifyAuthExpired,
  renewBearerTokenOnce,
  type NormalizedApiError
} from "./authBridge";

let resolvedErpApiBase = (import.meta.env.VITE_ERP_API_URL || "http://localhost:9081").replace(
  /\/$/,
  ""
);

export function setResolvedErpApiBase(url: string): void {
  const normalized = url.trim().replace(/\/$/, "");
  if (normalized && normalized !== resolvedErpApiBase) {
    resolvedErpApiBase = normalized;
    cachedClient = null;
    cachedBaseUrl = "";
  }
}

export function getResolvedErpApiBase(): string {
  return resolvedErpApiBase;
}

declare module "axios" {
  export interface AxiosRequestConfig {
    _retried?: boolean;
    suppressGlobalError?: boolean;
  }
}

export class ApiClientError extends Error implements NormalizedApiError {
  public readonly status: number;
  public readonly code: string;

  constructor(err: NormalizedApiError) {
    super(err.message);
    this.name = "ApiClientError";
    this.status = err.status;
    this.code = err.code;
  }
}

function normalizeAxiosError(error: AxiosError): NormalizedApiError {
  if (!error.response) {
    return {
      status: 0,
      code: "NETWORK_ERROR",
      message: "No se pudo conectar con APISIX ERP. Verifica tu conexión o el estado del gateway."
    };
  }

  const { status, data } = error.response;
  const fallbackMessages: Record<number, string> = {
    400: "Los datos enviados contienen errores de validación.",
    401: "Tu sesión ha expirado o el token JWT no es válido.",
    403: "No tienes permisos para realizar esta acción.",
    404: "El recurso o endpoint solicitado no existe.",
    417: "Error de validación de negocio en el condominio.",
    500: "Error interno del servidor ERP."
  };

  return {
    status,
    code: `HTTP_${status}`,
    message: extractFrappeErrorMessage(
      data,
      fallbackMessages[status] || `Error HTTP ${status}.`
    )
  };
}

let cachedClient: AxiosInstance | null = null;
let cachedBaseUrl = "";

export function getErpClient(): AxiosInstance {
  const targetBase = `${resolvedErpApiBase}/v1/condo`;
  if (cachedClient && cachedBaseUrl === targetBase) {
    return cachedClient;
  }

  const client = axios.create({
    baseURL: targetBase,
    timeout: 20000,
    headers: {
      "Content-Type": "application/json"
    }
  });

  client.interceptors.request.use(async (config: InternalAxiosRequestConfig) => {
    const token = await getBearerToken();
    config.headers = config.headers ?? {};
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    if (config.data instanceof FormData) {
      delete config.headers["Content-Type"];
    }
    return config;
  });

  client.interceptors.response.use(
    (response) => response,
    async (error: AxiosError) => {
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

      if (error.response?.data instanceof Blob && error.response.data.type.includes("json")) {
        try {
          const text = await error.response.data.text();
          error.response.data = JSON.parse(text);
        } catch {
          // Mantener el Blob original si no es JSON válido
        }
      }

      const normalized = normalizeAxiosError(error);
      if (!originalConfig?.suppressGlobalError) {
        notifyApiError(normalized);
      }
      return Promise.reject(new ApiClientError(normalized));
    }
  );

  cachedClient = client;
  cachedBaseUrl = targetBase;
  return client;
}
