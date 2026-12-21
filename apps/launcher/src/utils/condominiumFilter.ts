import type { ManagerCondominiumItem } from "../types/launcher";

function normalizeSearchText(value: string): string {
  return value
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim();
}

export function filterCondominiums(
  items: ManagerCondominiumItem[],
  query: string
): ManagerCondominiumItem[] {
  const normalizedQuery = normalizeSearchText(query);
  if (!normalizedQuery) return items;

  return items.filter((item) => {
    const haystack = [item.name, item.rif, item.location].map(normalizeSearchText).join(" ");
    return haystack.includes(normalizedQuery);
  });
}

export function isSafePanelUrl(rawUrl: string): boolean {
  try {
    const parsed = new URL(rawUrl);
    return parsed.protocol === "https:" || parsed.protocol === "http:";
  } catch {
    return false;
  }
}

export function sanitizeReturnTo(returnTo?: string): string {
  if (
    returnTo &&
    returnTo.startsWith("/") &&
    !returnTo.startsWith("//") &&
    returnTo !== "/" &&
    !returnTo.startsWith("/callback")
  ) {
    return returnTo;
  }
  return "/condominiums";
}
