"use client";

import Link from "next/link";
import { cn } from "@/lib/utils/cn";
import { NavIcon } from "@/components/navigation/NavIcon";
import type { NavIconKey, NavigationItem } from "@/lib/permissions/rbac";

const INACTIVE_ICON_COLORS: Partial<Record<NavIconKey, string>> = {
  dashboard: "text-secondary-hover-text",
  ocr: "text-secondary-hover-text",
  pos: "text-secondary-hover-text",
  inventory: "text-success",
  reports: "text-success",
  suppliers: "text-warning",
  shifts: "text-warning",
  products: "text-info",
  consignment: "text-info",
  transactions: "text-info",
  team: "text-primary",
  settings: "text-primary",
  supplier_portal: "text-secondary-hover-text",
  platform: "text-primary",
  account: "text-primary",
};

export function isNavItemActive(item: NavigationItem, pathname: string): boolean {
  const normalized = pathname.replace(/\/+$/, "") || "/";
  const prefixes = item.matchPrefixes ?? [item.href];
  return prefixes.some(
    (prefix) => normalized === prefix || normalized.startsWith(`${prefix}/`),
  );
}

export interface PartitionedNavigation {
  core: NavigationItem[];
  supporting: NavigationItem[];
  optional: NavigationItem[];
  other: NavigationItem[];
  hasScopedMain: boolean;
  optionalActive: boolean;
}

export function partitionNavigationItems(
  items: NavigationItem[],
  pathname: string,
): PartitionedNavigation {
  const core: NavigationItem[] = [];
  const supporting: NavigationItem[] = [];
  const optional: NavigationItem[] = [];
  const other: NavigationItem[] = [];

  for (const item of items) {
    if (item.scopeTier === "core") {
      core.push(item);
    } else if (item.scopeTier === "supporting") {
      supporting.push(item);
    } else if (item.scopeTier === "optional") {
      optional.push(item);
    } else {
      other.push(item);
    }
  }

  return {
    core,
    supporting,
    optional,
    other,
    hasScopedMain: core.length > 0 || supporting.length > 0 || optional.length > 0,
    optionalActive: optional.some((item) => isNavItemActive(item, pathname)),
  };
}

export function NavigationItemLink({
  item,
  pathname,
  onNavigate,
}: {
  item: NavigationItem;
  pathname: string;
  onNavigate?: () => void;
}) {
  const active = isNavItemActive(item, pathname);

  return (
    <Link
      href={item.href}
      onClick={onNavigate}
      aria-current={active ? "page" : undefined}
      className={cn(
        "group relative flex min-h-11 items-center gap-3 rounded-full border px-4 py-2.5 text-sm font-medium transition-[background-color,color,border-color] duration-150",
        active
          ? "border-nav-active-border bg-nav-active-bg text-nav-active-fg font-semibold shadow-sm hover:bg-surface hover:text-primary hover:border-primary"
          : "border-transparent text-text-secondary hover:border-primary-border hover:bg-primary-soft/80 hover:text-primary",
      )}
    >
      <NavIcon
        icon={item.icon}
        className={cn(
          "h-5 w-5 shrink-0 transition-colors duration-150",
          active
            ? "text-nav-active-icon group-hover:text-secondary"
            : cn(INACTIVE_ICON_COLORS[item.icon] ?? "text-primary", "group-hover:text-primary"),
        )}
      />
      <span className="truncate">{item.label}</span>
      {active ? (
        <span
          aria-hidden="true"
          className="ml-auto h-1.5 w-1.5 shrink-0 rounded-full bg-nav-active-icon"
        />
      ) : item.badgeText ? (
        <span className="ml-auto shrink-0 rounded-full border border-border-subtle bg-surface-subtle px-2 py-0.5 text-[10px] font-medium text-text-muted">
          {item.badgeText}
        </span>
      ) : null}
    </Link>
  );
}
