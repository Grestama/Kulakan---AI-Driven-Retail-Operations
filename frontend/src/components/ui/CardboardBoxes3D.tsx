"use client";

import * as React from "react";
import { cn } from "@/lib/utils/cn";

export interface CardboardBoxes3DProps {
  variant?: "showcase" | "hero-mini";
  /** Retained for backwards compatibility; no longer fetches an external GLB. */
  modelUrl?: string;
  className?: string;
}

/**
 * Crisp isometric stacked cardboard boxes artwork matching Kulakan's warm kraft
 * palette, rendered immediately with zero SSR/WebGL swap flash.
 */
function StackedBoxesIsometricSvg({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 200 190"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
      className={cn("h-full w-full drop-shadow-[0_14px_22px_rgba(18,26,38,0.34)]", className)}
    >
      <ellipse cx="100" cy="164" rx="64" ry="14" fill="#182230" fillOpacity="0.34" />
      {/* Bottom-left box */}
      <polygon points="74,88 112,106 74,124 36,106" fill="#DEB083" />
      <polygon points="36,106 74,124 74,160 36,142" fill="#C48F5E" />
      <polygon points="112,106 74,124 74,160 112,142" fill="#99683F" />
      <polygon points="69,90 79,95 62,118 52,113" fill="#EFE4D1" />
      {/* Bottom-right box */}
      <polygon points="128,94 164,111 128,128 92,111" fill="#D9A879" />
      <polygon points="92,111 128,128 128,162 92,145" fill="#BA8555" />
      <polygon points="164,111 128,128 128,162 164,145" fill="#8C5D36" />
      <polygon points="124,96 133,100 115,122 106,118" fill="#EAE0CC" />
      {/* Top-left box */}
      <polygon points="78,34 114,51 78,68 42,51" fill="#E8BE94" />
      <polygon points="42,51 78,68 78,104 42,87" fill="#CE9A6A" />
      <polygon points="114,51 78,68 78,104 114,87" fill="#A06E44" />
      <polygon points="92,40 100,44 65,61 57,57" fill="#F2E8D6" />
      {/* Top-center box */}
      <polygon points="118,58 152,74 118,90 84,74" fill="#E3B68B" />
      <polygon points="84,74 118,90 118,120 84,104" fill="#C99463" />
      <polygon points="152,74 118,90 118,120 152,104" fill="#98673E" />
      <polygon points="113,60 122,64 106,84 97,80" fill="#EFE4D1" />
    </svg>
  );
}

/**
 * Lightweight isometric 3D-style stacked cardboard boxes visual with gentle CSS
 * float motion (automatically disabled under `prefers-reduced-motion`).
 */
export function CardboardBoxes3D({
  variant = "hero-mini",
  className,
}: CardboardBoxes3DProps) {
  return (
    <div
      aria-hidden="true"
      className={cn(
        "pointer-events-none relative select-none",
        variant === "hero-mini"
          ? "h-40 w-44 sm:h-44 sm:w-52 lg:h-48 lg:w-56 shrink-0"
          : "mx-auto h-72 w-full max-w-[23rem] sm:h-80",
        className,
      )}
    >
      <div className="pointer-events-none absolute inset-0 flex items-center justify-center p-2">
        <StackedBoxesIsometricSvg className="animate-float-3d" />
      </div>
    </div>
  );
}
