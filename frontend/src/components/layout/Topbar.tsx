"use client";

import * as React from "react";
import { BookOpen, ChevronDown, LogOut, Menu, Settings, UserCircle2, UserCog } from "lucide-react";
import { useRouter } from "next/navigation";
import { cn } from "@/lib/utils/cn";
import { canAccessRoute, hasPermission } from "@/lib/permissions/rbac";
import {
  BrandLogo,
  NotificationIndicator,
  UserRoleBadge,
} from "@/components/shared/BusinessComponents";
import { ThemeSwitcher } from "@/components/shared/ThemeSwitcher";
import { Avatar, DropdownMenu, type DropdownMenuItem } from "@/components/ui";
import type { AuthenticatedUser } from "@/types/auth";

export interface TopbarProps {
  user: AuthenticatedUser;
  currentTitle: string;
  unreadNotifications: number;
  onOpenMobileMenu: () => void;
  onOpenNotifications: () => void;
  onRequestLogout: () => void;
}

const SCROLL_ENTER_PX = 36;
const SCROLL_EXIT_PX = 10;

export function Topbar({
  user,
  currentTitle,
  unreadNotifications,
  onOpenMobileMenu,
  onOpenNotifications,
  onRequestLogout,
}: TopbarProps) {
  const router = useRouter();
  const [isScrolled, setIsScrolled] = React.useState(false);

  React.useEffect(() => {
    let rafId: number | null = null;
    const syncScrollState = () => {
      rafId = null;
      const y = window.scrollY;
      setIsScrolled((prev) => {
        if (!prev && y > SCROLL_ENTER_PX) return true;
        if (prev && y < SCROLL_EXIT_PX) return false;
        return prev;
      });
    };
    const onScroll = () => {
      if (rafId !== null) return;
      rafId = window.requestAnimationFrame(syncScrollState);
    };

    syncScrollState();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      window.removeEventListener("scroll", onScroll);
      if (rafId !== null) window.cancelAnimationFrame(rafId);
    };
  }, []);

  const canReadNotifications = hasPermission(user, "notifications:read");
  const canOpenSettings = canAccessRoute(user, "/settings");
  const canOpenTeam = canAccessRoute(user, "/team");

  const canOpenGuide =
    user.role === "store_owner" || user.role === "store_admin" || user.role === "cashier";

  const menuItems: DropdownMenuItem[] = [
    {
      id: "account",
      label: "Profil & Akun Saya",
      icon: <UserCircle2 className="h-4 w-4 text-text-muted" />,
      onSelect: () => router.push("/account"),
    },
  ];
  if (canOpenTeam) {
    menuItems.push({
      id: "team",
      label: user.role === "store_owner" ? "Manajemen Akun Akses" : "Kelola Kasir",
      icon: <UserCog className="h-4 w-4 text-text-muted" />,
      onSelect: () => router.push("/team"),
    });
  }
  if (canOpenGuide) {
    menuItems.push({
      id: "guide",
      label: "Panduan & FAQ",
      icon: <BookOpen className="h-4 w-4 text-text-muted" />,
      onSelect: () => router.push("/guide"),
    });
  }
  if (canOpenSettings) {
    menuItems.push({
      id: "settings",
      label: "Pengaturan Toko",
      icon: <Settings className="h-4 w-4 text-text-muted" />,
      onSelect: () => router.push("/settings"),
    });
  }
  menuItems.push({
    id: "logout",
    label: "Keluar",
    icon: <LogOut className="h-4 w-4" />,
    danger: true,
    onSelect: onRequestLogout,
  });

  return (
    <header className="pointer-events-none sticky top-3 z-30 mt-3 h-16 w-full shrink-0">
      <div className="mx-auto h-full w-full max-w-[82rem] px-4 sm:px-6 lg:px-8">
        <div
          className={cn(
            "pointer-events-auto relative mx-auto flex h-16 w-full origin-top items-center justify-between gap-3 rounded-full border px-2.5 shadow-sm backdrop-blur-md will-change-transform transition-[transform,background-color,border-color] duration-[380ms] ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none sm:pl-6 sm:pr-2.5",
            isScrolled
              ? "border-border-strong bg-surface/95 [transform:translate3d(0,-2px,0)_scale(0.96)] md:[transform:translate3d(0,-2px,0)_scale(0.945)] lg:[transform:translate3d(0,-2px,0)_scale(0.93)]"
              : "border-border bg-surface-topbar [transform:translate3d(0,0,0)_scale(1)]",
          )}
        >
          {/* Separate GPU opacity shadow layer avoids per-frame box-shadow repaint jitter */}
          <span
            aria-hidden="true"
            className={cn(
              "pointer-events-none absolute inset-0 -z-10 rounded-full shadow-md transition-opacity duration-[380ms] ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none",
              isScrolled ? "opacity-100" : "opacity-0",
            )}
          />

          <div className="flex min-w-0 items-center gap-2.5 sm:gap-3">
            <button
              type="button"
              onClick={onOpenMobileMenu}
              aria-label="Buka menu navigasi"
              className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-border bg-surface text-text-primary transition-colors hover:border-primary hover:bg-primary hover:text-primary-foreground lg:hidden cursor-pointer"
            >
              <Menu className="h-5 w-5" aria-hidden="true" />
            </button>

            <div className="lg:hidden">
              <BrandLogo compact />
            </div>

            <div className="flex min-w-0 items-center gap-2.5">
              <span
                aria-hidden="true"
                className="hidden h-2.5 w-2.5 shrink-0 rounded-full bg-secondary lg:inline-block"
              />
              <p className="truncate text-sm font-semibold tracking-tight text-text-primary sm:text-base">
                {currentTitle}
              </p>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-2 sm:gap-2.5">
            {canReadNotifications ? (
              <NotificationIndicator
                unreadCount={unreadNotifications}
                onClick={onOpenNotifications}
              />
            ) : null}

            <DropdownMenu
              triggerLabel="Menu profil pengguna"
              trigger={
                <span className="inline-flex min-h-10 items-center gap-2.5 rounded-full border border-border bg-surface py-1 pl-1.5 pr-3 shadow-[var(--shadow-xs)] transition-colors hover:border-primary hover:bg-primary-soft/70">
                  <Avatar name={user.full_name} src={user.avatar_url} size="sm" />
                  <span className="hidden max-w-[9.5rem] flex-col text-left sm:flex">
                    <span className="truncate text-xs font-semibold leading-tight text-text-primary">
                      {user.full_name}
                    </span>
                    <span className="truncate text-[11px] leading-tight text-text-muted">
                      {user.email}
                    </span>
                  </span>
                  <ChevronDown
                    className="h-4 w-4 text-text-muted transition-transform duration-150"
                    aria-hidden="true"
                  />
                </span>
              }
              header={
                <div>
                  <p className="truncate text-sm font-semibold text-text-primary">{user.full_name}</p>
                  <p className="truncate text-xs text-text-muted">{user.email}</p>
                  <div className="mt-2">
                    <UserRoleBadge role={user.role} />
                  </div>
                </div>
              }
              section={<ThemeSwitcher variant="compact" />}
              items={menuItems}
            />
          </div>
        </div>
      </div>
    </header>
  );
}
