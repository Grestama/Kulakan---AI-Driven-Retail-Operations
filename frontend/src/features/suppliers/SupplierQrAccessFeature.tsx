"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  ArrowRight,
  CheckCircle2,
  Clock,
  Link2,
  Lock,
  LogIn,
  LogOut,
  QrCode,
  Search,
  ShieldAlert,
  ShieldCheck,
  Store,
  XCircle,
} from "lucide-react";
import { useAuth } from "@/features/auth/AuthProvider";
import {
  GoogleSignInButton,
  type GoogleCredentialResult,
  type GoogleSignInError,
} from "@/features/auth/GoogleSignInButton";
import { getRoleLandingRoute, ROLE_LABELS } from "@/lib/permissions/rbac";
import { authService, supplierService } from "@/services";
import { cn } from "@/lib/utils/cn";
import { ApiClientError } from "@/types/api";
import type { GoogleAuthOutcomeResponse } from "@/types/auth";
import type {
  CooperationStatus,
  PublicSupplierQRIdentityResponse,
  VerifyMySupplierQRResponse,
} from "@/types/supplier";
import { Alert, InlineLoader } from "@/components/feedback";
import { BrandLogo } from "@/components/shared/BusinessComponents";
import { ThemeSwitcher } from "@/components/shared/ThemeSwitcher";
import {
  Button,
  Card,
  CardContent,
  Divider,
  Input,
  PasswordInput,
  StatusBadge,
} from "@/components/ui";

const COOP_BADGE: Record<
  CooperationStatus,
  { label: string; tone: "success" | "warning" | "neutral" }
> = {
  active: { label: "Kemitraan Aktif", tone: "success" },
  suspended: { label: "Ditangguhkan", tone: "warning" },
  inactive: { label: "Nonaktif", tone: "neutral" },
};

type QrGoogleState =
  | { kind: "idle" }
  | {
      kind: "confirm_onboarding";
      continuationToken: string;
      googleEmail: string;
      googleName: string | null;
      requiresOwnerApproval: boolean;
    }
  | {
      kind: "confirm_link_existing";
      continuationToken: string;
      googleEmail: string;
      message: string;
    }
  | {
      kind: "pending_approval";
      message: string;
    };

/**
 * Two-Step Public Supplier QR Identity Verification & Google Account Linking Gate
 * (`/supplier-portal/qr` — Phases 13 & 14).
 *
 * Security guarantee:
 * - Scanning a QR code NEVER authenticates or exposes financial/batch/PII records.
 * - Step 1 resolves strictly non-sensitive display metadata via `/suppliers/qr/resolve-identity`.
 * - Step 2 authenticates via Google OIDC (or existing account login), verifies ownership /
 *   email match, and links or queues `pending` approval before unlocking `/supplier-portal`.
 */
export function SupplierQrAccessFeature() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { status: authStatus, user, establishAuthenticatedUser, logout } = useAuth();

  const initialCode = searchParams.get("code")?.trim() ?? "";

  const [inputCode, setInputCode] = React.useState(initialCode);
  const [resolvedCode, setResolvedCode] = React.useState("");
  const [identity, setIdentity] = React.useState<PublicSupplierQRIdentityResponse | null>(null);
  const [isResolving, setIsResolving] = React.useState(false);
  const [resolveError, setResolveError] = React.useState<{
    title: string;
    message: string;
    nextStep?: string;
  } | null>(null);

  const [verification, setVerification] = React.useState<VerifyMySupplierQRResponse | null>(null);
  const [isVerifying, setIsVerifying] = React.useState(false);
  const [verifyError, setVerifyError] = React.useState<{
    status: number;
    title: string;
    message: string;
  } | null>(null);
  const [isLoggingOut, setIsLoggingOut] = React.useState(false);

  // Phase 14 Google Sign-In & QR account linking state
  const [googleBusy, setGoogleBusy] = React.useState(false);
  const [googleError, setGoogleError] = React.useState<{
    tone: "danger" | "warning" | "info";
    title: string;
    message: string;
  } | null>(null);
  const [qrGoogleState, setQrGoogleState] = React.useState<QrGoogleState>({ kind: "idle" });
  const [existingPassword, setExistingPassword] = React.useState("");

  const runResolve = React.useCallback(async (rawCode: string) => {
    const trimmed = rawCode.trim();
    if (!trimmed) {
      setIdentity(null);
      setResolvedCode("");
      setResolveError({
        title: "Kode QR belum diisi",
        message: "Tempel atau masukkan kode identitas QR Kulakan (KULAKAN:SUPPLIER:V1:...).",
      });
      return;
    }

    setIsResolving(true);
    setResolveError(null);
    setIdentity(null);
    setVerification(null);
    setVerifyError(null);
    setGoogleError(null);
    setQrGoogleState({ kind: "idle" });
    setResolvedCode(trimmed);

    try {
      const res = await supplierService.resolvePublicSupplierQRIdentity(trimmed);
      setIdentity(res);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setResolveError({
          title: err.userTitle,
          message: err.userMessage,
          nextStep: err.nextStep,
        });
      } else {
        setResolveError({
          title: "Gagal memeriksa QR",
          message: "Kode QR tidak dapat diverifikasi saat ini. Periksa koneksi Anda dan coba lagi.",
        });
      }
    } finally {
      setIsResolving(false);
    }
  }, []);

  React.useEffect(() => {
    if (initialCode) {
      setInputCode(initialCode);
      void runResolve(initialCode);
    }
  }, [initialCode, runResolve]);

  // Step 2: Automatically verify ownership once resolved active & authenticated as supplier
  React.useEffect(() => {
    if (
      authStatus !== "authenticated" ||
      !user ||
      user.role !== "supplier" ||
      !identity ||
      !identity.valid ||
      identity.status !== "active" ||
      !resolvedCode
    ) {
      return;
    }

    let cancelled = false;
    const verifyOwnership = async () => {
      setIsVerifying(true);
      setVerification(null);
      setVerifyError(null);
      try {
        const res = await supplierService.verifyMySupplierQR(resolvedCode);
        if (!cancelled) {
          setVerification(res);
        }
      } catch (err) {
        if (cancelled) return;
        if (err instanceof ApiClientError) {
          setVerifyError({
            status: err.status,
            title:
              err.status === 403
                ? "Kepemilikan QR Tidak Cocok"
                : err.status === 409
                  ? "QR Tidak Aktif / Dicabut"
                  : err.userTitle,
            message: err.userMessage,
          });
        } else {
          setVerifyError({
            status: 0,
            title: "Verifikasi gagal",
            message: "Terjadi kendala saat memverifikasi kepemilikan kartu QR Anda.",
          });
        }
      } finally {
        if (!cancelled) {
          setIsVerifying(false);
        }
      }
    };

    void verifyOwnership();
    return () => {
      cancelled = true;
    };
  }, [authStatus, user, identity, resolvedCode]);

  const handleGoogleOutcome = (res: GoogleAuthOutcomeResponse) => {
    if (res.outcome === "authenticated" && res.user) {
      establishAuthenticatedUser(res.user);
      if (res.user.role === "supplier" && res.qr_verified) {
        router.push("/supplier-portal");
      }
      return;
    }
    if (res.outcome === "link_required" && res.continuation_token) {
      setExistingPassword("");
      setQrGoogleState({
        kind: "confirm_link_existing",
        continuationToken: res.continuation_token,
        googleEmail: res.google_email ?? "",
        message: res.message,
      });
      return;
    }
    if (res.outcome === "account_pending") {
      setQrGoogleState({
        kind: "pending_approval",
        message: res.message,
      });
    }
  };

  const handleGoogleCredential = async ({ idToken, nonce }: GoogleCredentialResult) => {
    if (!resolvedCode) return;
    setGoogleError(null);
    setGoogleBusy(true);
    try {
      const res = await authService.verifyGoogleIdToken({
        id_token: idToken,
        nonce,
        supplier_qr_payload: resolvedCode,
      });
      handleGoogleOutcome(res);
    } catch (err) {
      if (err instanceof ApiClientError) {
        if (err.code === "ACCOUNT_PENDING_APPROVAL") {
          setQrGoogleState({ kind: "pending_approval", message: err.userMessage });
        } else {
          setGoogleError({
            tone: err.isNetworkError || err.isTimeoutError ? "warning" : "danger",
            title:
              err.code === "SUPPLIER_EMAIL_VERIFICATION_REQUIRED"
                ? "Email Pemasok Tidak Cocok"
                : err.code === "SUPPLIER_QR_MISMATCH"
                  ? "Kepemilikan QR Tidak Cocok"
                  : err.userTitle,
            message: err.userMessage,
          });
        }
      } else {
        setGoogleError({
          tone: "danger",
          title: "Verifikasi Google Gagal",
          message: "Gagal memverifikasi akun Google Anda saat ini.",
        });
      }
    } finally {
      setGoogleBusy(false);
    }
  };

  const handleGoogleClientError = (err: GoogleSignInError) => {
    setGoogleError({
      tone: err.kind === "cancelled" ? "info" : "warning",
      title: err.kind === "cancelled" ? "Login Google Dibatalkan" : "Kendala Google Sign-In",
      message: err.message,
    });
  };

  const handleConfirmLinkExisting = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (qrGoogleState.kind !== "confirm_link_existing" || !existingPassword) return;
    setGoogleError(null);
    setGoogleBusy(true);
    try {
      const res = await authService.linkExistingGoogleAccount({
        continuation_token: qrGoogleState.continuationToken,
        password: existingPassword,
        supplier_qr_payload: resolvedCode,
      });
      handleGoogleOutcome(res);
    } catch (err) {
      setGoogleError({
        tone: "danger",
        title: err instanceof ApiClientError ? err.userTitle : "Verifikasi Sandi Gagal",
        message:
          err instanceof ApiClientError
            ? err.userMessage
            : "Kata sandi tidak valid. Penautan dibatalkan.",
      });
    } finally {
      setGoogleBusy(false);
    }
  };

  const handleSubmitCode = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const trimmed = inputCode.trim();
    if (trimmed) {
      router.replace(`/supplier-portal/qr?code=${encodeURIComponent(trimmed)}`, {
        scroll: false,
      });
    }
    void runResolve(trimmed);
  };

  const handleReset = () => {
    setInputCode("");
    setResolvedCode("");
    setIdentity(null);
    setResolveError(null);
    setVerification(null);
    setVerifyError(null);
    setGoogleError(null);
    setQrGoogleState({ kind: "idle" });
    router.replace("/supplier-portal/qr", { scroll: false });
  };

  const handleSwitchAccount = async () => {
    setIsLoggingOut(true);
    try {
      await logout();
    } finally {
      setIsLoggingOut(false);
    }
  };

  const nextQrRoute = resolvedCode
    ? `/supplier-portal/qr?code=${encodeURIComponent(resolvedCode)}`
    : "/supplier-portal";
  const loginRedirectHref = resolvedCode
    ? `/login?next=${encodeURIComponent(nextQrRoute)}`
    : "/login?next=%2Fsupplier-portal";

  const step1Done = Boolean(identity?.valid && identity.status === "active");
  const step2Done = Boolean(verification?.verified);

  return (
    <div className="flex min-h-dvh flex-col bg-bg text-text-primary">
      {/* Minimal Header */}
      <header className="sticky top-0 z-20 border-b border-border/80 bg-surface-topbar/95 backdrop-blur-md">
        <div className="mx-auto flex h-16 w-full max-w-3xl items-center justify-between gap-3 px-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            <BrandLogo compact />
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <span className="text-sm font-bold tracking-tight text-text-primary sm:text-base">
                  Kulakan
                </span>
                <span className="inline-flex shrink-0 items-center rounded-full border border-secondary-border bg-secondary-container px-2 py-0.5 text-[11px] font-semibold text-on-secondary-container">
                  Verifikasi QR
                </span>
              </div>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            <ThemeSwitcher variant="compact" />
            {authStatus === "authenticated" && user ? (
              <Link href={getRoleLandingRoute(user)}>
                <Button variant="outline" size="sm" className="whitespace-nowrap">
                  {user.role === "supplier" ? "Portal Saya" : "Dashboard"}
                </Button>
              </Link>
            ) : (
              <Link href={loginRedirectHref}>
                <Button
                  variant="outline"
                  size="sm"
                  leftIcon={<LogIn className="h-3.5 w-3.5" />}
                  className="whitespace-nowrap"
                >
                  Masuk
                </Button>
              </Link>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto flex w-full max-w-xl flex-1 flex-col justify-center gap-5 px-4 py-8 sm:px-6">
        <div className="text-center">
          <div className="mx-auto inline-flex h-12 w-12 items-center justify-center rounded-2xl border border-primary-border bg-primary-soft text-primary">
            <QrCode className="h-6 w-6" aria-hidden="true" />
          </div>
          <h1 className="mt-3 text-xl font-bold tracking-tight text-text-primary sm:text-2xl">
            Akses Portal Pemasok via QR Identitas
          </h1>
          <p className="mt-1.5 text-xs leading-relaxed text-text-secondary sm:text-sm">
            Verifikasi kartu QR mitra resmi Anda lalu masuk atau tautkan akun Google Anda sebelum
            membuka data stok konsinyasi dan estimasi bagi hasil.
          </p>
        </div>

        {/* 3-Step Security Stepper */}
        <ol
          aria-label="Tahapan verifikasi QR identitas"
          className="grid grid-cols-3 gap-2 text-center text-[11px]"
        >
          {[
            { num: "1", label: "Scan QR", done: step1Done, active: !step1Done },
            {
              num: "2",
              label: "Verifikasi Akun",
              done: step2Done,
              active: step1Done && !step2Done,
            },
            { num: "3", label: "Portal Tracking", done: step2Done, active: step2Done },
          ].map((step) => (
            <li
              key={step.num}
              className={cn(
                "flex flex-col items-center gap-1 rounded-2xl border px-2 py-2.5 font-semibold",
                step.done
                  ? "border-success/40 bg-success/10 text-success"
                  : step.active
                    ? "border-primary-border bg-primary-soft/60 text-primary"
                    : "border-border bg-surface text-text-muted",
              )}
            >
              <span className="inline-flex h-5 w-5 items-center justify-center rounded-full border border-current text-[10px] font-bold">
                {step.done ? "✓" : step.num}
              </span>
              <span className="leading-tight">{step.label}</span>
            </li>
          ))}
        </ol>

        {/* Step 1 — Code Resolution Form */}
        <Card emphasis="strong">
          <CardContent className="flex flex-col gap-4 p-5">
            <form onSubmit={handleSubmitCode} className="flex flex-col gap-3">
              <Input
                name="qr_code"
                label="Kode Identitas QR Pemasok"
                placeholder="KULAKAN:SUPPLIER:V1:..."
                value={inputCode}
                disabled={isResolving || googleBusy}
                leftAddon={<QrCode className="h-4 w-4" />}
                onChange={(e) => setInputCode(e.target.value)}
              />
              <div className="flex flex-wrap gap-2">
                <Button
                  type="submit"
                  variant="primary"
                  size="md"
                  isLoading={isResolving}
                  disabled={googleBusy}
                  leftIcon={<Search className="h-4 w-4" />}
                  className="flex-1"
                >
                  Periksa Identitas QR
                </Button>
                {resolvedCode || inputCode ? (
                  <Button
                    type="button"
                    variant="outline"
                    size="md"
                    disabled={isResolving || googleBusy}
                    onClick={handleReset}
                  >
                    Bersihkan
                  </Button>
                ) : null}
              </div>
            </form>

            {isResolving ? (
              <div className="flex justify-center py-4">
                <InlineLoader label="Memeriksa validitas kartu QR..." />
              </div>
            ) : null}

            {/* Invalid payload / QRIS payment payload rejected */}
            {resolveError ? (
              <Alert
                tone="danger"
                title={resolveError.title}
                message={resolveError.message}
                nextStep={
                  resolveError.nextStep ??
                  "Pastikan Anda memindai QR Identitas Pemasok Kulakan (bukan QRIS pembayaran)."
                }
              />
            ) : null}

            {/* Non-active resolved states */}
            {identity && identity.status === "revoked" ? (
              <Alert
                tone="danger"
                title="Kartu QR Telah Dicabut"
                message={
                  identity.message ||
                  "Identitas QR ini sudah tidak berlaku atau telah diganti oleh Pemilik Toko."
                }
                nextStep="Minta kartu QR identitas terbaru dari Pemilik Toko Anda."
              />
            ) : null}

            {identity && identity.status === "inactive" ? (
              <Alert
                tone="warning"
                title="Status Kemitraan Tidak Aktif"
                message={
                  identity.message ||
                  "Mitra pemasok sedang dalam status nonaktif atau ditangguhkan."
                }
                nextStep="Hubungi Pemilik Toko untuk informasi lebih lanjut."
              />
            ) : null}

            {identity && identity.status === "not_found" ? (
              <Alert
                tone="warning"
                title="QR Tidak Ditemukan"
                message={
                  identity.message ||
                  "Kode identitas QR tidak terdaftar pada sistem Kulakan."
                }
                nextStep="Periksa kembali kode QR yang Anda pindai."
              />
            ) : null}

            {/* Active Non-Sensitive Identity Badge + Step 2 Auth & Google Linking Gate */}
            {identity && identity.valid && identity.status === "active" ? (
              <div className="flex flex-col gap-4 border-t border-border pt-4">
                <div className="rounded-2xl border border-border bg-surface-subtle p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-primary">
                      <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                      Identitas Terdaftar
                    </span>
                    {identity.cooperation_status ? (
                      <StatusBadge
                        tone={COOP_BADGE[identity.cooperation_status]?.tone ?? "neutral"}
                        label={
                          COOP_BADGE[identity.cooperation_status]?.label ??
                          identity.cooperation_status
                        }
                      />
                    ) : null}
                  </div>
                  <p className="mt-2 text-lg font-bold text-text-primary">
                    {identity.supplier_name}
                  </p>
                  <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-text-secondary">
                    {identity.supplier_code ? (
                      <span className="font-mono font-semibold text-text-primary">
                        {identity.supplier_code}
                      </span>
                    ) : null}
                    {identity.store_name ? (
                      <>
                        <span className="text-border">&bull;</span>
                        <span className="inline-flex items-center gap-1">
                          <Store className="h-3.5 w-3.5 text-text-muted" aria-hidden="true" />
                          {identity.store_name}
                        </span>
                      </>
                    ) : null}
                  </div>
                </div>

                {googleError ? (
                  <Alert
                    tone={googleError.tone}
                    title={googleError.title}
                    message={googleError.message}
                  />
                ) : null}

                {/* Contextual Step 2 Action */}
                {qrGoogleState.kind === "pending_approval" ? (
                  <div className="flex items-start gap-2.5 rounded-2xl border border-warning-border bg-warning-soft p-4 text-xs">
                    <Clock className="mt-0.5 h-5 w-5 shrink-0 text-warning" aria-hidden="true" />
                    <div>
                      <p className="font-bold text-text-primary">Menunggu Persetujuan Toko</p>
                      <p className="mt-1 leading-relaxed text-text-secondary">
                        {qrGoogleState.message}
                      </p>
                    </div>
                  </div>
                ) : qrGoogleState.kind === "confirm_link_existing" ? (
                  <form
                    onSubmit={(e) => void handleConfirmLinkExisting(e)}
                    className="flex flex-col gap-3 rounded-2xl border border-border bg-surface-subtle p-4"
                  >
                    <p className="text-xs font-semibold text-text-primary">
                      Verifikasi Akun Lama ({qrGoogleState.googleEmail})
                    </p>
                    <p className="text-[11px] leading-relaxed text-text-secondary">
                      {qrGoogleState.message}
                    </p>
                    <PasswordInput
                      name="existing_supplier_password"
                      label="Kata Sandi Kulakan"
                      placeholder="Masukkan kata sandi akun Anda"
                      required
                      disabled={googleBusy}
                      value={existingPassword}
                      leftAddon={<Lock className="h-4 w-4" />}
                      onChange={(e) => setExistingPassword(e.target.value)}
                    />
                    <Button
                      type="submit"
                      variant="primary"
                      size="md"
                      fullWidth
                      isLoading={googleBusy}
                      leftIcon={<Link2 className="h-4 w-4" />}
                    >
                      Verifikasi &amp; Tautkan Google
                    </Button>
                  </form>
                ) : authStatus === "loading" ? (
                  <div className="flex justify-center py-2">
                    <InlineLoader label="Memeriksa sesi login Anda..." />
                  </div>
                ) : authStatus === "unauthenticated" || !user ? (
                  <div className="flex flex-col gap-3">
                    <div className="flex items-start gap-2 rounded-xl border border-primary-border/60 bg-primary-soft/40 px-3.5 py-2.5 text-xs text-text-secondary">
                      <Lock
                        className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary"
                        aria-hidden="true"
                      />
                      <p>
                        {identity.has_portal_account ? (
                          <>
                            Demi privasi, pemindaian QR Identitas{" "}
                            <strong className="text-text-primary">tidak</strong> membuka data stok
                            atau membuat akun baru. Masuk dengan akun Google atau akun mitra Anda
                            untuk memverifikasi kepemilikan.
                          </>
                        ) : (
                          <>
                            Profil mitra ini{" "}
                            <strong className="text-text-primary">belum memiliki akun portal</strong>.
                            Kartu QR Identitas tidak dapat membuat akun baru. Minta{" "}
                            <Link
                              href="/supplier-portal/activate"
                              className="font-semibold text-primary underline underline-offset-2"
                            >
                              QR / Tautan Aktivasi Supplier
                            </Link>{" "}
                            resmi kepada Pemilik Toko UMKM terlebih dahulu.
                          </>
                        )}
                      </p>
                    </div>

                    {identity.has_portal_account ? (
                      <>
                        <GoogleSignInButton
                          label="Continue with Google"
                          isBusy={googleBusy}
                          nextPath={nextQrRoute}
                          supplierQrPayload={resolvedCode}
                          onCredential={handleGoogleCredential}
                          onError={handleGoogleClientError}
                        />
                        <Divider label="atau" />
                        <Link href={loginRedirectHref} className="w-full">
                          <Button
                            type="button"
                            variant="outline"
                            size="lg"
                            fullWidth
                            leftIcon={<LogIn className="h-4 w-4" />}
                          >
                            Masuk untuk Verifikasi &amp; Buka Portal
                          </Button>
                        </Link>
                      </>
                    ) : (
                      <Link href="/supplier-portal/activate" className="w-full">
                        <Button
                          type="button"
                          variant="primary"
                          size="lg"
                          fullWidth
                          leftIcon={<QrCode className="h-4 w-4" />}
                        >
                          Buka Halaman Aktivasi Undangan Supplier
                        </Button>
                      </Link>
                    )}
                  </div>
                ) : user.role === "supplier" ? (
                  isVerifying ? (
                    <div className="flex justify-center py-3">
                      <InlineLoader label="Memverifikasi kepemilikan kartu QR Anda..." />
                    </div>
                  ) : verification?.verified ? (
                    <div className="flex flex-col gap-3 rounded-2xl border border-success/40 bg-success/10 p-4">
                      <div className="flex items-start gap-2.5">
                        <CheckCircle2
                          className="mt-0.5 h-5 w-5 shrink-0 text-success"
                          aria-hidden="true"
                        />
                        <div className="text-xs">
                          <p className="font-bold text-text-primary">
                            Kepemilikan QR Terverifikasi
                          </p>
                          <p className="mt-0.5 text-text-secondary">
                            {verification.message ||
                              `Halo ${verification.supplier_name}, kartu QR cocok dengan akun Anda.`}
                          </p>
                        </div>
                      </div>
                      <Button
                        type="button"
                        variant="primary"
                        size="lg"
                        fullWidth
                        onClick={() => router.push("/supplier-portal")}
                      >
                        Buka Portal Tracking Saya
                        <ArrowRight className="ml-1.5 h-4 w-4" aria-hidden="true" />
                      </Button>
                    </div>
                  ) : verifyError ? (
                    <div className="flex flex-col gap-3">
                      <div className="flex items-start gap-2.5 rounded-2xl border border-danger/40 bg-danger/10 p-4 text-xs">
                        <XCircle
                          className="mt-0.5 h-5 w-5 shrink-0 text-danger"
                          aria-hidden="true"
                        />
                        <div>
                          <p className="font-bold text-danger">{verifyError.title}</p>
                          <p className="mt-0.5 text-text-secondary">{verifyError.message}</p>
                        </div>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => router.push("/supplier-portal")}
                          className="flex-1"
                        >
                          Buka Portal Milik Saya
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          isLoading={isLoggingOut}
                          leftIcon={<LogOut className="h-3.5 w-3.5" />}
                          onClick={() => void handleSwitchAccount()}
                        >
                          Ganti Akun
                        </Button>
                      </div>
                    </div>
                  ) : null
                ) : (
                  <div className="flex flex-col gap-3">
                    <Alert
                      tone="info"
                      title="Sesi Peran Toko Terdeteksi"
                      message={`Anda sedang masuk sebagai ${ROLE_LABELS[user.role]} (${user.full_name}). Portal ini khusus untuk mitra pemasok.`}
                      nextStep="Untuk menerima barang titipan dengan QR ini, gunakan menu Penerimaan Konsinyasi atau keluar untuk masuk dengan akun pemasok."
                    />
                    <div className="flex flex-wrap gap-2">
                      <Button
                        type="button"
                        variant="primary"
                        size="sm"
                        onClick={() => router.push(getRoleLandingRoute(user))}
                        className="flex-1"
                      >
                        Kembali ke Workspace Saya
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        isLoading={isLoggingOut}
                        leftIcon={<LogOut className="h-3.5 w-3.5" />}
                        onClick={() => void handleSwitchAccount()}
                      >
                        Keluar &amp; Ganti Akun
                      </Button>
                    </div>
                  </div>
                )}
              </div>
            ) : null}
          </CardContent>
        </Card>

        <div className="flex items-start gap-2.5 rounded-2xl border border-border bg-surface-subtle px-4 py-3 text-[11px] leading-relaxed text-text-muted">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
          <p>
            QR Identitas Pemasok Kulakan berbeda dari QRIS pembayaran dan hanya menyimpan token
            acak non-rahasia tanpa kredensial, UUID internal, atau data finansial.
          </p>
        </div>
      </main>
    </div>
  );
}
