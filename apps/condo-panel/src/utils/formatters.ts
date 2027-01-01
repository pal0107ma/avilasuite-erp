export function isValidApiBaseUrl(rawUrl: string | null | undefined): boolean {
  if (!rawUrl || !rawUrl.trim()) return false;
  try {
    const parsed = new URL(rawUrl.trim());
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

export function buildDiscoveryCacheKey(host: string, userSub: string): string {
  const cleanHost = (host || "").trim().toLowerCase();
  const cleanSub = (userSub || "anon").trim();
  return `avilasuite:condo-discovery:${cleanHost}:${cleanSub}`;
}

export function extractFrappeErrorMessage(data: unknown, fallback: string): string {
  if (!data || typeof data !== "object") return fallback;
  const record = data as Record<string, unknown>;

  if (typeof record._server_messages === "string" && record._server_messages.trim()) {
    try {
      const outer = JSON.parse(record._server_messages) as unknown[];
      if (Array.isArray(outer) && outer.length > 0) {
        const parsedMessages = outer
          .map((item) => {
            if (typeof item === "string") {
              try {
                const inner = JSON.parse(item) as { message?: string };
                return inner.message || item;
              } catch {
                return item;
              }
            }
            return "";
          })
          .filter(Boolean)
          .map((msg) => msg.replace(/<[^>]+>/g, "").trim());

        if (parsedMessages.length > 0) {
          return parsedMessages.join(" · ");
        }
      }
    } catch {
      // ignore parse errors
    }
  }

  if (typeof record.message === "string" && record.message.trim()) {
    return record.message.trim();
  }
  if (typeof record.exception === "string" && record.exception.trim()) {
    const parts = record.exception.split(":");
    return parts.slice(1).join(":").trim() || record.exception.trim();
  }
  return fallback;
}

export function sanitizeReturnTo(value: string | undefined): string {
  if (!value || !value.startsWith("/") || value.startsWith("//") || value.startsWith("/callback")) {
    return "/dashboard";
  }
  return value;
}

export function formatMoney(value: number | string | null | undefined, currency: "USD" | "VES" = "USD"): string {
  const num = Number(value ?? 0);
  const safe = Number.isFinite(num) ? num : 0;
  const formatted = safe.toLocaleString("es-VE", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2
  });
  return currency === "USD" ? `$${formatted}` : `Bs. ${formatted}`;
}

export function todayIso(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function currentPeriodKey(): string {
  return todayIso().slice(0, 7);
}
