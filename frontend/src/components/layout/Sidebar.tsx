"use client";

import Link from "next/link";
import { LogOut } from "lucide-react";
import { getRoleLandingRoute, type NavigationItem } from "@/lib/permissions/rbac";
import { NavigationItemLink } from "@/components/navigation/NavigationItemLink";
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
      </nav>

      <div className="shrink-0 border-t border-border p-3.5">
        <div className="kulakan-card-interactive mb-3 flex items-center gap-2.5 rounded-2xl border border-border bg-surface-subtle p-2.5">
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
