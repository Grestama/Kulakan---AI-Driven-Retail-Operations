/**
 * Centralized API Error Normalization & PRD Page 55 UX Feedback Catalog.
 *
 * Guarantees every error surfaced to store staff uses clear, plain Indonesian
 * with an actionable next step and NEVER leaks raw stack traces or backend secrets.
 */

import {
  ApiClientError,
  type BackendErrorEnvelope,
  type BackendValidationDetail,
  type UxFeedbackScenario,
} from "@/types/api";

export interface UxFeedbackGuidance {
  readonly scenario: UxFeedbackScenario;
  readonly tone: "warning" | "danger" | "info";
  readonly title: string;
  readonly message: string;
  readonly nextStep: string;
}

/**
 * Standardized Indonesian feedback messages aligned with PRD page 55.
 */
export const UX_FEEDBACK_CATALOG: Record<UxFeedbackScenario, UxFeedbackGuidance> = {
  microphone_denied: {
    scenario: "microphone_denied",
    tone: "warning",
    title: "Mikrofon tidak dapat diakses",
    message: "Browser belum memiliki izin untuk menggunakan mikrofon perangkat Anda.",
    nextStep: "Aktifkan izin mikrofon di pengaturan browser atau gunakan input kasir manual.",
  },
  voice_unrecognized: {
    scenario: "voice_unrecognized",
    tone: "warning",
    title: "Suara tidak dapat dikenali",
    message: "Perintah suara kurang jelas atau terpotong oleh suara sekitar.",
    nextStep: "Ulangi pengucapan lebih dekat ke mikrofon atau masukkan item secara manual.",
  },
  product_not_found: {
    scenario: "product_not_found",
    tone: "warning",
    title: "Produk tidak ditemukan",
    message: "Nama atau kata kunci produk tidak cocok dengan katalog aktif toko.",
    nextStep: "Periksa ejaan nama produk, gunakan pencarian katalog, atau tambahkan alias produk.",
  },
  invalid_supplier_qr: {
    scenario: "invalid_supplier_qr",
    tone: "danger",
    title: "QR pemasok tidak valid",
    message: "Kode QR yang dipindai bukan identitas pemasok Kulakan atau sudah dicabut.",
    nextStep: "Pastikan Anda memindai QR identitas pemasok resmi (bukan QRIS pembayaran).",
  },
  blurry_receipt_image: {
    scenario: "blurry_receipt_image",
    tone: "warning",
    title: "Gambar nota terlalu buram",
    message: "Kualitas foto nota belum cukup tajam atau pencahayaan kurang merata.",
    nextStep: "Foto ulang nota di tempat terang dengan posisi kamera sejajar dan stabil.",
  },
  ocr_failed: {
    scenario: "ocr_failed",
    tone: "danger",
    title: "OCR gagal membaca data nota",
    message: "Sistem tidak dapat mengekstrak teks nota secara otomatis saat ini.",
    nextStep: "Coba unggah ulang gambar yang lebih jelas atau catat data secara manual.",
  },
  payment_gateway_unavailable: {
    scenario: "payment_gateway_unavailable",
    tone: "danger",
    title: "Layanan pembayaran tidak merespons",
    message: "Koneksi ke payment gateway QRIS sedang mengalami gangguan sementara.",
    nextStep: "Coba muat ulang status pembayaran beberapa saat lagi atau gunakan metode tunai.",
  },
  payment_unconfirmed: {
    scenario: "payment_unconfirmed",
    tone: "info",
    title: "Pembayaran belum terkonfirmasi",
    message: "Dana QRIS dari pelanggan masih menunggu konfirmasi akhir dari penyedia pembayaran.",
    nextStep: "Periksa status pembayaran kembali sebelum menyerahkan barang kepada pelanggan.",
  },
  insufficient_stock: {
    scenario: "insufficient_stock",
    tone: "danger",
    title: "Stok tidak mencukupi",
    message: "Jumlah yang diminta melebihi stok layak jual yang tersedia di batch aktif.",
    nextStep: "Kurangi jumlah item atau periksa ketersediaan stok pada menu Produk dan Inventori.",
  },
  validation_failed: {
    scenario: "validation_failed",
    tone: "warning",
    title: "Data gagal divalidasi",
    message: "Beberapa kolom isian belum sesuai dengan format yang diminta.",
    nextStep: "Periksa kembali kolom yang ditandai dan perbaiki sebelum menyimpan.",
  },
};

function isBackendErrorEnvelope(payload: unknown): payload is BackendErrorEnvelope {
  if (!payload || typeof payload !== "object") {
    return false;
  }
  const record = payload as Record<string, unknown>;
  if (!record.error || typeof record.error !== "object") {
    return false;
  }
  const errObj = record.error as Record<string, unknown>;
  return typeof errObj.code === "string" && typeof errObj.message === "string";
}

function extractFieldErrors(details: unknown): Record<string, string> {
  if (!Array.isArray(details)) {
    return {};
  }
  const fieldErrors: Record<string, string> = {};
  for (const item of details as BackendValidationDetail[]) {
    if (!item || typeof item !== "object") {
      continue;
    }
    const loc = Array.isArray(item.loc) ? item.loc : [];
    const fieldName = loc
      .filter((segment) => segment !== "body" && segment !== "query" && segment !== "path")
      .map(String)
      .join(".");
    if (fieldName && typeof item.msg === "string") {
      fieldErrors[fieldName] = item.msg;
    }
  }
  return fieldErrors;
}

function mapStatusDefaults(status: number, code: string): {
  title: string;
  message: string;
  nextStep: string;
  isRetryable: boolean;
} {
  if (code === "INVALID_CREDENTIALS" || (status === 401 && code === "UNAUTHORIZED")) {
    return {
      title: "Autentikasi diperlukan",
      message: "Email atau kata sandi tidak valid, atau sesi Anda telah berakhir.",
      nextStep: "Periksa kembali kredensial Anda lalu silakan login kembali.",
      isRetryable: false,
    };
  }

  switch (status) {
    case 400:
      return {
        title: "Permintaan tidak valid",
        message: "Data yang dikirim tidak dapat diproses oleh sistem.",
        nextStep: "Periksa kembali isian formulir lalu coba lagi.",
        isRetryable: false,
      };
    case 401:
      return {
        title: "Sesi berakhir",
        message: "Sesi masuk Anda sudah kedaluwarsa atau tidak valid.",
        nextStep: "Silakan login kembali untuk melanjutkan aktivitas.",
        isRetryable: false,
      };
    case 403:
      return {
        title: "Akses ditolak",
        message: "Akun Anda tidak memiliki izin untuk mengakses halaman atau tindakan ini.",
        nextStep: "Hubungi pemilik atau administrator toko apabila Anda memerlukan akses tambahan.",
        isRetryable: false,
      };
    case 404:
      return {
        title: "Data tidak ditemukan",
        message: "Data atau halaman yang Anda cari tidak tersedia atau telah dihapus.",
        nextStep: "Periksa kembali pilihan Anda atau muat ulang daftar data.",
        isRetryable: false,
      };
    case 409:
      return {
        title: "Terjadi benturan data",
        message: "Data sudah pernah tercatat atau statusnya telah berubah.",
        nextStep: "Muat ulang data terbaru lalu periksa sebelum mencoba lagi.",
        isRetryable: false,
      };
    case 422:
      return {
        title: "Data gagal divalidasi",
        message: "Beberapa kolom belum diisi dengan format yang benar.",
        nextStep: "Perbaiki kolom yang ditandai lalu kirim ulang.",
        isRetryable: false,
      };
    case 429:
      return {
        title: "Terlalu banyak percobaan",
        message: "Permintaan Anda dibatasi sementara demi keamanan akun.",
        nextStep: "Tunggu sekitar satu menit sebelum mencoba kembali.",
        isRetryable: true,
      };
    case 502:
    case 503:
    case 504:
      return {
        title: "Layanan sedang sibuk",
        message: "Server backend sedang tidak tersedia atau membutuhkan waktu lebih lama.",
        nextStep: "Coba hubungkan kembali dalam beberapa saat.",
        isRetryable: true,
      };
    default:
      return {
        title: "Terjadi gangguan sistem",
        message: "Sistem mengalami kendala tak terduga saat memproses permintaan Anda.",
        nextStep: "Coba lagi beberapa saat. Jika berlanjut, hubungi administrator toko.",
        isRetryable: status >= 500,
      };
  }
}

export function normalizeHttpError(status: number, payload: unknown): ApiClientError {
  if (isBackendErrorEnvelope(payload)) {
    const code = payload.error.code || `HTTP_${status}`;
    const defaults = mapStatusDefaults(status, code);
    const fieldErrors = extractFieldErrors(payload.error.details);

    // Keep safe, concise backend messages for client-facing domain errors (400/409/422),
    // while mapping generic internal/auth errors to plain Indonesian guidance.
    let userMessage = defaults.message;
    if (status === 401 && payload.error.message.toLowerCase().includes("invalid email or password")) {
      userMessage = "Email atau kata sandi tidak sesuai.";
    } else if (status === 409 && payload.error.message.trim().length > 0 && payload.error.message.length <= 220) {
      userMessage = payload.error.message;
    } else if (
      status === 422 &&
      Object.keys(fieldErrors).length === 0 &&
      payload.error.message.trim().length > 0 &&
      payload.error.message !== "Request validation failed."
    ) {
      userMessage = payload.error.message;
    }

    return new ApiClientError({
      status,
      code,
      userTitle: defaults.title,
      userMessage,
      nextStep: defaults.nextStep,
      requestId: payload.request_id ?? null,
      fieldErrors,
      isRetryable: defaults.isRetryable,
    });
  }

  const defaults = mapStatusDefaults(status, `HTTP_${status}`);
  return new ApiClientError({
    status,
    code: `HTTP_${status}`,
    userTitle: defaults.title,
    userMessage: defaults.message,
    nextStep: defaults.nextStep,
    isRetryable: defaults.isRetryable,
  });
}

export function normalizeNetworkOrTimeoutError(error: unknown): ApiClientError {
  if (error instanceof ApiClientError) {
    return error;
  }

  const isAbort =
    error instanceof DOMException
      ? error.name === "AbortError"
      : error instanceof Error && error.name === "AbortError";

  if (isAbort) {
    return new ApiClientError({
      status: 408,
      code: "REQUEST_TIMEOUT",
      userTitle: "Waktu permintaan habis",
      userMessage: "Server membutuhkan waktu terlalu lama untuk merespons.",
      nextStep: "Periksa koneksi internet Anda lalu coba hubungkan kembali.",
      isRetryable: true,
      isTimeoutError: true,
    });
  }

  return new ApiClientError({
    status: 0,
    code: "NETWORK_ERROR",
    userTitle: "Koneksi bermasalah",
    userMessage: "Tidak dapat terhubung ke server Kulakan saat ini.",
    nextStep: "Pastikan koneksi internet stabil dan server backend aktif, lalu coba kembali.",
    isRetryable: true,
    isNetworkError: true,
  });
}
