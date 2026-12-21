import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode
} from "react";
import type { User } from "oidc-client-ts";
import { registerAuthBridge } from "../api/authBridge";
import { sanitizeReturnTo } from "../utils/condominiumFilter";
import { launcherBaseUrl, userManager } from "./oidcConfig";

interface DecodedJwtRoles {
  realm_access?: { roles?: string[] };
  resource_access?: Record<string, { roles?: string[] }>;
}

function decodeJwtPayload(token: string | undefined): DecodedJwtRoles | null {
  if (!token) return null;
  try {
    const part = token.split(".")[1];
    if (!part) return null;
    const base64 = part.replace(/-/g, "+").replace(/_/g, "/");
    const padded = base64 + "=".repeat((4 - (base64.length % 4)) % 4);
    return JSON.parse(atob(padded)) as DecodedJwtRoles;
  } catch {
    return null;
  }
}

export interface AuthContextValue {
  user: User | null;
  isLoading: boolean;
  isLoggingOut: boolean;
  isAuthenticated: boolean;
  hasUserManagerRole: boolean;
  launcherUrl: string;
  login: (returnTo?: string) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoggingOut, setIsLoggingOut] = useState(false);

  const login = useCallback(async (returnTo?: string) => {
    await userManager.signinRedirect({
      state: { returnTo: sanitizeReturnTo(returnTo) }
    });
  }, []);

  const logout = useCallback(async () => {
    setIsLoggingOut(true);
    try {
      await userManager.signoutRedirect();
    } catch (err) {
      setIsLoggingOut(false);
      throw err;
    }
  }, []);

  useEffect(() => {
    let active = true;

    const loadUser = async () => {
      try {
        const existing = await userManager.getUser();
        if (active) {
          setUser(existing && !existing.expired ? existing : null);
        }
      } finally {
        if (active) setIsLoading(false);
      }
    };

    void loadUser();

    const onUserLoaded = (loaded: User) => setUser(loaded);
    const onUserUnloaded = () => setUser(null);

    userManager.events.addUserLoaded(onUserLoaded);
    userManager.events.addUserUnloaded(onUserUnloaded);

    registerAuthBridge({
      getAccessToken: async () => {
        const current = await userManager.getUser();
        if (!current) return null;
        if (current.expired || (current.expires_in !== undefined && current.expires_in < 30)) {
          try {
            const renewed = await userManager.signinSilent();
            return renewed?.access_token ?? null;
          } catch {
            return current.expired ? null : current.access_token;
          }
        }
        return current.access_token;
      },
      renewAccessToken: async () => {
        try {
          const renewed = await userManager.signinSilent();
          return renewed?.access_token ?? null;
        } catch {
          return null;
        }
      },
      onAuthExpired: () => {
        setUser(null);
        const currentPath = `${window.location.pathname}${window.location.search}`;
        void userManager.signinRedirect({
          state: { returnTo: sanitizeReturnTo(currentPath) }
        });
      }
    });

    return () => {
      active = false;
      userManager.events.removeUserLoaded(onUserLoaded);
      userManager.events.removeUserUnloaded(onUserUnloaded);
    };
  }, []);

  const hasUserManagerRole = useMemo(() => {
    const claims = decodeJwtPayload(user?.access_token);
    if (!claims) return false;
    const realmRoles = claims.realm_access?.roles ?? [];
    const rmRoles = claims.resource_access?.["realm-management"]?.roles ?? [];
    return realmRoles.includes("user-manager") || rmRoles.includes("manage-users");
  }, [user?.access_token]);

  const launcherUrl = useMemo(() => {
    const profileClaim = (user?.profile as Record<string, unknown> | undefined)?.launcher_url;
    return typeof profileClaim === "string" && profileClaim.trim()
      ? profileClaim.trim()
      : launcherBaseUrl;
  }, [user?.profile]);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isLoading,
      isLoggingOut,
      isAuthenticated: Boolean(user && !user.expired),
      hasUserManagerRole,
      launcherUrl,
      login,
      logout
    }),
    [user, isLoading, isLoggingOut, hasUserManagerRole, launcherUrl, login, logout]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth debe usarse dentro de AuthProvider.");
  }
  return ctx;
}
