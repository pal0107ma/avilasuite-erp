import axios, { AxiosError, type InternalAxiosRequestConfig } from "axios";
import type { ResolvedCondominiumResponse } from "../types/condo";
import {
  getBearerToken,
  notifyAuthExpired,
  renewBearerTokenOnce
} from "./authBridge";
import { ApiClientError } from "./httpClient";

const managersBaseUrl = (
  import.meta.env.VITE_MANAGERS_API_URL || "http://localhost:9080/v1/managers"
).replace(/\/$/, "");

const managersHttp = axios.create({
  baseURL: managersBaseUrl,
  timeout: 12000,
  headers: {
    "Content-Type": "application/json"
  }
});

managersHttp.interceptors.request.use(async (config: InternalAxiosRequestConfig) => {
  const token = await getBearerToken();
  if (token) {
    config.headers = config.headers ?? {};
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

managersHttp.interceptors.response.use(
  (resp) => resp,
  async (error: AxiosError<{ code?: string; message?: string }>) => {
    const original = error.config;
    if (error.response?.status === 401 && original && !original._retried) {
      original._retried = true;
      const refreshed = await renewBearerTokenOnce();
      if (refreshed) {
        original.headers = original.headers ?? {};
        original.headers.Authorization = `Bearer ${refreshed}`;
        return managersHttp.request(original);
      }
      notifyAuthExpired();
    }

    if (!error.response) {
      return Promise.reject(
        new ApiClientError({
          status: 0,
          code: "CENTRAL_NETWORK_ERROR",
          message: "No se pudo contactar al Sistema Central para resolver el condominio."
        })
      );
    }

    return Promise.reject(
      new ApiClientError({
        status: error.response.status,
        code: error.response.data?.code || `HTTP_${error.response.status}`,
        message:
          error.response.data?.message ||
          `Error HTTP ${error.response.status} al consultar el Sistema Central.`
      })
    );
  }
);

export const managersApi = {
  async resolveCondominiumByHost(host: string): Promise<ResolvedCondominiumResponse> {
    const encoded = encodeURIComponent(host.trim().toLowerCase());
    const { data } = await managersHttp.get<ResolvedCondominiumResponse>(
      `/condominiums/resolve/${encoded}`
    );
    return data;
  }
};
