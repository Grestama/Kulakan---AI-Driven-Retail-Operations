/**
 * Indonesian business formatting helpers for currency, quantities, dates, and avatars.
 * All financial amounts accept exact decimal strings from the FastAPI backend (`NUMERIC(12, 2)`)
 * as well as safe numeric values.
 */

const IDR_FORMATTER_NO_DECIMALS = new Intl.NumberFormat("id-ID", {
  style: "currency",
  currency: "IDR",
  minimumFractionDigits: 0,
  maximumFractionDigits: 0,
});

const IDR_FORMATTER_WITH_DECIMALS = new Intl.NumberFormat("id-ID", {
  style: "currency",
  currency: "IDR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const NUMBER_FORMATTER = new Intl.NumberFormat("id-ID");

export function formatCurrencyIDR(
  amount: string | number | null | undefined,
  options?: { showDecimals?: boolean; fallback?: string },
): string {
  const fallback = options?.fallback ?? "Rp 0";
  if (amount === null || amount === undefined || amount === "") {
    return fallback;
  }

  const numeric = typeof amount === "number" ? amount : Number(amount);
  if (!Number.isFinite(numeric)) {
    return fallback;
  }

  const hasNonZeroFraction = Math.abs(numeric % 1) > 0.0001;
  const formatter =
    options?.showDecimals || hasNonZeroFraction
      ? IDR_FORMATTER_WITH_DECIMALS
      : IDR_FORMATTER_NO_DECIMALS;

  return formatter.format(numeric).replace(/\u00A0/g, " ");
}

export function formatNumber(
  value: number | string | null | undefined,
  fallback = "0",
): string {
  if (value === null || value === undefined || value === "") {
    return fallback;
  }
  const numeric = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(numeric)) {
    return fallback;
  }
  return NUMBER_FORMATTER.format(numeric);
}

export function formatDateID(
  value: string | Date | null | undefined,
  options?: { timeZone?: string; fallback?: string },
): string {
  const fallback = options?.fallback ?? "-";
  if (!value) {
    return fallback;
  }
  const parsed = typeof value === "string" ? new Date(value) : value;
  if (Number.isNaN(parsed.getTime())) {
    return fallback;
  }
  return new Intl.DateTimeFormat("id-ID", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    timeZone: options?.timeZone ?? "Asia/Jakarta",
  }).format(parsed);
}

export function formatDateTimeID(
  value: string | Date | null | undefined,
  options?: { timeZone?: string; fallback?: string },
): string {
  const fallback = options?.fallback ?? "-";
  if (!value) {
    return fallback;
  }
  const parsed = typeof value === "string" ? new Date(value) : value;
  if (Number.isNaN(parsed.getTime())) {
    return fallback;
  }
  return new Intl.DateTimeFormat("id-ID", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: options?.timeZone ?? "Asia/Jakarta",
  }).format(parsed);
}

export function getInitials(fullName: string | null | undefined): string {
  if (!fullName || !fullName.trim()) {
    return "KU";
  }
  const parts = fullName.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 1) {
    return parts[0].slice(0, 2).toUpperCase();
  }
  return `${parts[0][0] ?? ""}${parts[parts.length - 1][0] ?? ""}`.toUpperCase();
}
