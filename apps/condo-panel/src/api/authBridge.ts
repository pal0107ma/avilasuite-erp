export interface NormalizedApiError {
  status: number;
  code: string;
  message: string;
}

interface AuthBridgeHandlers {
  getAccessToken: () => Promise<string | null>;
  renewAccessToken: () => Promise<string | null>;
  onAuthExpired: () => void;
}

let authHandlers: AuthBridgeHandlers | null = null;
let apiErrorHandler: ((err: NormalizedApiError) => void) | null = null;
let inflightRenewal: Promise<string | null> | null = null;

export function registerAuthBridge(handlers: AuthBridgeHandlers): void {
  authHandlers = handlers;
}

export function registerApiErrorHandler(
  handler: ((err: NormalizedApiError) => void) | null
): void {
  apiErrorHandler = handler;
}

export async function getBearerToken(): Promise<string | null> {
  if (!authHandlers) return null;
  return authHandlers.getAccessToken();
}

export async function renewBearerTokenOnce(): Promise<string | null> {
  if (!authHandlers) return null;
  if (!inflightRenewal) {
    inflightRenewal = authHandlers.renewAccessToken().finally(() => {
      inflightRenewal = null;
    });
  }
  return inflightRenewal;
}

export function notifyAuthExpired(): void {
  authHandlers?.onAuthExpired();
}

export function notifyApiError(err: NormalizedApiError): void {
  apiErrorHandler?.(err);
}
