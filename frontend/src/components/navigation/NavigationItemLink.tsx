"use client";

import Link from "next/link";
import { cn } from "@/lib/utils/cn";
import { NavIcon } from "@/components/navigation/NavIcon";
import type { NavigationItem } from "@/lib/permissions/rbac";

export function isNavItemActive(item: NavigationItem, pathname: string): boolean {
  const normalized = pathname.replace(/\/+$/, "") || "/";
  const prefixes = item.matchPrefixes ?? [item.href];
  return prefixes.some(
    (prefix) => normalized === prefix || normalized.startsWith(`${prefix}/`),
  );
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
        "group flex min-h-11 items-center gap-3 rounded-full px-4 py-2.5 text-sm font-medium transition-all",
        active
          ? "bg-primary text-primary-foreground font-semibold shadow-xs"
          : "text-text-secondary hover:bg-primary-soft/75 hover:text-primary",
      )}
    >
      <NavIcon
        icon={item.icon}
        className={cn(
          "h-5 w-5 shrink-0 transition-colors",
          active ? "text-secondary" : "text-text-muted group-hover:text-primary",
        )}
      />
      <span className="truncate">{item.label}</span>
    </Link>
  );
}
