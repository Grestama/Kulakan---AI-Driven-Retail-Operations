"use client";

import * as React from "react";
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Circle,
  Info,
} from "lucide-react";
import { cn } from "@/lib/utils/cn";
import { getInitials } from "@/lib/utils/format";
import type { SemanticTone } from "@/styles/tokens";

const TONE_CLASSES: Record<SemanticTone, string> = {
  success: "bg-success-soft text-success border-success-border",
  warning: "bg-warning-soft text-warning border-warning-border",
  danger: "bg-danger-soft text-danger border-danger-border",
  info: "bg-info-soft text-info border-info-border",
  neutral: "bg-neutral-soft text-neutral border-neutral-border",
};

const TONE_ICON_MAP: Record<SemanticTone, React.ComponentType<{ className?: string }>> = {
  success: CheckCircle2,
  warning: AlertTriangle,
  danger: AlertCircle,
  info: Info,
  neutral: Circle,
};

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  tone?: SemanticTone;
  size?: "sm" | "md";
}

export function Badge({
  tone = "neutral",
  size = "sm",
  className,
  children,
  ...props
}: BadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border-2 font-semibold whitespace-nowrap",
        size === "sm" ? "px-2.5 py-0.5 text-xs" : "px-3 py-1 text-sm",
        TONE_CLASSES[tone],
        className,
      )}
      {...props}
    >
      {children}
    </span>
  );
}

export interface StatusBadgeProps extends Omit<BadgeProps, "children"> {
  label: string;
  showIcon?: boolean;
}

export function StatusBadge({
  tone = "neutral",
  label,
  showIcon = true,
  size = "sm",
  className,
  ...props
}: StatusBadgeProps) {
  const Icon = TONE_ICON_MAP[tone];
  return (
    <Badge tone={tone} size={size} className={className} {...props}>
      {showIcon ? <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" /> : null}
      <span>{label}</span>
    </Badge>
  );
}

export interface AvatarProps {
  name: string;
  src?: string | null;
  size?: "sm" | "md" | "lg";
  className?: string;
}

const AVATAR_SIZES = {
  sm: "h-8 w-8 text-xs",
  md: "h-9 w-9 text-sm",
  lg: "h-11 w-11 text-base",
};

export function Avatar({ name, src, size = "md", className }: AvatarProps) {
  const [imgFailed, setImgFailed] = React.useState(false);

  React.useEffect(() => {
    setImgFailed(false);
  }, [src]);

  const showImage = Boolean(src && src.startsWith("https://") && !imgFailed);

  return (
    <span
      aria-hidden="true"
      className={cn(
        "inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full bg-primary-soft text-primary font-semibold border border-primary-border select-none",
        AVATAR_SIZES[size],
        className,
      )}
    >
      {showImage ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={src ?? undefined}
          alt=""
          referrerPolicy="no-referrer"
          className="h-full w-full object-cover"
          onError={() => setImgFailed(true)}
        />
      ) : (
        getInitials(name)
      )}
    </span>
  );
}

export interface TooltipProps {
  content: string;
  children: React.ReactNode;
  className?: string;
}

export function Tooltip({ content, children, className }: TooltipProps) {
  const tooltipId = React.useId();
  return (
    <span className={cn("group relative inline-flex items-center", className)}>
      <span aria-describedby={tooltipId} className="inline-flex items-center">
        {children}
      </span>
      <span
        id={tooltipId}
        role="tooltip"
        className="pointer-events-none invisible absolute bottom-full left-1/2 z-50 mb-2 -translate-x-1/2 translate-y-1 whitespace-nowrap rounded-xl bg-tooltip-bg px-3 py-1.5 text-xs font-medium text-tooltip-fg ring-1 ring-tooltip-border opacity-0 shadow-md transition-[opacity,transform] duration-150 group-hover:visible group-hover:translate-y-0 group-hover:opacity-100 group-focus-within:visible group-focus-within:translate-y-0 group-focus-within:opacity-100"
      >
        {content}
      </span>
    </span>
  );
}

export interface DividerProps {
  label?: string;
  className?: string;
}

export function Divider({ label, className }: DividerProps) {
  if (!label) {
    return <hr className={cn("border-0 border-t border-border", className)} />;
  }
  return (
    <div className={cn("flex items-center gap-3", className)} role="separator">
      <span className="h-[2px] flex-1 rounded-full bg-border" />
      <span className="text-xs font-medium text-text-muted">{label}</span>
      <span className="h-[2px] flex-1 rounded-full bg-border" />
    </div>
  );
}
