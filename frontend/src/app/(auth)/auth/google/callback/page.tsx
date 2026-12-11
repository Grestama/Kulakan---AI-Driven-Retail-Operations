"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { CheckCircle2, LogIn } from "lucide-react";
import { useAuth } from "@/features/auth/AuthProvider";
import { canAccessRoute, getRoleLandingRoute } from "@/lib/permissions/rbac";
import { authService } from "@/services/auth.service";
import { Alert, LoadingState } from "@/components/feedback";
import { BrandLogo } from "@/components/shared/BusinessComponents";
import { Button, Card } from "@/components/ui";

function sanitizeRelativeNext(raw: string | null): string | null {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//")) return null;
  if (raw.startsWith("/login") || raw.startsWith("/register") || raw.startsWith("/forbidden")) {
    return null;
  }
  return raw;
}

function GoogleCallbackInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { establishAuthenticatedUser } = useAuth();

  const [state, setState] = React.useState<"loading" | "success" | "error">("loading");
  const [errorMessage, setErrorMessage] = React.useState<string>("");

  React.useEffect(() => {
    let cancelled = false;
    const status = searchParams.get("status");
    const nextPath = sanitizeRelativeNext(searchParams.get("next"));

    if (status !== "authenticated") {
      setState("error");
      setErrorMessage("Status callback autentikasi Google tidak valid. Silakan ulangi login.");
      return;
    }

    const finalizeSession = async () => {
      try {
        // Complete session securely via backend HttpOnly refresh cookie + CSRF double-submit
        const refreshed = await authService.refreshSession();
        if (cancelled) return;
        if (!refreshed?.user) {
          setState("error");
          setErrorMessage(
            "Sesi cookie dari Google tidak ditemukan. Pastikan browser mengizinkan cookie pihak pertama lalu coba masuk kembali.",
          );
          return;
        }
        establishAuthenticatedUser(refreshed.user);
        setState("success");
        const destination =
          nextPath && canAccessRoute(refreshed.user, nextPath)
            ? nextPath
            : getRoleLandingRoute(refreshed.user);
        router.replace(destination);
      } catch {
        if (!cancelled) {
          setState("error");
          setErrorMessage("Gagal memfinalisasi sesi masuk Google Anda. Silakan coba kembali.");
        }
      }
    };

    void finalizeSession();
    return () => {
      cancelled = true;
    };
  }, [searchParams, establishAuthenticatedUser, router]);

  if (state === "loading") {
    return (
      <LoadingState
        title="Menyelesaikan masuk dengan Google..."
        description="Memvalidasi sesi aman Anda di server Kulakan."
        className="w-full max-w-md"
      />
    );
  }

  if (state === "success") {
    return (
      <Card padding="lg" emphasis="strong" className="w-full max-w-md text-center shadow-md">
        <CheckCircle2 className="mx-auto h-10 w-10 text-success" aria-hidden="true" />
        <h1 className="mt-3 text-lg font-bold text-text-primary">Autentikasi Berhasil</h1>
        <p className="mt-1 text-sm text-text-secondary">
          Mengarahkan Anda ke workspace sesuai peran akun...
        </p>
      </Card>
    );
  }

  return (
    <Card padding="lg" emphasis="strong" className="flex w-full max-w-md flex-col gap-4 shadow-md">
      <BrandLogo />
      <Alert
        tone="danger"
        title="Gagal Masuk dengan Google"
        message={errorMessage}
        nextStep="Kembali ke halaman login untuk mencoba kembali."
      />
      <Link href="/login">
        <Button variant="primary" fullWidth leftIcon={<LogIn className="h-4 w-4" />}>
          Kembali ke Halaman Masuk
        </Button>
      </Link>
    </Card>
  );
}

export default function GoogleOAuthCallbackPage() {
  return (
    <React.Suspense
      fallback={
        <LoadingState
          title="Memproses autentikasi Google..."
          description="Mohon tunggu sebentar."
          className="w-full max-w-md"
        />
      }
    >
      <GoogleCallbackInner />
    </React.Suspense>
  );
}
