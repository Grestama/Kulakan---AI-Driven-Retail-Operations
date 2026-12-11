"use client";

import * as React from "react";
import { Boxes, Clock, QrCode, ScanLine, ShoppingBasket, Sparkles } from "lucide-react";
import { AmbientBackground } from "@/components/ui/AmbientVisuals";
import {
  Kulakan3DScene,
  type AuthVisualMode,
  type SceneFocusTarget,
} from "@/features/auth/Kulakan3DScene";
import { cn } from "@/lib/utils/cn";

const LOGIN_HIGHLIGHTS: readonly {
  icon: typeof ScanLine;
  label: string;
  target: SceneFocusTarget;
}[] = [
  { icon: ScanLine, label: "Nota Pintar", target: "receipt" },
  { icon: Boxes, label: "Stok FEFO", target: "boxes" },
  { icon: ShoppingBasket, label: "Belanja Besok", target: "ring" },
  { icon: QrCode, label: "Portal QR", target: "qr" },
];

const REGISTER_HIGHLIGHTS: readonly {
  icon: typeof ScanLine;
  label: string;
  target: SceneFocusTarget;
}[] = [
  { icon: Sparkles, label: "Setup Cepat", target: "receipt" },
  { icon: Boxes, label: "Stok FEFO", target: "boxes" },
  { icon: Clock, label: "Kuliner & Ritel", target: "ring" },
  { icon: QrCode, label: "Portal QR", target: "qr" },
];

export interface AuthShowcasePanelProps {
  mode: AuthVisualMode;
  paused?: boolean;
}

/**
 * Clean Material You showcase with strictly 3 visual elements:
 * 1) Tagline, 2) Full-bleed interactive 3D diorama (drag 360° + click pulse), 3) Reactive feature chips.
 */
export function AuthShowcasePanel({ mode, paused = false }: AuthShowcasePanelProps) {
  const isRegisterLike = mode === "register" || mode === "onboarding";
  const highlights = isRegisterLike ? REGISTER_HIGHLIGHTS : LOGIN_HIGHLIGHTS;
  const [focusTarget, setFocusTarget] = React.useState<SceneFocusTarget>(null);

  return (
    <section
      aria-label="Ringkasan platform Kulakan"
      className="animate-card-enter relative hidden overflow-hidden rounded-[2rem] border border-hero-border-strong bg-primary bg-[image:var(--hero-gradient-rich)] p-8 text-hero-foreground shadow-lg lg:col-span-6 xl:col-span-7 lg:flex lg:min-h-[38rem] lg:flex-col lg:justify-between"
    >
      <AmbientBackground variant="hero" />

      {/* Warm radial glow behind 3D diorama */}
      <div
        className="pointer-events-none absolute inset-x-10 top-1/2 z-0 h-72 -translate-y-1/2 rounded-full opacity-50 blur-3xl"
        style={{
          background:
            "radial-gradient(circle, rgba(240,143,92,0.52) 0%, rgba(93,111,135,0) 70%)",
        }}
        aria-hidden="true"
      />

      {/* Full-bleed interactive 3D WebGL canvas (drag 360° / hover parallax / click pulse) */}
      <Kulakan3DScene
        mode={mode}
        focusTarget={focusTarget}
        paused={paused}
        className="absolute inset-0 z-10 h-full w-full"
      />

      {/* 1. Tagline */}
      <h2 className="pointer-events-none relative z-20 max-w-md text-3xl font-bold leading-tight tracking-tight text-hero-foreground">
        {isRegisterLike
          ? "Atur Stok & Nota dalam Satu Ruang."
          : "Nota Pintar & Stok FEFO untuk UMKM."}
      </h2>

      {/* 2. Interactive Feature Chips (hovering/clicking reacts with the 3D scene) */}
      <div className="relative z-20 flex flex-wrap gap-2">
        {highlights.map(({ icon: Icon, label, target }) => {
          const active = focusTarget === target;
          return (
            <button
              key={label}
              type="button"
              onMouseEnter={() => setFocusTarget(target)}
              onMouseLeave={() => setFocusTarget(null)}
              onFocus={() => setFocusTarget(target)}
              onBlur={() => setFocusTarget(null)}
              onClick={() => setFocusTarget((prev) => (prev === target ? null : target))}
              className={cn(
                "inline-flex cursor-pointer items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium backdrop-blur-xs transition-all duration-150",
                active
                  ? "border-secondary/80 bg-white/20 text-white shadow-sm"
                  : "border-white/22 bg-white/10 text-hero-foreground/95 hover:bg-white/18",
              )}
            >
              <Icon className="h-3.5 w-3.5 text-secondary" aria-hidden="true" />
              {label}
            </button>
          );
        })}
      </div>
    </section>
  );
}

/** Minimal mobile banner shown above the auth card on small screens. */
export function MobileAuthHeroBanner({ mode }: { mode: AuthVisualMode }) {
  const isRegister = mode === "register" || mode === "onboarding";
  return (
    <div className="mb-4 flex w-full max-w-md items-center justify-between gap-3 rounded-2xl border border-hero-border-strong bg-primary bg-[image:var(--hero-gradient-rich)] px-4 py-2.5 text-hero-foreground shadow-sm lg:hidden">
      <p className="truncate text-sm font-bold text-white">Nota Pintar · Stok FEFO</p>
      <span className="shrink-0 rounded-full border border-white/20 bg-white/10 px-2.5 py-0.5 text-[11px] font-semibold text-white/95">
        {isRegister ? "2 Langkah" : "UMKM"}
      </span>
    </div>
  );
}
