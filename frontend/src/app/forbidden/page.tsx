"use client";

import Link from "next/link";
import { ArrowLeft, LogIn } from "lucide-react";
import { useAuth } from "@/features/auth/AuthProvider";
import { getRoleLandingRoute } from "@/lib/permissions/rbac";
import { AccessDeniedState } from "@/components/feedback/StateViews";
import { Button } from "@/components/ui/Button";

export default function ForbiddenPage() {
  const { user, isAuthenticated } = useAuth();
  const homeHref = isAuthenticated && user ? getRoleLandingRoute(user) : "/login";

  return (
    <main className="flex min-h-dvh items-center justify-center bg-bg p-4">
      <AccessDeniedState
        title="Akses Ditolak (403)"
        description="Akun Anda tidak memiliki izin untuk membuka halaman atau fitur yang diminta."
        nextStep="Kembali ke beranda sesuai peran Anda atau hubungi pemilik toko untuk penyesuaian hak akses."
        action={
          <Link href={homeHref}>
            <Button
              variant="primary"
              leftIcon={
                isAuthenticated ? (
                  <ArrowLeft className="h-4 w-4" />
                ) : (
                  <LogIn className="h-4 w-4" />
                )
              }
            >
              {isAuthenticated ? "Kembali ke Beranda" : "Masuk ke Akun"}
            </Button>
          </Link>
        }
      />
    </main>
  );
}
