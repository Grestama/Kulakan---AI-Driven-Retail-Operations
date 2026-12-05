"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { useAuth } from "@/features/auth/AuthProvider";
import {
  canAccessRoute,
  getRoleLandingRoute,
  matchesAccessPolicy,
} from "@/lib/permissions/rbac";
import { AccessDeniedState, LoadingState } from "@/components/feedback/StateViews";
import { Button } from "@/components/ui/Button";
import type { Permission, UserRole } from "@/types/auth";

export interface ProtectedRouteProps {
  children: React.ReactNode;
  allowedRoles?: readonly UserRole[];
  requiredPermissions?: readonly Permission[];
  anyPermissions?: readonly Permission[];
}

/**
 * Client-side Authentication & Authorization Route Guard.
 *
 * UX guard ONLY: prevents rendering unauthorized screens and provides clear redirect
 * or access-denied guidance. All sensitive data access remains strictly enforced by FastAPI.
 */
export function ProtectedRoute({
  children,
  allowedRoles,
  requiredPermissions,
  anyPermissions,
}: ProtectedRouteProps) {
  const { status, user, didExplicitLogout } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  React.useEffect(() => {
    if (status === "unauthenticated") {
      if (didExplicitLogout) {
        router.replace("/login");
        return;
      }
      const nextTarget =
        pathname && pathname !== "/" && pathname !== "/login"
          ? `?next=${encodeURIComponent(pathname)}`
          : "";
      router.replace(`/login${nextTarget}`);
    }
  }, [status, didExplicitLogout, pathname, router]);

  if (status === "loading" || status === "unauthenticated" || !user) {
    return (
      <div className="flex min-h-[60dvh] items-center justify-center p-4">
        <LoadingState
          title="Memverifikasi sesi Anda..."
          description="Menyiapkan ruang kerja sesuai peran dan izin akun Anda."
          className="w-full max-w-md"
        />
      </div>
    );
  }

  const routeAllowed = canAccessRoute(user, pathname);
  const explicitPolicyAllowed = matchesAccessPolicy(user, {
    allowedRoles,
    requiredPermissions,
    anyPermissions,
  });

  if (!routeAllowed || !explicitPolicyAllowed) {
    const landingRoute = getRoleLandingRoute(user);
    return (
      <div className="flex min-h-[60dvh] items-center justify-center p-4">
        <AccessDeniedState
          title="Anda Tidak Memiliki Akses ke Halaman Ini"
          description="Peran akun Anda saat ini tidak memiliki izin untuk membuka halaman yang diminta."
          nextStep="Kembali ke beranda utama peran Anda atau hubungi pemilik/administrator toko."
          action={
            <Link href={landingRoute}>
              <Button variant="primary" leftIcon={<ArrowLeft className="h-4 w-4" />}>
                Kembali ke Beranda
              </Button>
            </Link>
          }
        />
      </div>
    );
  }

  return <>{children}</>;
}
