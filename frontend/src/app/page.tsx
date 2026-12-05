"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/features/auth/AuthProvider";
import { getRoleLandingRoute } from "@/lib/permissions/rbac";
import { LoadingState } from "@/components/feedback/StateViews";

export default function HomeRedirectPage() {
  const { status, user } = useAuth();
  const router = useRouter();

  React.useEffect(() => {
    if (status === "authenticated" && user) {
      router.replace(getRoleLandingRoute(user));
    } else if (status === "unauthenticated") {
      router.replace("/login");
    }
  }, [status, user, router]);

  return (
    <main className="flex min-h-dvh items-center justify-center bg-bg p-4">
      <LoadingState
        title="Menyiapkan Kulakan..."
        description="Mengarahkan ke halaman utama sesuai sesi dan peran Anda."
        className="w-full max-w-md"
      />
    </main>
  );
}
