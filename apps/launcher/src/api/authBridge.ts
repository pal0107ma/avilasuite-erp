export interface AuthBridgeHandlers {
  getAccessToken: () => Promise<string | null>;
  renewAccessToken: () => Promise<string | null>;
  onAuthExpired: () => void;
}

export interface NormalizedApiError {
  status: number;
  code: string;
  message: string;
  details?: Array<{ field: string; message: string }>;
}

let authHandlers: AuthBridgeHandlers = {
  getAccessToken: async () => null,
  renewAccessToken: async () => null,
  onAuthExpired: () => {}
};

let globalErrorHandler: ((err: NormalizedApiError) => void) | null = null;
let inflightRenew: Promise<string | null> | null = null;

export function registerAuthBridge(handlers: AuthBridgeHandlers): void {
  authHandlers = handlers;
}

export function registerApiErrorHandler(
  handler: ((err: NormalizedApiError) => void) | null
): void {
  globalErrorHandler = handler;
}

export async function getBearerToken(): Promise<string | null> {
  return authHandlers.getAccessToken();
}

export async function renewBearerTokenOnce(): Promise<string | null> {
  if (!inflightRenew) {
    inflightRenew = authHandlers.renewAccessToken().finally(() => {
      inflightRenew = null;
    });
  }
  return inflightRenew;
}

export function notifyAuthExpired(): void {
  authHandlers.onAuthExpired();
}

export function notifyApiError(err: NormalizedApiError): void {
  if (globalErrorHandler) {
    globalErrorHandler(err);
  }
}
