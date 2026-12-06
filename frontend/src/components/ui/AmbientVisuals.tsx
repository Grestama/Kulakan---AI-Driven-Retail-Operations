"use client";

import * as React from "react";
import { cn } from "@/lib/utils/cn";
import { CardboardBoxes3D } from "@/components/ui/CardboardBoxes3D";

export type AmbientVariant = "auth" | "hero" | "tonal-peach" | "empty";

export interface AmbientBackgroundProps {
  variant?: AmbientVariant;
  className?: string;
}

/**
 * Abstract floating background shapes powered by theme-aware CSS radial gradients.
 * Strictly decorative (`aria-hidden="true"`, `pointer-events-none`), GPU-only transform motion,
 * reduced on mobile and disabled automatically under `prefers-reduced-motion`.
 */
export function AmbientBackground({ variant = "hero", className }: AmbientBackgroundProps) {
  if (variant === "auth") {
    return (
      <div
        aria-hidden="true"
        className={cn("pointer-events-none fixed inset-0 overflow-hidden select-none", className)}
      >
        <div
          className="animate-float-a absolute -top-24 -left-24 h-80 w-80 rounded-full opacity-55 blur-3xl sm:h-[26rem] sm:w-[26rem]"
          style={{ background: "var(--ambient-auth-1)" }}
        />
        <div
          className="animate-float-b absolute -right-24 top-1/4 h-72 w-72 rounded-full opacity-55 blur-3xl sm:h-[24rem] sm:w-[24rem]"
          style={{ background: "var(--ambient-auth-2)" }}
        />
        <div
          className="hidden sm:block animate-float-a absolute -bottom-28 left-1/3 h-80 w-80 rounded-full opacity-45 blur-3xl"
          style={{ background: "var(--ambient-auth-3)" }}
        />
        <svg
          className="hidden md:block absolute right-10 bottom-10 h-32 w-32 text-primary/10"
          viewBox="0 0 120 120"
          fill="none"
        >
          <circle cx="60" cy="60" r="52" stroke="currentColor" strokeWidth="1.5" strokeDasharray="6 6" />
          <circle cx="60" cy="60" r="30" fill="currentColor" opacity="0.45" />
        </svg>
      </div>
    );
  }

  if (variant === "tonal-peach") {
    return (
      <div
        aria-hidden="true"
        className={cn("pointer-events-none absolute inset-0 overflow-hidden rounded-[inherit]", className)}
      >
        <div
          className="animate-float-b absolute -top-10 -right-10 h-36 w-36 rounded-full opacity-60 blur-2xl"
          style={{ background: "var(--ambient-peach-1)" }}
        />
        <div
          className="hidden sm:block absolute -bottom-8 left-1/4 h-24 w-24 rounded-full opacity-40 blur-xl"
          style={{ background: "var(--ambient-peach-2)" }}
        />
      </div>
    );
  }

  if (variant === "empty") {
    return (
      <div
        aria-hidden="true"
        className={cn("pointer-events-none absolute inset-0 overflow-hidden rounded-[inherit]", className)}
      >
        <div
          className="absolute -top-12 left-1/2 h-36 w-56 -translate-x-1/2 rounded-full opacity-55 blur-2xl"
          style={{ background: "var(--ambient-empty-1)" }}
        />
        <div className="hidden sm:block absolute top-5 right-8 h-3 w-3 rounded-full bg-secondary/35" />
        <div className="hidden sm:block absolute bottom-6 left-10 h-2.5 w-2.5 rounded-full bg-primary/20" />
      </div>
    );
  }

  // Default: hero card ambient layered spheres & lighting
  return (
    <div
      aria-hidden="true"
      className={cn("pointer-events-none absolute inset-0 overflow-hidden rounded-[inherit]", className)}
    >
      <div
        className="animate-float-a absolute -top-16 -right-12 h-56 w-56 rounded-full opacity-55 blur-2xl"
        style={{ background: "var(--ambient-hero-1)" }}
      />
      <div
        className="animate-float-b absolute -bottom-20 left-1/4 h-52 w-52 rounded-full opacity-40 blur-3xl"
        style={{ background: "var(--ambient-hero-2)" }}
      />
      <div className="hidden sm:block absolute top-5 right-1/3 h-20 w-20 rounded-full border border-white/10" />
      <div className="hidden md:block absolute -right-6 bottom-12 h-28 w-28 rounded-full border border-white/10" />
    </div>
  );
}

export interface IsometricCommerce3DProps {
  variant?: "showcase" | "hero-mini";
  className?: string;
}

/**
 * Lightweight isometric 3D-style stacked cardboard boxes visual rendered via inline SVG
 * with gentle CSS float motion (no WebGL/GLB swap flash on refresh).
 */
export function IsometricCommerce3D({
  variant = "showcase",
  className,
}: IsometricCommerce3DProps) {
  return <CardboardBoxes3D variant={variant} className={className} />;
}
