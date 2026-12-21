export type DomainStatus = "active" | "suspended" | "inactive";
export type CondominiumStatus = "provisioning" | "active" | "suspended" | "inactive";

export interface ManagerCondominiumItem {
  id: string;
  domain_id: string;
  name: string;
  rif: string;
  location: string;
  site: string;
  panel_url: string;
  status: CondominiumStatus;
}

export interface ManagerCondominiumsResponse {
  domain_id: string;
  legal_name: string;
  launcher_url: string;
  items: ManagerCondominiumItem[];
}

export interface ManagerProfileResponse {
  domain_id: string;
  legal_name: string;
  technical_name: string;
  launcher_url: string;
  status: DomainStatus;
  user: {
    sub?: string;
    email?: string;
    preferred_username?: string;
  };
}

export interface ApiErrorResponse {
  error: string;
  code: string;
  message: string;
  details?: Array<{ field: string; message: string }>;
}

export interface CreateKeycloakUserInput {
  email: string;
  firstName: string;
  lastName: string;
  temporaryPassword?: string;
  assignUserManagerRole?: boolean;
  sendUpdatePasswordEmail?: boolean;
}
