"use client";

import { ChevronDown, LogOut, Menu, Settings } from "lucide-react";
import { useRouter } from "next/navigation";
import { hasAnyPermission, hasPermission } from "@/lib/permissions/rbac";
import {
  BrandLogo,
  NotificationIndicator,
  UserRoleBadge,
} from "@/components/shared/BusinessComponents";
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

export function Topbar({
  user,
  currentTitle,
  unreadNotifications,
  onOpenMobileMenu,
  onOpenNotifications,
  onRequestLogout,
}: TopbarProps) {
  const router = useRouter();
  const canReadNotifications = hasPermission(user, "notifications:read");
  const canOpenSettings = hasAnyPermission(user, [
    "notifications:manage",
    "users:manage",
    "audit:read",
  ]);

  const menuItems: DropdownMenuItem[] = [];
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
    <header className="sticky top-0 z-30 flex h-16 shrink-0 items-center justify-between gap-3 border-b border-border bg-surface/95 px-4 backdrop-blur-xs sm:px-6">
      <div className="flex min-w-0 items-center gap-3">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          aria-label="Buka menu navigasi"
          className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-lg border border-border bg-surface text-text-primary hover:bg-surface-subtle lg:hidden cursor-pointer"
        >
          <Menu className="h-5 w-5" aria-hidden="true" />
        </button>

        <div className="lg:hidden">
          <BrandLogo compact />
        </div>

        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-text-primary sm:text-base">
            {currentTitle}
          </p>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-2 sm:gap-3">
        {canReadNotifications ? (
          <NotificationIndicator
            unreadCount={unreadNotifications}
            onClick={onOpenNotifications}
          />
        ) : null}

        <DropdownMenu
          triggerLabel="Menu profil pengguna"
          trigger={
            <span className="inline-flex min-h-10 items-center gap-2 rounded-xl border border-border bg-surface px-2 py-1 hover:bg-surface-subtle">
              <Avatar name={user.full_name} size="sm" />
              <span className="hidden max-w-[9rem] flex-col text-left sm:flex">
                <span className="truncate text-xs font-semibold text-text-primary">
                  {user.full_name}
                </span>
                <span className="truncate text-[11px] text-text-muted">{user.email}</span>
              </span>
              <ChevronDown className="h-4 w-4 text-text-muted" aria-hidden="true" />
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
          items={menuItems}
        />
      </div>
    </header>
  );
}
