/**
 * WhatsApp Web phone normalization, chat format rendering, and wa.me URL helpers.
 */

export interface NormalizedWhatsAppPhone {
  e164: string;
  waDigits: string;
}

const E164_DIGITS_RE = /^[1-9][0-9]{7,14}$/;

/**
 * Normalize Indonesian or international phone numbers into canonical E.164 (`+628...`)
 * and `wa.me` digit format (`628...`). Returns `null` when invalid or empty.
 */
export function normalizeWhatsAppPhone(raw: string | null | undefined): NormalizedWhatsAppPhone | null {
  if (!raw) return null;
  const stripped = raw.trim();
  if (!stripped) return null;
  let cleaned = stripped.replace(/[\s\-().]+/g, "");
  if (cleaned.startsWith("00")) {
    cleaned = `+${cleaned.slice(2)}`;
  }
  let digits: string;
  if (cleaned.startsWith("+")) {
    digits = cleaned.slice(1);
  } else if (cleaned.startsWith("08") || (cleaned.startsWith("0") && cleaned.length >= 9)) {
    digits = `62${cleaned.slice(1)}`;
  } else {
    digits = cleaned;
  }

  if (!E164_DIGITS_RE.test(digits)) {
    return null;
  }

  return {
    e164: `+${digits}`,
    waDigits: digits,
  };
}

/**
 * Safely substitute `{token}` variables into a WhatsApp message template.
 */
export function renderWhatsAppTemplate(
  templateBody: string,
  variables: Record<string, string | null | undefined>,
): string {
  let result = templateBody;
  for (const [token, val] of Object.entries(variables)) {
    result = result.split(token).join((val ?? "-").trim() || "-");
  }
  return result.trim();
}

/**
 * Build a direct WhatsApp Web link (`https://wa.me/<digits>?text=...`) from an E.164 or raw phone.
 */
export function buildWhatsAppWebUrl(
  rawOrE164: string | null | undefined,
  message?: string | null,
): string | null {
  const normalized = normalizeWhatsAppPhone(rawOrE164);
  if (!normalized) return null;
  const trimmedMsg = message?.trim();
  if (!trimmedMsg) {
    return `https://wa.me/${normalized.waDigits}`;
  }
  return `https://wa.me/${normalized.waDigits}?text=${encodeURIComponent(trimmedMsg)}`;
}

/**
 * Format today's date in compact DD/MM/YYYY format for WhatsApp messages.
 */
export function formatTodayShortID(date = new Date()): string {
  const dd = String(date.getDate()).padStart(2, "0");
  const mm = String(date.getMonth() + 1).padStart(2, "0");
  const yyyy = date.getFullYear();
  return `${dd}/${mm}/${yyyy}`;
}
