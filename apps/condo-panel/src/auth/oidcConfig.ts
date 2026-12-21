import { UserManager, WebStorageStateStore, type UserManagerSettings } from "oidc-client-ts";

const authority =
  import.meta.env.VITE_KEYCLOAK_AUTHORITY || "http://isolated.localhost:8081/realms/managers";
const clientId = import.meta.env.VITE_KEYCLOAK_CLIENT_ID || "web-app-client";

export const panelBaseUrl = (
  import.meta.env.VITE_PANEL_BASE_URL || window.location.origin
).replace(/\/$/, "");

export const defaultLauncherUrl = (
  import.meta.env.VITE_LAUNCHER_BASE_URL || "http://localhost:3001"
).replace(/\/$/, "");

export const oidcSettings: UserManagerSettings = {
  authority,
  client_id: clientId,
  redirect_uri: `${panelBaseUrl}/callback`,
  post_logout_redirect_uri: `${panelBaseUrl}/`,
  response_type: "code",
  scope: "openid profile email",
  automaticSilentRenew: true,
  loadUserInfo: true,
  userStore: new WebStorageStateStore({ store: window.sessionStorage })
};

export const userManager = new UserManager(oidcSettings);
