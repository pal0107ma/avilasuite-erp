import type { CreateKeycloakUserInput } from "../types/launcher";
import { createAuthenticatedClient } from "./httpClient";

const keycloakAdminUrl =
  import.meta.env.VITE_KEYCLOAK_ADMIN_API_URL ||
  "http://isolated.localhost:8081/admin/realms/managers";

export const keycloakAdminHttp = createAuthenticatedClient(keycloakAdminUrl);

export interface KeycloakUserDTO {
  id: string;
  username: string;
  email?: string;
  firstName?: string;
  lastName?: string;
  enabled: boolean;
  emailVerified?: boolean;
  createdTimestamp?: number;
}

export interface KeycloakRoleDTO {
  id: string;
  name: string;
  description?: string;
}

export const keycloakAdminApi = {
  async listUsers(search?: string): Promise<KeycloakUserDTO[]> {
    const { data } = await keycloakAdminHttp.get<KeycloakUserDTO[]>("/users", {
      params: { max: 100, ...(search?.trim() ? { search: search.trim() } : {}) }
    });
    return data;
  },

  async getRealmRole(roleName: string): Promise<KeycloakRoleDTO> {
    const { data } = await keycloakAdminHttp.get<KeycloakRoleDTO>(`/roles/${roleName}`);
    return data;
  },

  async getUserRealmRoles(userId: string): Promise<KeycloakRoleDTO[]> {
    const { data } = await keycloakAdminHttp.get<KeycloakRoleDTO[]>(
      `/users/${userId}/role-mappings/realm`
    );
    return data;
  },

  async assignRealmRole(userId: string, role: KeycloakRoleDTO): Promise<void> {
    await keycloakAdminHttp.post(`/users/${userId}/role-mappings/realm`, [role]);
  },

  async revokeRealmRole(userId: string, role: KeycloakRoleDTO): Promise<void> {
    await keycloakAdminHttp.delete(`/users/${userId}/role-mappings/realm`, {
      data: [role]
    });
  },

  async setUserEnabled(user: KeycloakUserDTO, enabled: boolean): Promise<void> {
    await keycloakAdminHttp.put(`/users/${user.id}`, {
      ...user,
      enabled
    });
  },

  async sendUpdatePasswordEmail(userId: string): Promise<void> {
    await keycloakAdminHttp.put(`/users/${userId}/execute-actions-email`, ["UPDATE_PASSWORD"]);
  },

  async deleteUser(userId: string): Promise<void> {
    await keycloakAdminHttp.delete(`/users/${userId}`);
  },

  async createUser(input: CreateKeycloakUserInput): Promise<KeycloakUserDTO> {
    const body: Record<string, unknown> = {
      username: input.email.trim().toLowerCase(),
      email: input.email.trim().toLowerCase(),
      firstName: input.firstName.trim(),
      lastName: input.lastName.trim(),
      enabled: true,
      emailVerified: true
    };

    if (input.temporaryPassword) {
      body.credentials = [
        {
          type: "password",
          value: input.temporaryPassword,
          temporary: true
        }
      ];
    }

    await keycloakAdminHttp.post("/users", body);

    const matches = await keycloakAdminHttp.get<KeycloakUserDTO[]>("/users", {
      params: { username: input.email.trim().toLowerCase(), exact: true }
    });
    const created = matches.data[0];
    if (!created) {
      throw new Error("El usuario fue creado pero no se pudo recuperar su ID.");
    }

    if (input.assignUserManagerRole) {
      const role = await this.getRealmRole("user-manager");
      await this.assignRealmRole(created.id, role);
    }

    if (input.sendUpdatePasswordEmail) {
      await keycloakAdminHttp.put(
        `/users/${created.id}/execute-actions-email`,
        ["UPDATE_PASSWORD"],
        { suppressGlobalError: true }
      );
    }

    return created;
  }
};
