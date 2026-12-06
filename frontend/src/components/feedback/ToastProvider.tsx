"use client";

import * as React from "react";
import { AlertCircle, AlertTriangle, CheckCircle2, Info, X } from "lucide-react";
import { cn } from "@/lib/utils/cn";
import type { SemanticTone } from "@/styles/tokens";

export interface ToastPayload {
  tone?: SemanticTone;
  title: string;
  message?: string;
  durationMs?: number;
}

interface ToastItem extends ToastPayload {
  id: string;
  tone: SemanticTone;
}

interface ToastContextValue {
  pushToast: (payload: ToastPayload) => void;
  dismissToast: (id: string) => void;
}

const ToastContext = React.createContext<ToastContextValue | null>(null);

const TOAST_STYLES: Record<SemanticTone, string> = {
  success: "border-success-border bg-surface-overlay text-text-primary",
  warning: "border-warning-border bg-surface-overlay text-text-primary",
  danger: "border-danger-border bg-surface-overlay text-text-primary",
  info: "border-info-border bg-surface-overlay text-text-primary",
  neutral: "border-border bg-surface-overlay text-text-primary",
};

const TOAST_ICON_STYLES: Record<SemanticTone, string> = {
  success: "text-success",
  warning: "text-warning",
  danger: "text-danger",
  info: "text-info",
  neutral: "text-neutral",
};

const TOAST_ICONS: Record<SemanticTone, React.ComponentType<{ className?: string }>> = {
  success: CheckCircle2,
  warning: AlertTriangle,
  danger: AlertCircle,
  info: Info,
  neutral: Info,
};

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = React.useState<ToastItem[]>([]);
  const timersRef = React.useRef<Map<string, ReturnType<typeof setTimeout>>>(new Map());

  const dismissToast = React.useCallback((id: string) => {
    const existingTimer = timersRef.current.get(id);
    if (existingTimer) {
      clearTimeout(existingTimer);
      timersRef.current.delete(id);
    }
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const pushToast = React.useCallback(
    (payload: ToastPayload) => {
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      const tone: SemanticTone = payload.tone ?? "info";
      const durationMs = payload.durationMs ?? 5000;

      setToasts((prev) => [...prev.slice(-3), { ...payload, id, tone }]);

      if (durationMs > 0) {
        const timer = setTimeout(() => {
          dismissToast(id);
        }, durationMs);
        timersRef.current.set(id, timer);
      }
    },
    [dismissToast],
  );

  React.useEffect(() => {
    const timers = timersRef.current;
    return () => {
      for (const timer of timers.values()) {
        clearTimeout(timer);
      }
      timers.clear();
    };
  }, []);

  const value = React.useMemo(
    () => ({ pushToast, dismissToast }),
    [pushToast, dismissToast],
  );

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div
        aria-live="polite"
        aria-label="Notifikasi singkat"
        className="pointer-events-none fixed right-4 bottom-4 left-4 z-[80] flex flex-col items-end gap-2.5 sm:left-auto sm:w-full sm:max-w-sm"
      >
        {toasts.map((toast) => {
          const Icon = TOAST_ICONS[toast.tone];
          return (
            <div
              key={toast.id}
              role={toast.tone === "danger" ? "alert" : "status"}
              className={cn(
                "animate-toast-in pointer-events-auto flex w-full items-start gap-3 rounded-2xl border p-3.5 shadow-md",
                TOAST_STYLES[toast.tone],
              )}
            >
              <Icon
                className={cn("mt-0.5 h-5 w-5 shrink-0", TOAST_ICON_STYLES[toast.tone])}
                aria-hidden="true"
              />
              <div className="min-w-0 flex-1">
                <p className="text-sm font-semibold text-text-primary">{toast.title}</p>
                {toast.message ? (
                  <p className="mt-0.5 text-xs leading-relaxed text-text-secondary">
                    {toast.message}
                  </p>
                ) : null}
              </div>
              <button
                type="button"
                onClick={() => dismissToast(toast.id)}
                aria-label="Tutup notifikasi"
                className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-text-muted hover:bg-surface-subtle hover:text-text-primary cursor-pointer"
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const ctx = React.useContext(ToastContext);
  if (!ctx) {
    throw new Error("useToast must be used within ToastProvider");
  }
  return ctx;
}
