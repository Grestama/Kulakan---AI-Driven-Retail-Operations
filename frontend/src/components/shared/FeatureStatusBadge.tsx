"use client";

import { Badge } from "@/components/ui/DisplayPrimitives";
import type { FeatureMaturityStatus } from "@/lib/config/moduleStatus";
import type { SemanticTone } from "@/styles/tokens";

const MATURITY_META: Record<
  FeatureMaturityStatus,
  { defaultLabel: string; tone: SemanticTone; defaultTitle: string }
> = {
  live: {
    defaultLabel: "Berjalan",
    tone: "success",
    defaultTitle: "Fitur aktif dan berjalan pada sistem saat ini.",
  },
  partial: {
    defaultLabel: "Berjalan Sebagian",
    tone: "info",
    defaultTitle: "Sebagian alur sudah aktif; penyempurnaan lanjutan dijadwalkan pada phase berikutnya.",
  },
  simulated: {
    defaultLabel: "Simulasi",
    tone: "warning",
    defaultTitle: "Berjalan menggunakan mode simulasi / demo terisolasi, bukan layanan produksi.",
  },
  inactive: {
    defaultLabel: "Belum Aktif",
    tone: "neutral",
    defaultTitle: "Dinonaktifkan pada konfigurasi server saat ini.",
  },
  not_configured: {
    defaultLabel: "Belum Dikonfigurasi",
    tone: "warning",
    defaultTitle: "Kredensial atau layanan eksternal belum dikonfigurasi pada server.",
  },
  optional: {
    defaultLabel: "Opsional",
    tone: "neutral",
    defaultTitle: "Modul tambahan di luar jalur utama Nota Pintar.",
  },
  roadmap: {
    defaultLabel: "Roadmap",
    tone: "neutral",
    defaultTitle: "Direncanakan untuk phase implementasi berikutnya.",
  },
};

export interface FeatureStatusBadgeProps {
  status: FeatureMaturityStatus;
  label?: string;
  description?: string;
  size?: "sm" | "md";
  className?: string;
}

export function FeatureStatusBadge({
  status,
  label,
  description,
  size = "sm",
  className,
}: FeatureStatusBadgeProps) {
  const meta = MATURITY_META[status];
  return (
    <Badge
      tone={meta.tone}
      size={size}
      title={description ?? meta.defaultTitle}
      className={className}
    >
      {label ?? meta.defaultLabel}
    </Badge>
  );
}
