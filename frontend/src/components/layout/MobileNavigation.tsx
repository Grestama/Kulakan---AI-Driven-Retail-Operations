"use client";

import * as React from "react";
import Link from "next/link";
import { BookOpen, ChevronDown, ChevronRight, LogOut } from "lucide-react";
import { cn } from "@/lib/utils/cn";
import { NavIcon } from "@/components/navigation/NavIcon";
import {
  isNavItemActive,
  NavigationItemLink,
  partitionNavigationItems,
} from "@/components/navigation/NavigationItemLink";
import { Drawer } from "@/components/feedback/Overlay";
import { UserRoleBadge } from "@/components/shared/BusinessComponents";
import { ThemeSwitcher } from "@/components/shared/ThemeSwitcher";
import { Avatar, Button } from "@/components/ui";
import type { NavigationItem } from "@/lib/permissions/rbac";
import type { AuthenticatedUser } from "@/types/auth";

export interface MobileNavigationProps {
  open: boolean;
  onClose: () => void;
  user: AuthenticatedUser;
  items: NavigationItem[];
  pathname: string;
  onRequestLogout: () => void;
}

export function MobileNavigation({
  open,
  onClose,
  user,
  items,
  pathname,
  onRequestLogout,
}: MobileNavigationProps) {
  const quickItems = items.slice(0, 4);
  const grouped = React.useMemo(
    () => partitionNavigationItems(items, pathname),
    [items, pathname],
  );
  const [optionalExpanded, setOptionalExpanded] = React.useState(
    grouped.optionalActive || grouped.core.length === 0,
  );

  React.useEffect(() => {
    if (grouped.optionalActive || grouped.core.length === 0) {
      setOptionalExpanded(true);
    }
  }, [grouped.optionalActive, grouped.core.length]);

  return (
    <>
      <Drawer open={open} onClose={onClose} title="Menu Kulakan" side="left">
        <div className="flex h-full flex-col justify-between gap-6">
          <nav aria-label="Menu navigasi mobile">
            {!grouped.hasScopedMain ? (
              <>
                <p className="mb-2 px-2 text-[11px] font-semibold uppercase tracking-wider text-text-muted">
                  Navigasi
                </p>
                <ul className="flex flex-col gap-1">
                  {items.map((item) => (
                    <li key={item.id}>
                      <NavigationItemLink item={item} pathname={pathname} onNavigate={onClose} />
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              <div className="flex flex-col gap-4">
                {grouped.core.length > 0 ? (
                  <div>
                    <p className="mb-1.5 px-2 text-[11px] font-semibold uppercase tracking-wider text-text-muted">
                      Alur Utama
                    </p>
                    <ul className="flex flex-col gap-1">
                      {grouped.core.map((item) => (
                        <li key={item.id}>
                          <NavigationItemLink
                            item={item}
                            pathname={pathname}
                            onNavigate={onClose}
                          />
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}

                {grouped.supporting.length > 0 ? (
                  <div>
                    <p className="mb-1.5 px-2 text-[11px] font-semibold uppercase tracking-wider text-text-muted">
                      Pendukung
                    </p>
                    <ul className="flex flex-col gap-1">
                      {grouped.supporting.map((item) => (
                        <li key={item.id}>
                          <NavigationItemLink
                            item={item}
                            pathname={pathname}
                            onNavigate={onClose}
                          />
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
                      className="mb-1.5 flex w-full cursor-pointer items-center justify-between rounded-xl px-2 py-1 text-[11px] font-semibold uppercase tracking-wider text-text-muted hover:bg-surface-subtle hover:text-text-primary"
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
                            <NavigationItemLink
                              item={item}
                              pathname={pathname}
                              onNavigate={onClose}
                            />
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
                        <NavigationItemLink
                          item={item}
                          pathname={pathname}
                          onNavigate={onClose}
                        />
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
            )}
          </nav>

          <div className="border-t border-border pt-4">
            {(user.role === "store_owner" ||
              user.role === "store_admin" ||
              user.role === "cashier") ? (
              <Link
                href="/guide"
                onClick={onClose}
                aria-current={pathname.startsWith("/guide") ? "page" : undefined}
                className={cn(
                  "mb-3 flex min-h-10 items-center gap-2.5 rounded-full border px-3.5 py-2 text-sm font-medium transition-colors",
                  pathname.startsWith("/guide")
                    ? "border-nav-active-border bg-nav-active-bg text-nav-active-fg font-semibold shadow-xs"
                    : "border-border-subtle bg-surface-subtle/60 text-text-secondary hover:border-primary-border hover:bg-primary-soft hover:text-primary",
                )}
              >
                <BookOpen className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>Panduan &amp; FAQ</span>
              </Link>
            ) : null}
            <ThemeSwitcher variant="compact" className="mb-3.5" />
            <div className="mb-3 flex items-center gap-3 rounded-xl border border-border bg-surface-subtle p-3">
              <Avatar name={user.full_name} size="md" />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold text-text-primary">
                  {user.full_name}
                </p>
                <p className="truncate text-xs text-text-muted">{user.email}</p>
                <div className="mt-1.5">
                  <UserRoleBadge role={user.role} />
                </div>
              </div>
            </div>
            <Button
              variant="outline"
              size="md"
              fullWidth
              onClick={() => {
                onClose();
                onRequestLogout();
              }}
              leftIcon={<LogOut className="h-4 w-4" />}
            >
              Keluar dari Akun
            </Button>
          </div>
        </div>
      </Drawer>

      {quickItems.length > 1 ? (
        <nav
          aria-label="Navigasi cepat bawah"
          className="fixed inset-x-0 bottom-0 z-30 border-t border-border bg-surface-topbar backdrop-blur-xs md:hidden"
        >
          <ul
            className="grid"
            style={{ gridTemplateColumns: `repeat(${quickItems.length}, minmax(0, 1fr))` }}
          >
            {quickItems.map((item) => {
              const active = isNavItemActive(item, pathname);
              return (
                <li key={item.id}>
                  <Link
                    href={item.href}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "flex min-h-14 flex-col items-center justify-center gap-0.5 px-1 py-1.5 text-[11px] font-medium transition-colors",
                      active ? "text-primary font-semibold" : "text-text-muted hover:text-text-primary",
                    )}
                  >
                    <span
                      className={cn(
                        "inline-flex h-7 w-12 items-center justify-center rounded-full transition-all duration-150",
                        active ? "bg-nav-active-bg text-nav-active-icon shadow-xs" : "bg-transparent",
                      )}
                    >
                      <NavIcon icon={item.icon} className="h-4 w-4 shrink-0" />
                    </span>
                    <span className="max-w-full truncate">{item.shortLabel}</span>
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>
      ) : null}
    </>
  );
}
