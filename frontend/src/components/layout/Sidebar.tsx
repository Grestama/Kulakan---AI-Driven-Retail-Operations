"use client";

import * as React from "react";
import Link from "next/link";
import { BookOpen, ChevronDown, ChevronRight, LogOut } from "lucide-react";
import { getRoleLandingRoute, type NavigationItem } from "@/lib/permissions/rbac";
import {
  NavigationItemLink,
  partitionNavigationItems,
} from "@/components/navigation/NavigationItemLink";
import { BrandLogo, UserRoleBadge } from "@/components/shared/BusinessComponents";
import { Avatar, Button } from "@/components/ui";
import type { AuthenticatedUser } from "@/types/auth";

export interface SidebarProps {
  user: AuthenticatedUser;
  items: NavigationItem[];
  pathname: string;
  onRequestLogout: () => void;
}

export function Sidebar({ user, items, pathname, onRequestLogout }: SidebarProps) {
  const homeHref = getRoleLandingRoute(user);
  const isGuideActive = pathname === "/guide" || pathname.startsWith("/guide/");
  const canViewGuide =
    user.role === "store_owner" || user.role === "store_admin" || user.role === "cashier";
  const grouped = React.useMemo(
    () => partitionNavigationItems(items, pathname),
    [items, pathname],
  );
  const shouldDefaultOpenOptional = grouped.optionalActive || grouped.core.length === 0;
  const [optionalExpanded, setOptionalExpanded] = React.useState(shouldDefaultOpenOptional);

  React.useEffect(() => {
    if (grouped.optionalActive || grouped.core.length === 0) {
      setOptionalExpanded(true);
    }
  }, [grouped.optionalActive, grouped.core.length]);

  return (
    <aside
      aria-label="Navigasi utama"
      className="hidden lg:fixed lg:inset-y-3 lg:left-3 lg:z-40 lg:flex lg:w-[16rem] lg:flex-col rounded-3xl border border-border bg-surface-sidebar shadow-sm"
    >
      <div className="flex h-16 shrink-0 items-center border-b border-border/80 px-5">
        <Link href={homeHref} aria-label="Beranda Kulakan" className="transition-opacity hover:opacity-90">
          <BrandLogo />
        </Link>
      </div>

      <nav className="flex-1 overflow-y-auto px-3 py-4" aria-label="Menu aplikasi">
        {!grouped.hasScopedMain ? (
          <>
            <p className="mb-2.5 px-3 text-[11px] font-semibold uppercase tracking-wider text-text-muted">
              Navigasi
            </p>
            <ul className="flex flex-col gap-1.5">
              {items.map((item) => (
                <li key={item.id}>
                  <NavigationItemLink item={item} pathname={pathname} />
                </li>
              ))}
            </ul>
          </>
        ) : (
          <div className="flex flex-col gap-4">
            {grouped.core.length > 0 ? (
              <div>
                <p className="mb-2 px-3 text-[11px] font-semibold uppercase tracking-wider text-text-muted">
                  Alur Utama
                </p>
                <ul className="flex flex-col gap-1">
                  {grouped.core.map((item) => (
                    <li key={item.id}>
                      <NavigationItemLink item={item} pathname={pathname} />
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}

            {grouped.supporting.length > 0 ? (
              <div>
                <p className="mb-2 px-3 text-[11px] font-semibold uppercase tracking-wider text-text-muted">
                  Pendukung
                </p>
                <ul className="flex flex-col gap-1">
                  {grouped.supporting.map((item) => (
                    <li key={item.id}>
                      <NavigationItemLink item={item} pathname={pathname} />
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}

            {grouped.optional.length > 0 ? (
              <div className="border-t border-border/70 pt-3">
                <button
                  type="button"
                  aria-expanded={optionalExpanded}
                  onClick={() => setOptionalExpanded((prev) => !prev)}
                  className="mb-1.5 flex w-full cursor-pointer items-center justify-between rounded-xl px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-text-muted transition-colors hover:bg-surface-subtle hover:text-text-primary"
                >
                  <span>Modul Opsional ({grouped.optional.length})</span>
                  {optionalExpanded ? (
                    <ChevronDown className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  ) : (
                    <ChevronRight className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  )}
                </button>
                {optionalExpanded ? (
                  <ul className="flex flex-col gap-1">
                    {grouped.optional.map((item) => (
                      <li key={item.id}>
                        <NavigationItemLink item={item} pathname={pathname} />
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
            ) : null}

            {grouped.other.length > 0 ? (
              <ul className="flex flex-col gap-1">
                {grouped.other.map((item) => (
                  <li key={item.id}>
                    <NavigationItemLink item={item} pathname={pathname} />
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        )}
      </nav>

      <div className="shrink-0 border-t border-border p-3.5">
        {canViewGuide ? (
          <Link
            href="/guide"
            aria-current={isGuideActive ? "page" : undefined}
            className={`mb-2.5 flex min-h-10 items-center gap-2.5 rounded-full border-2 px-3.5 py-2 text-sm font-semibold transition-[background-color,color,border-color,transform] duration-150 active:scale-[0.98] ${
              isGuideActive
                ? "border-nav-active-border bg-nav-active-bg text-nav-active-fg shadow-xs"
                : "border-secondary-border/80 bg-secondary-soft/65 text-on-secondary-container hover:border-secondary-outline hover:bg-secondary hover:text-secondary-foreground"
            }`}
          >
            <BookOpen
              className={`h-4 w-4 shrink-0 ${
                isGuideActive ? "text-nav-active-icon" : "text-secondary-hover-text"
              }`}
              aria-hidden="true"
            />
            <span className="truncate">Panduan &amp; FAQ</span>
          </Link>
        ) : null}
        <div className="kulakan-card-interactive mb-3 flex items-center gap-2.5 rounded-2xl border border-border-subtle bg-surface-subtle p-2.5">
          <Avatar name={user.full_name} size="sm" />
          <div className="min-w-0 flex-1">
            <p className="truncate text-xs font-semibold text-text-primary">{user.full_name}</p>
            <div className="mt-1">
              <UserRoleBadge role={user.role} />
            </div>
          </div>
        </div>
        <Button
          variant="outline"
          size="sm"
          fullWidth
          onClick={onRequestLogout}
          leftIcon={<LogOut className="h-4 w-4" />}
        >
          Keluar
        </Button>
      </div>
    </aside>
  );
}
