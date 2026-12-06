"use client";

import * as React from "react";
import { Check, Monitor, Moon, Sun } from "lucide-react";
import { cn } from "@/lib/utils/cn";
import { useTheme, type ThemePreference } from "@/features/theme/ThemeProvider";

const THEME_OPTIONS: Array<{
  value: ThemePreference;
  label: string;
  shortLabel: string;
  description: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  {
    value: "light",
    label: "Mode Terang",
    shortLabel: "Terang",
    description: "Tampilan siang Material You (Nordic Slate & Coral) bawaan Kulakan.",
    icon: Sun,
  },
  {
    value: "dark",
    label: "Mode Gelap",
    shortLabel: "Gelap",
    description: "Tampilan malam bernuansa dark slate yang tenang & nyaman untuk mata.",
    icon: Moon,
  },
  {
    value: "system",
    label: "Ikuti Sistem",
    shortLabel: "Sistem",
    description: "Menyesuaikan otomatis dengan preferensi tema perangkat Anda.",
    icon: Monitor,
  },
];

export interface ThemeSwitcherProps {
  /**
   * - `compact`: sleek 3-pill segmented selector for Topbar profile menu & mobile drawer.
   * - `cards`: rich Material You 3-card preview selector for Settings page.
   */
  variant?: "compact" | "cards";
  onThemeChange?: (next: ThemePreference) => void;
  className?: string;
}

function ThemeMiniPreview({ mode }: { mode: ThemePreference }) {
  if (mode === "light") {
    return (
      <div
        aria-hidden="true"
        className="flex h-16 w-full overflow-hidden rounded-xl border-2 border-[#8a9bb0] bg-[#f3f4f7] p-1.5 gap-1.5"
      >
        <div className="w-5 shrink-0 rounded-md bg-white border border-[#8a9bb0] p-0.5 flex flex-col gap-0.5">
          <span className="h-1.5 w-full rounded-full bg-[#39455b]" />
          <span className="h-1 w-3/4 rounded-full bg-[#b1bfd0]" />
          <span className="h-1 w-3/4 rounded-full bg-[#b1bfd0]" />
        </div>
        <div className="flex-1 flex flex-col gap-1">
          <div className="h-6 rounded-md bg-[#485d72] px-1.5 py-1 flex items-center justify-between">
            <span className="h-1.5 w-8 rounded-full bg-white/90" />
            <span className="h-2 w-4 rounded-full bg-[#f08f5c]" />
          </div>
          <div className="grid grid-cols-2 gap-1 flex-1">
            <span className="rounded-md bg-white border border-[#b1bfd0]" />
            <span className="rounded-md bg-[#fdf1ea] border border-[#df8654]" />
          </div>
        </div>
      </div>
    );
  }

  if (mode === "dark") {
    return (
      <div
        aria-hidden="true"
        className="flex h-16 w-full overflow-hidden rounded-xl border-2 border-[#556a84] bg-[#111720] p-1.5 gap-1.5"
      >
        <div className="w-5 shrink-0 rounded-md bg-[#151d28] border border-[#556a84] p-0.5 flex flex-col gap-0.5">
          <span className="h-1.5 w-full rounded-full bg-[#9ab4cf]" />
          <span className="h-1 w-3/4 rounded-full bg-[#38485e]" />
          <span className="h-1 w-3/4 rounded-full bg-[#38485e]" />
        </div>
        <div className="flex-1 flex flex-col gap-1">
          <div className="h-6 rounded-md bg-[#253347] border border-[#5a718e] px-1.5 py-1 flex items-center justify-between">
            <span className="h-1.5 w-8 rounded-full bg-[#e8edf4]/90" />
            <span className="h-2 w-4 rounded-full bg-[#e99668]" />
          </div>
          <div className="grid grid-cols-2 gap-1 flex-1">
            <span className="rounded-md bg-[#1b2432] border border-[#556a84]" />
            <span className="rounded-md bg-[#2e221d] border border-[#c2744a]" />
          </div>
        </div>
      </div>
    );
  }

  return (
    <div
      aria-hidden="true"
      className="relative flex h-16 w-full overflow-hidden rounded-xl border-2 border-border"
    >
      <div className="flex-1 bg-[#f3f4f7] p-1.5 flex flex-col gap-1">
        <div className="h-5 rounded-md bg-[#485d72] flex items-center px-1">
          <span className="h-1.5 w-5 rounded-full bg-[#f08f5c]" />
        </div>
        <div className="flex-1 rounded-md bg-white border border-[#8a9bb0]" />
      </div>
      <div className="flex-1 bg-[#111720] p-1.5 flex flex-col gap-1 border-l border-border">
        <div className="h-5 rounded-md bg-[#253347] flex items-center px-1">
          <span className="h-1.5 w-5 rounded-full bg-[#e99668]" />
        </div>
        <div className="flex-1 rounded-md bg-[#1b2432] border border-[#556a84]" />
      </div>
    </div>
  );
}

export function ThemeSwitcher({
  variant = "compact",
  onThemeChange,
  className,
}: ThemeSwitcherProps) {
  const { theme, resolvedTheme, setTheme } = useTheme();

  const handleSelect = (next: ThemePreference) => {
    setTheme(next);
    onThemeChange?.(next);
  };

  if (variant === "cards") {
    return (
      <div className={cn("flex flex-col gap-3", className)}>
        <div
          role="radiogroup"
          aria-label="Pilihan tema tampilan aplikasi"
          className="grid grid-cols-1 gap-3.5 sm:grid-cols-3"
        >
          {THEME_OPTIONS.map((opt) => {
            const Icon = opt.icon;
            const selected = theme === opt.value;
            return (
              <button
                key={opt.value}
                type="button"
                role="radio"
                aria-checked={selected}
                onClick={() => handleSelect(opt.value)}
                className={cn(
                  "kulakan-card-interactive group flex flex-col gap-3 rounded-2xl border p-3.5 text-left cursor-pointer",
                  selected
                    ? "border-primary bg-primary-soft/80 shadow-sm"
                    : "border-border bg-surface hover:border-primary-border hover:bg-surface-subtle/60",
                )}
              >
                <ThemeMiniPreview mode={opt.value} />
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      aria-hidden="true"
                      className={cn(
                        "inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border-2",
                        selected
                          ? "border-nav-active-border bg-nav-active-bg text-nav-active-icon"
                          : "border-border-subtle bg-surface-subtle text-text-secondary",
                      )}
                    >
                      <Icon className="h-3.5 w-3.5" />
                    </span>
                    <span className="text-sm font-semibold text-text-primary">{opt.label}</span>
                  </div>
                  {selected ? (
                    <span
                      aria-hidden="true"
                      className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-secondary text-secondary-foreground"
                    >
                      <Check className="h-3 w-3 stroke-[3]" />
                    </span>
                  ) : null}
                </div>
                <p className="text-xs leading-relaxed text-text-secondary">{opt.description}</p>
              </button>
            );
          })}
        </div>
        <p className="text-xs text-text-muted">
          Tema aktif saat ini:{" "}
          <strong className="text-text-primary">
            {resolvedTheme === "dark" ? "Gelap (Dark Mode)" : "Terang (Light Mode)"}
          </strong>
          {theme === "system" ? " — mengikuti preferensi perangkat secara otomatis." : "."}{" "}
          Pilihan disimpan lokal di browser dan tetap bertahan setelah refresh atau logout.
        </p>
      </div>
    );
  }

  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-text-muted">
        <span>Tema Tampilan</span>
        <span className="font-medium normal-case tracking-normal text-text-secondary">
          {resolvedTheme === "dark" ? "Gelap" : "Terang"}
        </span>
      </div>
      <div
        role="group"
        aria-label="Pilih tema tampilan"
        className="grid grid-cols-3 gap-1 rounded-full border-2 border-border bg-surface-subtle p-1"
      >
        {THEME_OPTIONS.map((opt) => {
          const Icon = opt.icon;
          const active = theme === opt.value;
          return (
            <button
              key={opt.value}
              type="button"
              aria-pressed={active}
              onClick={() => handleSelect(opt.value)}
              className={cn(
                "inline-flex min-h-8 items-center justify-center gap-1 rounded-full px-2 text-xs font-medium transition-all duration-150 cursor-pointer",
                active
                  ? "border-2 border-nav-active-border bg-nav-active-bg text-nav-active-fg font-semibold shadow-xs"
                  : "border-2 border-transparent text-text-secondary hover:bg-surface hover:text-text-primary",
              )}
            >
              <Icon
                className={cn("h-3.5 w-3.5 shrink-0", active && "text-nav-active-icon")}
                aria-hidden="true"
              />
              <span className="truncate">{opt.shortLabel}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
