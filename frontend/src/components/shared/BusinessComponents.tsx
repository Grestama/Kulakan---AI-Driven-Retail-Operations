import * as React from "react";
import { Bell } from "lucide-react";
import { cn } from "@/lib/utils/cn";
import { formatCurrencyIDR } from "@/lib/utils/format";
import { ROLE_LABELS } from "@/lib/permissions/rbac";
import { StatusBadge } from "@/components/ui/DisplayPrimitives";
import type { SemanticTone } from "@/styles/tokens";
import type { UserRole } from "@/types/auth";

export function BrandLogo({
  compact = false,
  className,
}: {
  compact?: boolean;
  className?: string;
}) {
  if (compact) {
    return (
      <span
        className={cn(
          "inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-border-subtle bg-surface p-1 shadow-[var(--shadow-xs)] select-none",
          className,
        )}
      >
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src="/assets/Logo_Kulakan_mark.png"
          alt="Kulakan"
          width={32}
          height={32}
          className="kulakan-logo-light h-full w-full object-contain"
        />
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src="/assets/Logo_Kulakan_mark_darkbg.png"
          alt="Kulakan"
          width={32}
          height={32}
          className="kulakan-logo-dark h-full w-full object-contain"
        />
      </span>
    );
  }

  return (
    <span className={cn("inline-flex items-center select-none", className)}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src="/assets/Logo_Kulakan_wordmark.png"
        alt="Kulakan"
        width={120}
        height={44}
        className="kulakan-logo-light h-9 w-auto object-contain"
      />
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src="/assets/Logo_Kulakan_wordmark_darkbg.png"
        alt="Kulakan"
        width={120}
        height={44}
        className="kulakan-logo-dark h-9 w-auto object-contain"
      />
      <span className="sr-only">Kulakan</span>
    </span>
  );
}

export function CurrencyDisplay({
  amount,
  showDecimals = false,
  className,
}: {
  amount: string | number | null | undefined;
  showDecimals?: boolean;
  className?: string;
}) {
  return (
    <span className={cn("tabular-nums font-semibold tracking-tight", className)}>
      {formatCurrencyIDR(amount, { showDecimals })}
    </span>
  );
}

export type StockStatusKind = "available" | "low_stock" | "out_of_stock" | "unconfigured";

const STOCK_STATUS_CONFIG: Record<StockStatusKind, { label: string; tone: SemanticTone }> = {
  available: { label: "Stok Aman", tone: "success" },
  low_stock: { label: "Stok Kritis", tone: "warning" },
  out_of_stock: { label: "Stok Habis", tone: "danger" },
  unconfigured: { label: "Batas Belum Diatur", tone: "neutral" },
};

export function StockStatusBadge({
  status,
  className,
}: {
  status: StockStatusKind;
  className?: string;
}) {
  const cfg = STOCK_STATUS_CONFIG[status];
  return <StatusBadge tone={cfg.tone} label={cfg.label} className={className} />;
}

export type PaymentStatusKind =
  | "paid"
  | "pending"
  | "awaiting_payment"
  | "reconciliation_required"
  | "failed"
  | "expired"
  | "cancelled";

const PAYMENT_STATUS_CONFIG: Record<PaymentStatusKind, { label: string; tone: SemanticTone }> = {
  paid: { label: "Lunas", tone: "success" },
  pending: { label: "Menunggu Pembayaran", tone: "info" },
  awaiting_payment: { label: "Menunggu QRIS", tone: "info" },
  reconciliation_required: { label: "Perlu Rekonsiliasi", tone: "warning" },
  failed: { label: "Gagal", tone: "danger" },
  expired: { label: "Kedaluwarsa", tone: "danger" },
  cancelled: { label: "Dibatalkan", tone: "neutral" },
};

export function PaymentStatusBadge({
  status,
  className,
}: {
  status: PaymentStatusKind;
  className?: string;
}) {
  const cfg = PAYMENT_STATUS_CONFIG[status] ?? { label: status, tone: "neutral" as SemanticTone };
  return <StatusBadge tone={cfg.tone} label={cfg.label} className={className} />;
}

export type ExpiryStatusKind =
  | "safe"
  | "near_expiry"
  | "expired"
  | "pending_inspection"
  | "unknown"
  | "not_applicable";

const EXPIRY_STATUS_CONFIG: Record<ExpiryStatusKind, { label: string; tone: SemanticTone }> = {
  safe: { label: "Aman", tone: "success" },
  near_expiry: { label: "Mendekati Kedaluwarsa", tone: "warning" },
  expired: { label: "Kedaluwarsa", tone: "danger" },
  pending_inspection: { label: "Perlu Cek Label", tone: "warning" },
  unknown: { label: "Belum Diketahui", tone: "neutral" },
  not_applicable: { label: "Tidak Berlaku", tone: "neutral" },
};

export function ExpiryStatusBadge({
  status,
  daysRemaining,
  className,
}: {
  status: ExpiryStatusKind;
  daysRemaining?: number | null;
  className?: string;
}) {
  const cfg = EXPIRY_STATUS_CONFIG[status];
  const label =
    status === "near_expiry" && typeof daysRemaining === "number"
      ? daysRemaining <= 0
        ? "Kedaluwarsa Hari Ini"
        : `Sisa ${daysRemaining} Hari`
      : cfg.label;
  return <StatusBadge tone={cfg.tone} label={label} className={className} />;
}

const ROLE_TONE_MAP: Record<UserRole, SemanticTone> = {
  store_owner: "success",
  store_admin: "info",
  cashier: "neutral",
  supplier: "warning",
  system_admin: "danger",
};

export function UserRoleBadge({
  role,
  className,
}: {
  role: UserRole;
  className?: string;
}) {
  return (
    <StatusBadge
      tone={ROLE_TONE_MAP[role]}
      label={ROLE_LABELS[role]}
      showIcon={false}
      className={className}
    />
  );
}

export function NotificationIndicator({
  unreadCount,
  onClick,
  className,
}: {
  unreadCount: number;
  onClick?: () => void;
  className?: string;
}) {
  const displayCount = unreadCount > 99 ? "99+" : String(unreadCount);
  const label =
    unreadCount > 0
      ? `Buka notifikasi (${unreadCount} belum dibaca)`
      : "Buka notifikasi (tidak ada yang belum dibaca)";

  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      className={cn(
        "relative inline-flex h-10 w-10 items-center justify-center rounded-full border border-border bg-surface text-text-secondary transition-[background-color,border-color,color] duration-150 hover:border-primary hover:bg-primary hover:text-primary-foreground cursor-pointer",
        className,
      )}
    >
      <Bell className="h-5 w-5" aria-hidden="true" />
      {unreadCount > 0 ? (
        <span
          aria-hidden="true"
          className="absolute -top-1 -right-1 inline-flex min-h-5 min-w-5 items-center justify-center rounded-full bg-danger-fill px-1 text-[10px] font-bold text-text-inverse tabular-nums shadow-xs"
        >
          {displayCount}
        </span>
      ) : null}
    </button>
  );
}

const DAY_NAMES_SHORT_ID = ["MIN", "SEN", "SEL", "RAB", "KAM", "JUM", "SAB"];

/**
 * Signature Kulakan `Label Tanggal` inspired by docs/DESIGN.md §6.
 * Used exclusively on inventory batches to show expiry date + status text side-by-side.
 */
export function DateTapeLabel({
  expiryDate,
  daysUntilExpiry,
  expirationStatus,
  className,
}: {
  expiryDate: string | null;
  daysUntilExpiry?: number | null;
  expirationStatus?: string;
  className?: string;
}) {
  if (!expiryDate) {
    const label =
      expirationStatus === "not_applicable"
        ? "Tanpa kedaluwarsa"
        : "Perlu cek label tanggal";
    return (
      <span className={cn("inline-flex items-center gap-2 text-xs text-text-muted", className)}>
        <span className="inline-flex h-6 items-center rounded border border-dashed border-border-strong bg-surface-subtle px-2 font-mono text-[12px] font-medium text-text-secondary">
          TANPA TGL
        </span>
        <span>{label}</span>
      </span>
    );
  }

  const parsed = new Date(`${expiryDate}T00:00:00`);
  const dayCode = Number.isNaN(parsed.getTime()) ? "TGL" : DAY_NAMES_SHORT_ID[parsed.getDay()];
  const dd = String(parsed.getDate()).padStart(2, "0");
  const mm = String(parsed.getMonth() + 1).padStart(2, "0");
  const tapeText = Number.isNaN(parsed.getTime()) ? expiryDate : `${dayCode} ${dd}/${mm}`;

  let statusText = "";
  let statusClass = "text-success";
  if (typeof daysUntilExpiry === "number") {
    if (daysUntilExpiry < 0) {
      statusText = `Lewat ${Math.abs(daysUntilExpiry)} hari`;
      statusClass = "text-danger font-semibold";
    } else if (daysUntilExpiry === 0) {
      statusText = "Hari ini";
      statusClass = "text-danger font-semibold";
    } else if (daysUntilExpiry <= 7) {
      statusText = `${daysUntilExpiry} hari lagi`;
      statusClass = "text-warning font-semibold";
    } else {
      statusText = `${daysUntilExpiry} hari lagi`;
      statusClass = "text-success";
    }
  }

  return (
    <span className={cn("inline-flex flex-wrap items-center gap-2", className)}>
      <span className="inline-flex h-6 items-center rounded-sm border border-tape-border bg-tape px-2 font-mono text-[12px] font-medium tracking-tight text-text-primary tabular-nums">
        {tapeText}
      </span>
      {statusText ? <span className={cn("text-xs", statusClass)}>{statusText}</span> : null}
    </span>
  );
}
