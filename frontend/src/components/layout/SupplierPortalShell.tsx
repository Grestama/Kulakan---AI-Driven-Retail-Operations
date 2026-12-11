"use client";

import * as React from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  ChevronDown,
  ClipboardCheck,
  HandCoins,
  LayoutDashboard,
  LogOut,
  Package,
  QrCode,
  TrendingUp,
} from "lucide-react";
import { useAuth } from "@/features/auth/AuthProvider";
import { ProtectedRoute } from "@/features/auth/RouteGuard";
import { NotificationDrawer } from "@/features/notifications/NotificationDrawer";
import { hasPermission } from "@/lib/permissions/rbac";
import {
  hasActiveUnreadCountProvider,
  UNREAD_COUNT_SYNC_EVENT,
} from "@/lib/notifications/unreadSync";
import { notificationService } from "@/services/notification.service";
import { cn } from "@/lib/utils/cn";
import {
  BrandLogo,
  NotificationIndicator,
  UserRoleBadge,
} from "@/components/shared/BusinessComponents";
import { ThemeSwitcher } from "@/components/shared/ThemeSwitcher";
import { NavigationProgressBar } from "@/components/navigation/NavigationProgressBar";
import { ConfirmationDialog } from "@/components/feedback/Overlay";
import { Avatar, DropdownMenu } from "@/components/ui";

export type SupplierPortalSection =
  | "ringkasan"
  | "produk"
  | "titipan"
  | "penjualan"
  | "bagi-hasil"
  | "profil-qr";

export interface SupplierNavItem {
  readonly id: SupplierPortalSection;
  readonly index: string;
  readonly label: string;
  readonly shortLabel: string;
  readonly icon: React.ComponentType<{ className?: string; "aria-hidden"?: boolean }>;
}

/**
 * Simplified 6-section Supplier Tracking Portal navigation (Phase 13 Subphase 13.2 B).
 * Strictly excludes all UMKM store-administration menus (POS, OCR, Expenses, Users, Audit).
 */
export const SUPPLIER_PORTAL_NAV_ITEMS: readonly SupplierNavItem[] = [
  {
    id: "ringkasan",
    index: "01",
    label: "Ringkasan",
    shortLabel: "Ringkas",
    icon: LayoutDashboard,
  },
  {
    id: "produk",
    index: "02",
    label: "Produk Saya",
    shortLabel: "Produk",
    icon: Package,
  },
  {
    id: "titipan",
    index: "03",
    label: "Riwayat Titipan",
    shortLabel: "Titipan",
    icon: ClipboardCheck,
  },
  {
    id: "penjualan",
    index: "04",
    label: "Penjualan & Stok",
    shortLabel: "Stok",
    icon: TrendingUp,
  },
  {
    id: "bagi-hasil",
    index: "05",
    label: "Bagi Hasil",
    shortLabel: "Hasil",
    icon: HandCoins,
  },
  {
    id: "profil-qr",
    index: "06",
    label: "Profil & QR",
    shortLabel: "QR",
    icon: QrCode,
  },
];

const VALID_SECTIONS = new Set<string>(SUPPLIER_PORTAL_NAV_ITEMS.map((i) => i.id));

interface SupplierPortalNavContextValue {
  activeSection: SupplierPortalSection;
  setActiveSection: (section: SupplierPortalSection) => void;
}

const SupplierPortalNavContext = React.createContext<SupplierPortalNavContextValue>({
  activeSection: "ringkasan",
  setActiveSection: () => {},
});

export function useSupplierPortalNav(): SupplierPortalNavContextValue {
  return React.useContext(SupplierPortalNavContext);
}

function SupplierShellInner({ children }: { children: React.ReactNode }) {
  const { user, logout } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  const tabParam = searchParams.get("tab");
  const initialSection: SupplierPortalSection =
    tabParam && VALID_SECTIONS.has(tabParam) ? (tabParam as SupplierPortalSection) : "ringkasan";

  const [activeSection, setActiveSectionState] =
    React.useState<SupplierPortalSection>(initialSection);
  const [notifDrawerOpen, setNotifDrawerOpen] = React.useState(false);
  const [logoutDialogOpen, setLogoutDialogOpen] = React.useState(false);
  const [isLoggingOut, setIsLoggingOut] = React.useState(false);
  const [unreadNotifications, setUnreadNotifications] = React.useState(0);

  React.useEffect(() => {
    if (tabParam && VALID_SECTIONS.has(tabParam)) {
      setActiveSectionState(tabParam as SupplierPortalSection);
    }
  }, [tabParam]);

  const setActiveSection = React.useCallback(
    (section: SupplierPortalSection) => {
      setActiveSectionState(section);
      const nextUrl = section === "ringkasan" ? pathname : `${pathname}?tab=${section}`;
      router.replace(nextUrl, { scroll: false });
      window.scrollTo({ top: 0, behavior: "smooth" });
    },
    [pathname, router],
  );

  const canReadNotifications = hasPermission(user, "notifications:read");

  React.useEffect(() => {
    const handleUnreadSync = (event: Event) => {
      const count = (event as CustomEvent<number>).detail;
      if (typeof count === "number" && Number.isFinite(count)) {
        setUnreadNotifications(Math.max(0, count));
      }
    };
    window.addEventListener(UNREAD_COUNT_SYNC_EVENT, handleUnreadSync);
    return () => {
      window.removeEventListener(UNREAD_COUNT_SYNC_EVENT, handleUnreadSync);
    };
  }, []);

  React.useEffect(() => {
    if (!canReadNotifications) {
      setUnreadNotifications(0);
      return;
    }
    if (hasActiveUnreadCountProvider()) {
      return;
    }
    let cancelled = false;
    const fetchUnread = async () => {
      try {
        const res = await notificationService.getUnreadCount();
        if (!cancelled) setUnreadNotifications(res.unread_count);
      } catch {
        // Non-blocking header fetch
      }
    };
    void fetchUnread();
    return () => {
      cancelled = true;
    };
  }, [canReadNotifications, pathname]);

  if (!user) {
    return null;
  }

  const handleConfirmLogout = async () => {
    setIsLoggingOut(true);
    try {
      await logout();
    } finally {
      setIsLoggingOut(false);
      setLogoutDialogOpen(false);
    }
  };

  return (
    <SupplierPortalNavContext.Provider value={{ activeSection, setActiveSection }}>
      <div className="min-h-dvh bg-bg text-text-primary">
        <NavigationProgressBar />
        <a
          href="#supplier-main-content"
          className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-[90] focus:rounded-lg focus:bg-primary focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-primary-foreground"
        >
          Lewati ke konten portal pemasok
        </a>

        {/* Lightweight Minimal Top Header (NO UMKM 280px Sidebar!) */}
        <header className="sticky top-0 z-30 border-b border-border/80 bg-surface-topbar/95 backdrop-blur-md print:hidden">
          <div className="mx-auto flex h-16 w-full max-w-5xl items-center justify-between gap-3 px-4 sm:px-6">
            <div className="flex min-w-0 items-center gap-2.5">
              <BrandLogo compact />
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <span className="truncate text-sm font-bold tracking-tight text-text-primary sm:text-base">
                    Kulakan
                  </span>
                  <span className="inline-flex shrink-0 items-center rounded-full border border-secondary-border bg-secondary-container px-2 py-0.5 text-[11px] font-semibold text-on-secondary-container">
                    Portal Pemasok
                  </span>
                </div>
                <p className="hidden truncate text-[11px] text-text-muted sm:block">
                  Pelacakan Konsinyasi &amp; Transparansi Bagi Hasil
                </p>
              </div>
            </div>

            <div className="flex shrink-0 items-center gap-2">
              {canReadNotifications ? (
                <NotificationIndicator
                  unreadCount={unreadNotifications}
                  onClick={() => setNotifDrawerOpen(true)}
                />
              ) : null}

              <DropdownMenu
                triggerLabel="Menu akun mitra pemasok"
                trigger={
                  <span className="inline-flex min-h-10 items-center gap-2 rounded-full border border-border bg-surface py-1 pl-1.5 pr-2.5 shadow-[var(--shadow-xs)] transition-colors hover:border-primary hover:bg-primary-soft/60">
                    <Avatar name={user.full_name} src={user.avatar_url} size="sm" />
                    <span className="hidden max-w-[8.5rem] flex-col text-left sm:flex">
                      <span className="truncate text-xs font-semibold leading-tight text-text-primary">
                        {user.full_name}
                      </span>
                      <span className="truncate text-[10px] leading-tight text-text-muted">
                        Mitra Pemasok
                      </span>
                    </span>
                    <ChevronDown className="h-3.5 w-3.5 text-text-muted" aria-hidden="true" />
                  </span>
                }
                header={
                  <div>
                    <p className="truncate text-sm font-semibold text-text-primary">
                      {user.full_name}
                    </p>
                    <p className="truncate text-xs text-text-muted">{user.email}</p>
                    <div className="mt-2">
                      <UserRoleBadge role={user.role} />
                    </div>
                  </div>
                }
                section={<ThemeSwitcher variant="compact" />}
                items={[
                  {
                    id: "profile-qr",
                    label: "Profil & Kartu QR Saya",
                    icon: <QrCode className="h-4 w-4 text-text-muted" />,
                    onSelect: () => setActiveSection("profil-qr"),
                  },
                  {
                    id: "logout",
                    label: "Keluar",
                    icon: <LogOut className="h-4 w-4" />,
                    danger: true,
                    onSelect: () => setLogoutDialogOpen(true),
                  },
                ]}
              />
            </div>
          </div>

          {/* Desktop & Tablet Horizontal 6-Pill Navigation Strip */}
          <nav
            aria-label="Navigasi Portal Pemasok"
            className="hidden border-t border-border/60 bg-surface/75 md:block"
          >
            <div className="mx-auto flex w-full max-w-5xl items-center gap-1.5 overflow-x-auto px-4 py-2 sm:px-6">
              {SUPPLIER_PORTAL_NAV_ITEMS.map((item) => {
                const Icon = item.icon;
                const active = activeSection === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setActiveSection(item.id)}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "inline-flex shrink-0 items-center gap-1.5 rounded-full border px-3.5 py-1.5 text-xs font-semibold transition-colors cursor-pointer",
                      active
                        ? "border-primary-outline bg-primary text-primary-foreground shadow-xs"
                        : "border-transparent bg-transparent text-text-secondary hover:border-border hover:bg-surface-subtle hover:text-text-primary",
                    )}
                  >
                    <Icon className="h-3.5 w-3.5" aria-hidden={true} />
                    <span className="font-mono text-[10px] opacity-70">{item.index}</span>
                    <span>{item.label}</span>
                  </button>
                );
              })}
            </div>
          </nav>
        </header>

        {/* Clean Single-Column Centered Mobile-First Main Area */}
        <main
          id="supplier-main-content"
          tabIndex={-1}
          className="mx-auto w-full max-w-5xl px-4 py-5 pb-24 sm:px-6 md:py-6 md:pb-10 focus:outline-none"
        >
          {children}
        </main>

        {/* Mobile-First Thumb-Friendly Bottom Tab Bar (6 concise tabs) */}
        <nav
          aria-label="Navigasi bawah Portal Pemasok"
          className="fixed inset-x-0 bottom-0 z-30 border-t border-border bg-surface/95 backdrop-blur-md md:hidden print:hidden"
        >
          <div className="grid grid-cols-6 gap-0.5 px-1.5 py-1.5">
            {SUPPLIER_PORTAL_NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const active = activeSection === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setActiveSection(item.id)}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "flex min-h-[50px] flex-col items-center justify-center gap-0.5 rounded-xl px-1 py-1 text-[10px] font-semibold transition-colors cursor-pointer",
                    active
                      ? "bg-primary-soft text-primary"
                      : "text-text-muted hover:text-text-primary",
                  )}
                >
                  <Icon className="h-4 w-4 shrink-0" aria-hidden={true} />
                  <span className="max-w-full truncate leading-tight">{item.shortLabel}</span>
                </button>
              );
            })}
          </div>
        </nav>

        {canReadNotifications ? (
          <NotificationDrawer
            open={notifDrawerOpen}
            onClose={() => setNotifDrawerOpen(false)}
            onUnreadCountChange={setUnreadNotifications}
          />
        ) : null}

        <ConfirmationDialog
          open={logoutDialogOpen}
          onClose={() => setLogoutDialogOpen(false)}
          onConfirm={handleConfirmLogout}
          title="Keluar dari Portal Pemasok?"
          description="Sesi Anda akan diakhiri. Anda dapat masuk kembali atau memindai kartu QR identitas Anda."
          confirmLabel="Ya, Keluar"
          cancelLabel="Batal"
          tone="danger"
          isLoading={isLoggingOut}
        />
      </div>
    </SupplierPortalNavContext.Provider>
  );
}

/**
 * Isolated Supplier Portal Shell (no UMKM sidebar, mobile-first).
 * Public `/supplier-portal/qr` bypasses the auth wrapper so scanned QR identity badges can be
 * displayed safely before prompting the supplier to sign in and verify ownership.
 */
export function SupplierPortalShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();

  if (
    pathname === "/supplier-portal/qr" ||
    pathname.startsWith("/supplier-portal/qr/") ||
    pathname === "/supplier-portal/activate" ||
    pathname.startsWith("/supplier-portal/activate/")
  ) {
    return (
      <div className="min-h-dvh bg-bg text-text-primary">
        <NavigationProgressBar />
        {children}
      </div>
    );
  }

  return (
    <ProtectedRoute
      allowedRoles={["supplier"]}
      requiredPermissions={["consignment:read_own"]}
    >
      <React.Suspense fallback={null}>
        <SupplierShellInner>{children}</SupplierShellInner>
      </React.Suspense>
    </ProtectedRoute>
  );
}
