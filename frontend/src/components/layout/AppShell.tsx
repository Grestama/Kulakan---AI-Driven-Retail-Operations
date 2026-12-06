"use client";

import * as React from "react";
import { usePathname } from "next/navigation";
import { useAuth } from "@/features/auth/AuthProvider";
import { ProtectedRoute } from "@/features/auth/RouteGuard";
import { NotificationDrawer } from "@/features/notifications/NotificationDrawer";
import {
  findRouteAccessRule,
  getVisibleNavigationItems,
  hasPermission,
} from "@/lib/permissions/rbac";
import { notificationService } from "@/services/notification.service";
import {
  hasActiveUnreadCountProvider,
  UNREAD_COUNT_SYNC_EVENT,
} from "@/lib/notifications/unreadSync";
import { Sidebar } from "@/components/layout/Sidebar";
import { Topbar } from "@/components/layout/Topbar";
import { MobileNavigation } from "@/components/layout/MobileNavigation";
import { NavigationProgressBar } from "@/components/navigation/NavigationProgressBar";
import { ConfirmationDialog } from "@/components/feedback/Overlay";
import { Container } from "@/components/ui/LayoutPrimitives";

function AuthenticatedShellInner({ children }: { children: React.ReactNode }) {
  const { user, logout } = useAuth();
  const pathname = usePathname();
  const [mobileMenuOpen, setMobileMenuOpen] = React.useState(false);
  const [notifDrawerOpen, setNotifDrawerOpen] = React.useState(false);
  const [logoutDialogOpen, setLogoutDialogOpen] = React.useState(false);
  const [isLoggingOut, setIsLoggingOut] = React.useState(false);
  const [unreadNotifications, setUnreadNotifications] = React.useState(0);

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
    // Skip redundant /notifications/unread-count when the mounted page (e.g. DashboardFeature)
    // already fetches unread_count and broadcasts it via publishUnreadCount().
    if (hasActiveUnreadCountProvider()) {
      return;
    }

    let cancelled = false;
    const fetchUnread = async () => {
      try {
        const res = await notificationService.getUnreadCount();
        if (!cancelled) {
          setUnreadNotifications(res.unread_count);
        }
      } catch {
        // Keep header non-blocking if backend is momentarily unreachable
      }
    };
    void fetchUnread();
    return () => {
      cancelled = true;
    };
  }, [canReadNotifications, pathname]);

  const navItems = React.useMemo(
    () => (user ? getVisibleNavigationItems(user) : []),
    [user],
  );

  if (!user) {
    return null;
  }

  const currentRule = findRouteAccessRule(pathname);
  const currentTitle = currentRule?.label ?? "Kulakan";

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
    <div className="min-h-dvh bg-bg text-text-primary">
      <NavigationProgressBar />
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-[90] focus:rounded-lg focus:bg-primary focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-primary-foreground"
      >
        Lewati ke konten utama
      </a>

      <Sidebar
        user={user}
        items={navItems}
        pathname={pathname}
        onRequestLogout={() => setLogoutDialogOpen(true)}
      />

      <div className="flex min-h-dvh flex-col lg:pl-[17.5rem]">
        <Topbar
          user={user}
          currentTitle={currentTitle}
          unreadNotifications={unreadNotifications}
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
          onOpenNotifications={() => setNotifDrawerOpen(true)}
          onRequestLogout={() => setLogoutDialogOpen(true)}
        />

        <main
          id="main-content"
          tabIndex={-1}
          className="flex-1 py-6 pb-24 md:pb-8 focus:outline-none"
        >
          <Container key={pathname} className="animate-page-enter">
            {children}
          </Container>
        </main>
      </div>

      <MobileNavigation
        open={mobileMenuOpen}
        onClose={() => setMobileMenuOpen(false)}
        user={user}
        items={navItems}
        pathname={pathname}
        onRequestLogout={() => setLogoutDialogOpen(true)}
      />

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
        title="Keluar dari Kulakan?"
        description="Sesi masuk Anda akan diakhiri dan Anda perlu memasukkan kredensial kembali untuk mengakses aplikasi."
        confirmLabel="Ya, Keluar"
        cancelLabel="Batal"
        tone="danger"
        isLoading={isLoggingOut}
      />
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <ProtectedRoute>
      <AuthenticatedShellInner>{children}</AuthenticatedShellInner>
    </ProtectedRoute>
  );
}
