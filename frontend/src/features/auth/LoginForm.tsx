"use client";

import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Lock, LogIn, Mail, ShieldCheck } from "lucide-react";
import { useAuth } from "@/features/auth/AuthProvider";
import { canAccessRoute, getRoleLandingRoute } from "@/lib/permissions/rbac";
import { ApiClientError } from "@/types/api";
import { Alert } from "@/components/feedback/Alert";
import { LoadingState } from "@/components/feedback/StateViews";
import { BrandLogo } from "@/components/shared/BusinessComponents";
import { Button, Card, Input, PasswordInput } from "@/components/ui";

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function sanitizeNextPath(rawNext: string | null): string | null {
  if (!rawNext || !rawNext.startsWith("/") || rawNext.startsWith("//")) {
    return null;
  }
  if (rawNext.startsWith("/login") || rawNext.startsWith("/forbidden")) {
    return null;
  }
  return rawNext;
}

export function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { status, user, login, sessionNotice, clearSessionNotice } = useAuth();

  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [fieldErrors, setFieldErrors] = React.useState<{ email?: string; password?: string }>({});
  const [submitError, setSubmitError] = React.useState<{
    title: string;
    message: string;
    nextStep?: string;
  } | null>(null);
  const [isSubmitting, setIsSubmitting] = React.useState(false);

  const reason = searchParams.get("reason");
  const nextPath = sanitizeNextPath(searchParams.get("next"));

  React.useEffect(() => {
    if (status === "authenticated" && user) {
      const destination =
        nextPath && canAccessRoute(user, nextPath) ? nextPath : getRoleLandingRoute(user);
      router.replace(destination);
    }
  }, [status, user, nextPath, router]);

  if (status === "loading" || (status === "authenticated" && user)) {
    return (
      <LoadingState
        title="Memeriksa sesi masuk..."
        description="Mohon tunggu sebentar."
        className="w-full max-w-md"
      />
    );
  }

  const validate = (): boolean => {
    const errors: { email?: string; password?: string } = {};
    const trimmedEmail = email.trim();

    if (!trimmedEmail) {
      errors.email = "Email wajib diisi.";
    } else if (!EMAIL_PATTERN.test(trimmedEmail)) {
      errors.email = "Format alamat email belum valid.";
    }

    if (!password) {
      errors.password = "Kata sandi wajib diisi.";
    }

    setFieldErrors(errors);
    return Object.keys(errors).length === 0;
  };

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSubmitError(null);
    clearSessionNotice();

    if (!validate()) {
      return;
    }

    setIsSubmitting(true);
    try {
      const authenticatedUser = await login({
        email: email.trim().toLowerCase(),
        password,
      });
      const destination =
        nextPath && canAccessRoute(authenticatedUser, nextPath)
          ? nextPath
          : getRoleLandingRoute(authenticatedUser);
      router.replace(destination);
    } catch (error) {
      if (error instanceof ApiClientError) {
        setSubmitError({
          title: error.userTitle,
          message: error.userMessage,
          nextStep: error.nextStep,
        });
        if (error.fieldErrors.email || error.fieldErrors.password) {
          setFieldErrors({
            email: error.fieldErrors.email,
            password: error.fieldErrors.password,
          });
        }
      } else {
        setSubmitError({
          title: "Gagal masuk",
          message: "Terjadi kendala saat memproses permintaan masuk Anda.",
          nextStep: "Coba kembali beberapa saat lagi.",
        });
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  const expiredBannerMessage =
    sessionNotice ??
    (reason === "session_expired"
      ? "Sesi masuk Anda telah berakhir. Silakan masuk kembali untuk melanjutkan pekerjaan."
      : null);

  return (
    <Card padding="lg" emphasis="strong" className="w-full max-w-md shadow-md">
      <div className="mb-6 flex flex-col items-start gap-4">
        <BrandLogo />
        <div>
          <h1 className="text-xl font-bold tracking-tight text-text-primary sm:text-2xl">
            Masuk ke Akun Anda
          </h1>
          <p className="mt-1 text-sm text-text-secondary">
            Gunakan email dan kata sandi resmi yang diberikan oleh pemilik toko atau administrator.
          </p>
        </div>
      </div>

      {expiredBannerMessage ? (
        <Alert
          tone="warning"
          title="Sesi Berakhir"
          message={expiredBannerMessage}
          className="mb-4"
        />
      ) : null}

      {submitError ? (
        <Alert
          tone="danger"
          title={submitError.title}
          message={submitError.message}
          nextStep={submitError.nextStep}
          className="mb-4"
        />
      ) : null}

      <form onSubmit={(e) => void handleSubmit(e)} noValidate className="flex flex-col gap-4">
        <Input
          name="email"
          type="email"
          label="Email"
          placeholder="nama@tokoanda.id"
          autoComplete="email"
          inputMode="email"
          required
          disabled={isSubmitting}
          value={email}
          error={fieldErrors.email}
          leftAddon={<Mail className="h-4 w-4" />}
          onChange={(e) => {
            setEmail(e.target.value);
            if (fieldErrors.email) {
              setFieldErrors((prev) => ({ ...prev, email: undefined }));
            }
          }}
        />

        <PasswordInput
          name="password"
          label="Kata Sandi"
          placeholder="Masukkan kata sandi"
          autoComplete="current-password"
          required
          disabled={isSubmitting}
          value={password}
          error={fieldErrors.password}
          leftAddon={<Lock className="h-4 w-4" />}
          onChange={(e) => {
            setPassword(e.target.value);
            if (fieldErrors.password) {
              setFieldErrors((prev) => ({ ...prev, password: undefined }));
            }
          }}
        />

        <Button
          type="submit"
          variant="primary"
          size="lg"
          fullWidth
          isLoading={isSubmitting}
          loadingText="Memverifikasi..."
          leftIcon={<LogIn className="h-4 w-4" />}
          className="mt-1"
        >
          Masuk
        </Button>
      </form>

      <div className="mt-6 flex items-start gap-2.5 rounded-xl border border-border bg-surface-subtle px-3.5 py-3 text-xs text-text-secondary">
        <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
        <p className="leading-relaxed">
          Akses akun dikelola secara tertutup untuk keamanan data toko dan mitra pemasok. Hubungi{" "}
          <span className="font-semibold text-text-primary">Pemilik Toko</span> jika Anda belum
          memiliki akun atau lupa kata sandi.
        </p>
      </div>
    </Card>
  );
}
