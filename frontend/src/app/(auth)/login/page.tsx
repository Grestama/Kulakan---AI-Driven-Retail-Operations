import * as React from "react";
import type { Metadata } from "next";
import { Boxes, Mic, QrCode, ScanLine } from "lucide-react";
import { LoginForm } from "@/features/auth/LoginForm";
import { LoadingState } from "@/components/feedback/StateViews";
import { AmbientBackground, IsometricCommerce3D } from "@/components/ui/AmbientVisuals";

export const metadata: Metadata = {
  title: "Masuk",
  description: "Masuk ke platform administrasi operasional Kulakan.",
};

const HIGHLIGHTS = [
  { icon: Mic, label: "Voice POS & QRIS Dinamis" },
  { icon: QrCode, label: "Konsinyasi & Bagi Hasil" },
  { icon: Boxes, label: "Inventori Batch FEFO" },
  { icon: ScanLine, label: "Scan Nota & Laporan" },
];

export default function LoginPage() {
  return (
    <div className="grid w-full grid-cols-1 items-center gap-6 lg:grid-cols-12 lg:gap-8">
      {/* Desktop Material You Editorial Showcase with Lightweight CSS 3D Sculpture */}
      <section
        aria-label="Ringkasan platform Kulakan"
        className="animate-card-enter kulakan-card-interactive kulakan-card-pop-hero relative hidden overflow-hidden rounded-[2rem] border border-hero-border-strong bg-primary bg-[image:var(--hero-gradient-rich)] p-8 text-hero-foreground shadow-lg lg:col-span-7 lg:flex lg:min-h-[34rem] lg:flex-col lg:justify-between"
      >
        <AmbientBackground variant="hero" />

        <div className="relative z-10">
          <span className="inline-flex items-center gap-2 rounded-full border border-white/20 bg-white/10 px-3.5 py-1 text-xs font-semibold text-hero-foreground/95 backdrop-blur-[2px]">
            <span className="h-2 w-2 rounded-full bg-secondary" aria-hidden="true" />
            Platform Operasional UMKM
          </span>
          <h2 className="mt-4 max-w-md text-3xl font-bold leading-tight tracking-tight text-hero-foreground">
            Kelola kasir, konsinyasi, dan stok FEFO dalam satu alur kerja.
          </h2>
          <p className="mt-2.5 max-w-md text-sm leading-relaxed text-hero-foreground/80">
            Dirancang khusus untuk toko oleh-oleh dan ritel UMKM dengan verifikasi manusia,
            pencatatan batch transparan, dan bagi hasil pemasok yang terukur.
          </p>
        </div>

        <div className="relative z-10 my-2 flex items-center justify-center">
          <IsometricCommerce3D variant="showcase" className="h-72 w-full max-w-[23rem] xl:h-80" />
        </div>

        <div className="relative z-10 flex flex-wrap gap-2">
          {HIGHLIGHTS.map(({ icon: Icon, label }) => (
            <span
              key={label}
              className="inline-flex items-center gap-1.5 rounded-full border border-white/20 bg-white/10 px-3 py-1.5 text-xs font-medium text-hero-foreground/95 transition-colors hover:bg-white/15"
            >
              <Icon className="h-3.5 w-3.5 text-secondary" aria-hidden="true" />
              {label}
            </span>
          ))}
        </div>
      </section>

      {/* Sign-in Card Column */}
      <div className="animate-card-enter stagger-1 flex w-full justify-center lg:col-span-5">
        <React.Suspense
          fallback={
            <LoadingState
              title="Memuat halaman masuk..."
              description="Mohon tunggu sebentar."
              className="w-full max-w-md"
            />
          }
        >
          <LoginForm />
        </React.Suspense>
      </div>
    </div>
  );
}
