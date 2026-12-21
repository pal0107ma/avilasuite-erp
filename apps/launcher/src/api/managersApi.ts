import type { ManagerCondominiumsResponse, ManagerProfileResponse } from "../types/launcher";
import { createAuthenticatedClient } from "./httpClient";

const managersApiUrl =
  import.meta.env.VITE_MANAGERS_API_URL || "http://localhost:9080/v1/managers";

export const managersHttp = createAuthenticatedClient(managersApiUrl);

export const managersApi = {
  async getMe(options?: { suppressGlobalError?: boolean }): Promise<ManagerProfileResponse> {
    const { data } = await managersHttp.get<ManagerProfileResponse>("/me", {
      suppressGlobalError: options?.suppressGlobalError
    });
    return data;
  },

  async listCondominiums(options?: {
    suppressGlobalError?: boolean;
  }): Promise<ManagerCondominiumsResponse> {
    const { data } = await managersHttp.get<ManagerCondominiumsResponse>("/condominiums", {
      suppressGlobalError: options?.suppressGlobalError
    });
    return data;
  }
};
