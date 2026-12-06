import * as React from "react";
import { AlertCircle, AlertTriangle, CheckCircle2, Info, X } from "lucide-react";
import { cn } from "@/lib/utils/cn";
import { UX_FEEDBACK_CATALOG } from "@/lib/api/error-normalizer";
import type { SemanticTone } from "@/styles/tokens";
import type { UxFeedbackScenario } from "@/types/api";

const ALERT_STYLES: Record<SemanticTone, string> = {
  success: "border-success-border bg-success-soft text-success",
  warning: "border-warning-border bg-warning-soft text-warning",
  danger: "border-danger-border bg-danger-soft text-danger",
  info: "border-info-border bg-info-soft text-info",
  neutral: "border-neutral-border bg-neutral-soft text-neutral",
};

const ALERT_ICONS: Record<SemanticTone, React.ComponentType<{ className?: string }>> = {
  success: CheckCircle2,
  warning: AlertTriangle,
  danger: AlertCircle,
  info: Info,
  neutral: Info,
};

export interface AlertProps {
  tone?: SemanticTone;
  title?: string;
  message: string;
  nextStep?: string;
  action?: React.ReactNode;
  onDismiss?: () => void;
  className?: string;
}

export function Alert({
  tone = "info",
  title,
  message,
  nextStep,
  action,
  onDismiss,
  className,
}: AlertProps) {
  const Icon = ALERT_ICONS[tone];
  const isErrorRole = tone === "danger" || tone === "warning";

  return (
    <div
      role={isErrorRole ? "alert" : "status"}
      className={cn(
        "kulakan-container-pop flex items-start gap-3 rounded-2xl border px-4 py-3.5 text-sm",
        ALERT_STYLES[tone],
        className,
      )}
    >
      <Icon className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        {title ? <p className="font-semibold leading-snug">{title}</p> : null}
        <p className={cn("leading-relaxed", title && "mt-0.5")}>{message}</p>
        {nextStep ? (
          <p className="mt-1.5 text-xs font-medium opacity-90">Langkah lanjut: {nextStep}</p>
        ) : null}
        {action ? <div className="mt-3">{action}</div> : null}
      </div>
      {onDismiss ? (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Tutup pesan"
          className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md opacity-75 hover:opacity-100 cursor-pointer"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      ) : null}
    </div>
  );
}

/**
 * Renders standardized Indonesian operational feedback from PRD page 55.
 */
export function ScenarioAlert({
  scenario,
  action,
  onDismiss,
  className,
}: {
  scenario: UxFeedbackScenario;
  action?: React.ReactNode;
  onDismiss?: () => void;
  className?: string;
}) {
  const guidance = UX_FEEDBACK_CATALOG[scenario];
  return (
    <Alert
      tone={guidance.tone}
      title={guidance.title}
      message={guidance.message}
      nextStep={guidance.nextStep}
      action={action}
      onDismiss={onDismiss}
      className={className}
    />
  );
}
