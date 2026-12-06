"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/features/auth/AuthProvider";
import { getRoleLandingRoute } from "@/lib/permissions/rbac";
import { AppSplashLoader } from "@/components/feedback/KulakanLoader";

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
    <main>
      <AppSplashLoader title="Menyiapkan Kulakan..." />
    </main>
  );
}
