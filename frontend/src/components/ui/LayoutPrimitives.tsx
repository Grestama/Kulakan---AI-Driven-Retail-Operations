import * as React from "react";
import Link from "next/link";
import { ChevronRight } from "lucide-react";
import { cn } from "@/lib/utils/cn";

export type CardVariant = "surface" | "tonal-blue" | "tonal-yellow" | "hero";

export interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
  padding?: "none" | "sm" | "md" | "lg";
  variant?: CardVariant;
  interactive?: boolean;
  emphasis?: "default" | "strong";
}

const CARD_PADDING = {
  none: "",
  sm: "p-4",
  md: "p-5",
  lg: "p-6",
};

const CARD_VARIANTS: Record<CardVariant, string> = {
  surface: "border border-border bg-surface text-text-primary shadow-sm",
  "tonal-blue": "border border-primary-border bg-primary-soft/85 text-text-primary shadow-xs",
  "tonal-yellow": "border border-secondary-border bg-secondary-soft text-text-primary shadow-xs",
  hero: "border border-hero-border bg-primary bg-[image:var(--hero-gradient-rich)] text-hero-foreground shadow-md",
};

export function Card({
  padding = "md",
  variant = "surface",
  interactive = true,
  emphasis = "default",
  className,
  ...props
}: CardProps) {
  return (
    <div
      className={cn(
        "relative rounded-2xl sm:rounded-3xl",
        CARD_VARIANTS[variant],
        emphasis === "strong" &&
          (variant === "surface"
            ? "border-[3px] border-border-strong shadow-sm"
            : variant === "tonal-yellow"
              ? "border-[3px] border-secondary-border-strong"
              : variant === "tonal-blue"
                ? "border-[3px] border-primary"
                : "border-[3px] border-hero-border-strong"),
        interactive &&
          (variant === "tonal-yellow"
            ? "kulakan-card-interactive kulakan-card-pop-coral"
            : variant === "hero"
              ? "kulakan-card-interactive kulakan-card-pop-hero"
              : "kulakan-card-interactive"),
        CARD_PADDING[padding],
        className,
      )}
      {...props}
    />
  );
}

export interface KpiCardProps {
  label: string;
  value: React.ReactNode;
  subtitle?: React.ReactNode;
  icon?: React.ReactNode;
  iconTone?: "primary" | "secondary" | "success" | "warning" | "danger";
  footer?: React.ReactNode;
  variant?: CardVariant;
  className?: string;
}

const KPI_ICON_TONES = {
  primary: "bg-primary-soft text-primary border-primary-border/70",
  secondary: "bg-secondary-soft text-on-secondary-container border-secondary-border",
  success: "bg-success-soft text-success border-success-border",
  warning: "bg-warning-soft text-warning border-warning-border",
  danger: "bg-danger-soft text-danger border-danger-border",
};

/**
 * Reusable Material You KPI metric card with crisp tonal icon medallion & tactile hover lift.
 */
export function KpiCard({
  label,
  value,
  subtitle,
  icon,
  iconTone = "primary",
  footer,
  variant = "surface",
  className,
}: KpiCardProps) {
  return (
    <Card variant={variant} interactive className={cn("group flex flex-col justify-between", className)}>
      <div>
        <div className="flex items-center justify-between gap-2">
          <p className="text-[11px] font-bold uppercase tracking-wider text-text-secondary">{label}</p>
          {icon ? (
            <span
              aria-hidden="true"
              className={cn(
                "inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border transition-transform duration-200 ease-[var(--ease-spring-soft)] group-hover:scale-110",
                KPI_ICON_TONES[iconTone],
              )}
            >
              {icon}
            </span>
          ) : null}
        </div>
        <div className="mt-3 text-2xl font-bold tracking-tight tabular-nums text-text-primary sm:text-[1.65rem]">
          {value}
        </div>
        {subtitle ? <div className="mt-1.5 text-xs leading-relaxed text-text-secondary">{subtitle}</div> : null}
      </div>
      {footer ? <div className="mt-3.5 pt-2.5 border-t border-border-subtle">{footer}</div> : null}
    </Card>
  );
}

export interface TabOption<T extends string = string> {
  value: T;
  label: string;
  icon?: React.ReactNode;
  badge?: number | string;
}

export function Tabs<T extends string>({
  options,
  value,
  onChange,
  ariaLabel = "Navigasi tab",
  className,
}: {
  options: TabOption<T>[];
  value: T;
  onChange: (next: T) => void;
  ariaLabel?: string;
  className?: string;
}) {
  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      className={cn(
        "inline-flex max-w-full flex-nowrap items-center gap-1 overflow-x-auto rounded-full border-2 border-border bg-surface-subtle p-1 shadow-[var(--shadow-xs)] sm:flex-wrap sm:overflow-visible",
        className,
      )}
    >
      {options.map((opt) => {
        const active = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange(opt.value)}
            className={cn(
              "inline-flex min-h-9 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border-2 px-3.5 text-xs font-medium cursor-pointer select-none sm:text-sm",
              "transition-[background-color,color,border-color,transform,box-shadow] duration-150 active:scale-[0.98]",
              active
                ? "border-primary-outline bg-primary text-primary-foreground font-semibold shadow-xs"
                : "border-border bg-surface text-text-secondary hover:border-primary hover:bg-primary-soft hover:text-primary",
            )}
          >
            {opt.icon ? <span aria-hidden="true" className="shrink-0">{opt.icon}</span> : null}
            <span>{opt.label}</span>
            {opt.badge !== undefined ? (
              <span
                className={cn(
                  "rounded-full px-1.5 py-0.5 text-[10px] font-bold tabular-nums leading-none",
                  active
                    ? "bg-secondary text-secondary-foreground"
                    : "bg-surface-subtle text-text-secondary",
                )}
              >
                {opt.badge}
              </span>
            ) : null}
          </button>
        );
      })}
    </div>
  );
}

export function CardHeader({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("flex flex-col gap-1", className)} {...props} />;
}

export function CardTitle({ className, ...props }: React.HTMLAttributes<HTMLHeadingElement>) {
  return (
    <h3
      className={cn("text-base font-semibold tracking-tight text-text-primary", className)}
      {...props}
    />
  );
}

export function CardDescription({
  className,
  ...props
}: React.HTMLAttributes<HTMLParagraphElement>) {
  return <p className={cn("text-sm text-text-secondary", className)} {...props} />;
}

export function CardContent({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("mt-4", className)} {...props} />;
}

export function CardFooter({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "mt-4 flex flex-wrap items-center justify-end gap-2 border-t border-border pt-4",
        className,
      )}
      {...props}
    />
  );
}

export function Container({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn("mx-auto w-full max-w-[90rem] px-4 sm:px-6 lg:px-8", className)}
      {...props}
    />
  );
}

export interface BreadcrumbItem {
  label: string;
  href?: string;
}

export function Breadcrumb({
  items,
  className,
}: {
  items: BreadcrumbItem[];
  className?: string;
}) {
  if (items.length === 0) {
    return null;
  }
  return (
    <nav aria-label="Breadcrumb" className={cn("mb-2", className)}>
      <ol className="flex flex-wrap items-center gap-1.5 text-xs font-medium text-text-muted">
        {items.map((item, idx) => {
          const isLast = idx === items.length - 1;
          return (
            <li key={`${item.label}-${idx}`} className="inline-flex items-center gap-1.5">
              {idx > 0 ? (
                <ChevronRight className="h-3.5 w-3.5 shrink-0 text-border-strong" aria-hidden="true" />
              ) : null}
              {item.href && !isLast ? (
                <Link
                  href={item.href}
                  className="hover:text-primary transition-colors rounded px-0.5"
                >
                  {item.label}
                </Link>
              ) : (
                <span aria-current={isLast ? "page" : undefined} className="text-text-secondary font-semibold">
                  {item.label}
                </span>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

export interface PageHeaderProps {
  title: string;
  description?: string;
  breadcrumbs?: BreadcrumbItem[];
  badge?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}

export function PageHeader({
  title,
  description,
  breadcrumbs,
  badge,
  actions,
  className,
}: PageHeaderProps) {
  return (
    <header
      className={cn(
        "mb-5 flex flex-col gap-3.5 border-b border-border pb-4 lg:flex-row lg:items-end lg:justify-between",
        className,
      )}
    >
      <div className="min-w-0">
        {breadcrumbs && breadcrumbs.length > 0 ? <Breadcrumb items={breadcrumbs} /> : null}
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-xl font-bold tracking-tight text-text-primary sm:text-2xl">
            {title}
          </h1>
          {badge}
        </div>
        {description ? (
          <p className="mt-1 max-w-2xl text-xs leading-relaxed text-text-secondary sm:text-sm">
            {description}
          </p>
        ) : null}
      </div>
      {actions ? (
        <div className="flex w-full shrink-0 flex-wrap items-center gap-2 lg:w-auto lg:justify-end">
          {actions}
        </div>
      ) : null}
    </header>
  );
}

export interface SectionHeaderProps {
  title: string;
  description?: string;
  actions?: React.ReactNode;
  className?: string;
}

export function SectionHeader({
  title,
  description,
  actions,
  className,
}: SectionHeaderProps) {
  return (
    <div
      className={cn(
        "mb-3 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between",
        className,
      )}
    >
      <div>
        <h2 className="text-base font-semibold tracking-tight text-text-primary">{title}</h2>
        {description ? <p className="text-xs text-text-secondary">{description}</p> : null}
      </div>
      {actions ? <div className="flex items-center gap-2">{actions}</div> : null}
    </div>
  );
}
