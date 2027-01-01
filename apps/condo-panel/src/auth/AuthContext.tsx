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
import { sanitizeReturnTo } from "../utils/formatters";
import { defaultLauncherUrl, userManager } from "./oidcConfig";

export interface AuthContextValue {
  user: User | null;
  isLoading: boolean;
  isLoggingOut: boolean;
  isAuthenticated: boolean;
  launcherUrl: string;
  login: (returnTo?: string) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function clearCopilotHistoryStorage(): void {
  try {
    const keysToRemove: string[] = [];
    for (let i = 0; i < window.localStorage.length; i += 1) {
      const key = window.localStorage.key(i);
      if (key && key.startsWith("avila:copilot_history:")) {
        keysToRemove.push(key);
      }
    }
    for (const key of keysToRemove) {
      window.localStorage.removeItem(key);
    }
  } catch {
    // Ignorar errores de acceso a localStorage
  }
}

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
    clearCopilotHistoryStorage();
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
        clearCopilotHistoryStorage();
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

  const launcherUrl = useMemo(() => {
    const profileClaim = (user?.profile as Record<string, unknown> | undefined)?.launcher_url;
    return typeof profileClaim === "string" && profileClaim.trim()
      ? profileClaim.trim()
      : defaultLauncherUrl;
  }, [user?.profile]);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isLoading,
      isLoggingOut,
      isAuthenticated: Boolean(user && !user.expired),
      launcherUrl,
      login,
      logout
    }),
    [user, isLoading, isLoggingOut, launcherUrl, login, logout]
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
