"use client";

import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  Clock,
  Link2,
  Lock,
  LogIn,
  Mail,
  Phone,
  QrCode,
  Store,
  Truck,
  User,
  UserPlus,
} from "lucide-react";
import { useAuth } from "@/features/auth/AuthProvider";
import {
  GoogleSignInButton,
  type GoogleCredentialResult,
  type GoogleSignInError,
} from "@/features/auth/GoogleSignInButton";
import type { AuthVisualMode } from "@/features/auth/Kulakan3DScene";
import { StoreProfileFields } from "@/features/auth/StoreProfileFields";
import { canAccessRoute, getRoleLandingRoute, ROLE_LABELS } from "@/lib/permissions/rbac";
import { cn } from "@/lib/utils/cn";
import { authService, supplierService } from "@/services";
import { ApiClientError } from "@/types/api";
import type {
  ExpiryUsablePolicy,
  GoogleAuthOutcomeResponse,
  StoreBusinessType,
  UserRole,
} from "@/types/auth";
import type { PublicActivationResolveResponse } from "@/types/shipment";
import { Alert } from "@/components/feedback/Alert";
import { LoadingState } from "@/components/feedback/StateViews";
import { BrandLogo } from "@/components/shared/BusinessComponents";
import { Avatar, Button, Card, Divider, Input, PasswordInput } from "@/components/ui";

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export interface LoginFormProps {
  initialMode?: "login" | "register";
  onModeChange?: (mode: AuthVisualMode) => void;
  onRedirectingChange?: (redirecting: boolean) => void;
}

type ErrorBanner = {
  tone: "danger" | "warning" | "info";
  title: string;
  message: string;
  nextStep?: string;
};

type ActiveGoogleFlow =
  | { kind: "none" }
  | {
      kind: "link_required";
      continuationToken: string;
      googleEmail: string;
      googleName: string | null;
      googleAvatarUrl: string | null;
      existingRole: UserRole | null;
      message: string;
    }
  | {
      kind: "onboarding_required";
      continuationToken: string;
      googleEmail: string;
      googleName: string | null;
      googleAvatarUrl: string | null;
    }
  | {
      kind: "account_pending";
      email: string | null;
      message: string;
    };

function evaluatePasswordStrength(rawPassword: string) {
  const hasMinLength = rawPassword.length >= 8;
  const hasLetter = /[a-zA-Z]/.test(rawPassword);
  const hasDigit = /\d/.test(rawPassword);
  const hasBonus =
    rawPassword.length >= 12 ||
    (/[^a-zA-Z0-9]/.test(rawPassword) && /[A-Z]/.test(rawPassword) && /[a-z]/.test(rawPassword));

  const baseCount = Number(hasMinLength) + Number(hasLetter) + Number(hasDigit);
  const score =
    rawPassword.length === 0 ? 0 : baseCount < 3 ? Math.max(1, baseCount) : hasBonus ? 4 : 3;

  const meta: Record<number, { label: string; barColor: string; textColor: string }> = {
    0: { label: "", barColor: "bg-border-subtle", textColor: "text-text-muted" },
    1: { label: "Lemah", barColor: "bg-danger", textColor: "text-danger" },
    2: { label: "Sedang", barColor: "bg-warning", textColor: "text-warning" },
    3: { label: "Cukup", barColor: "bg-primary", textColor: "text-primary" },
    4: { label: "Kuat", barColor: "bg-success", textColor: "text-success" },
  };

  return {
    isPolicyValid: hasMinLength && hasLetter && hasDigit,
    score,
    ...meta[score],
  };
}

function sanitizeNextPath(rawNext: string | null): string | null {
  if (!rawNext || !rawNext.startsWith("/") || rawNext.startsWith("//")) {
    return null;
  }
  if (
    rawNext.startsWith("/login") ||
    rawNext.startsWith("/register") ||
    rawNext.startsWith("/forbidden")
  ) {
    return null;
  }
  return rawNext;
}

function extractQrCodeFromNext(nextPath: string | null): string {
  if (!nextPath || !nextPath.startsWith("/supplier-portal/qr")) {
    return "";
  }
  const qIndex = nextPath.indexOf("?");
  if (qIndex < 0) return "";
  try {
    const params = new URLSearchParams(nextPath.slice(qIndex + 1));
    return params.get("code")?.trim() ?? "";
  } catch {
    return "";
  }
}

function mapGoogleErrorCode(rawCode: string): ErrorBanner {
  const code = rawCode.trim().toLowerCase();
  switch (code) {
    case "cancelled":
      return {
        tone: "info",
        title: "Login Google Dibatalkan",
        message: "Pemilihan akun Google dibatalkan.",
      };
    case "account_pending_approval":
      return {
        tone: "warning",
        title: "Akun Menunggu Persetujuan",
        message: "Akun menunggu persetujuan Pemilik Toko.",
      };
    case "account_suspended":
      return {
        tone: "danger",
        title: "Akun Ditangguhkan",
        message: "Akun Anda sedang ditangguhkan sementara.",
      };
    case "account_disabled":
      return {
        tone: "danger",
        title: "Akun Dinonaktifkan",
        message: "Akun Anda telah dinonaktifkan.",
      };
    case "store_inactive":
      return {
        tone: "warning",
        title: "Toko Tidak Aktif",
        message: "Toko Anda sedang tidak aktif.",
      };
    case "google_token_expired":
      return {
        tone: "warning",
        title: "Sesi Google Kedaluwarsa",
        message: "Ulangi klik Continue with Google.",
      };
    case "google_token_replayed":
      return {
        tone: "warning",
        title: "Token Sudah Digunakan",
        message: "Ulangi klik Continue with Google.",
      };
    case "google_email_missing":
    case "google_email_unverified":
      return {
        tone: "danger",
        title: "Email Google Belum Terverifikasi",
        message: "Gunakan akun Google dengan email terverifikasi.",
      };
    case "google_identity_conflict":
    case "google_identity_already_linked":
      return {
        tone: "danger",
        title: "Konflik Identitas Google",
        message: "Akun ini sudah tertaut ke akun Google lain.",
      };
    case "supplier_email_verification_required":
      return {
        tone: "danger",
        title: "Email Pemasok Tidak Cocok",
        message: "Email tidak cocok dengan email undangan mitra.",
      };
    case "supplier_already_linked":
      return {
        tone: "danger",
        title: "Profil Pemasok Sudah Tertaut",
        message: "Kartu QR pemasok ini sudah terhubung ke akun lain.",
      };
    case "supplier_qr_invalid":
      return {
        tone: "danger",
        title: "QR Pemasok Tidak Berlaku",
        message: "Kartu QR telah dicabut atau tidak valid.",
      };
    case "supplier_identity_qr_not_activation":
    case "supplier_invitation_required":
      return {
        tone: "danger",
        title: "Pendaftaran Supplier Memerlukan Undangan",
        message: "Akun pemasok hanya aktif lewat QR atau tautan undangan UMKM.",
      };
    case "activation_token_expired":
    case "activation_token_revoked":
    case "activation_token_used":
      return {
        tone: "danger",
        title: "Undangan Aktivasi Tidak Berlaku",
        message: "Undangan aktivasi sudah digunakan atau kedaluwarsa.",
      };
    case "invalid_state":
      return {
        tone: "warning",
        title: "Validasi Keamanan OAuth Gagal",
        message: "Silakan ulangi tombol Continue with Google.",
      };
    default:
      return {
        tone: "danger",
        title: "Autentikasi Google Gagal",
        message: "Gagal memverifikasi akun Google. Coba lagi nanti.",
      };
  }
}

export function LoginForm({
  initialMode = "login",
  onModeChange,
  onRedirectingChange,
}: LoginFormProps) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const {
    status,
    user,
    login,
    registerUmkm,
    establishAuthenticatedUser,
    sessionNotice,
    clearSessionNotice,
  } = useAuth();

  const queryMode = searchParams.get("mode");
  const queryAccount = searchParams.get("account");
  const resolvedInitialMode: "login" | "register" =
    initialMode === "register" || queryMode === "register" ? "register" : "login";

  const [authMode, setAuthMode] = React.useState<"login" | "register">(resolvedInitialMode);
  const [registerAccountKind, setRegisterAccountKind] = React.useState<"umkm" | "supplier">(
    queryAccount === "supplier" ? "supplier" : "umkm",
  );

  // Sign-In state
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [fieldErrors, setFieldErrors] = React.useState<{ email?: string; password?: string }>({});

  // UMKM Sign-Up (2 steps) state
  const [registerStep, setRegisterStep] = React.useState<1 | 2>(1);
  const [regFullName, setRegFullName] = React.useState("");
  const [regEmail, setRegEmail] = React.useState("");
  const [regPassword, setRegPassword] = React.useState("");
  const [regConfirmPassword, setRegConfirmPassword] = React.useState("");
  const [regStoreName, setRegStoreName] = React.useState("");
  const [regBusinessType, setRegBusinessType] = React.useState<StoreBusinessType>("culinary");
  const [regTimezone, setRegTimezone] = React.useState("Asia/Jakarta");
  const [regExpiryDays, setRegExpiryDays] = React.useState(3);
  const [regExpiryPolicy, setRegExpiryPolicy] =
    React.useState<ExpiryUsablePolicy>("inclusive_expiry_date");
  const [regConsignmentEnabled, setRegConsignmentEnabled] = React.useState(false);
  const [regAcceptedTerms, setRegAcceptedTerms] = React.useState(false);
  const [regErrors, setRegErrors] = React.useState<{
    fullName?: string;
    email?: string;
    password?: string;
    confirmPassword?: string;
    storeName?: string;
    terms?: string;
  }>({});

  // Supplier Sign-Up (2 steps via UMKM invitation QR/token) state
  const [supStep, setSupStep] = React.useState<1 | 2>(1);
  const [supTokenInput, setSupTokenInput] = React.useState(searchParams.get("token")?.trim() ?? "");
  const [supResolvedInvite, setSupResolvedInvite] =
    React.useState<PublicActivationResolveResponse | null>(null);
  const [isResolvingInvite, setIsResolvingInvite] = React.useState(false);
  const [supFullName, setSupFullName] = React.useState("");
  const [supEmail, setSupEmail] = React.useState("");
  const [supPassword, setSupPassword] = React.useState("");
  const [supConfirmPassword, setSupConfirmPassword] = React.useState("");
  const [supWhatsapp, setSupWhatsapp] = React.useState("");
  const [supErrors, setSupErrors] = React.useState<{
    token?: string;
    fullName?: string;
    email?: string;
    password?: string;
    confirmPassword?: string;
  }>({});

  const [submitError, setSubmitError] = React.useState<ErrorBanner | null>(null);
  const [successNotice, setSuccessNotice] = React.useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = React.useState(false);
  const [isGoogleBusy, setIsGoogleBusy] = React.useState(false);
  const [showFallbackRedirect, setShowFallbackRedirect] = React.useState(false);
  const hasNavigatedRef = React.useRef(false);

  // Google account-linking & onboarding state
  const [googleFlow, setGoogleFlow] = React.useState<ActiveGoogleFlow>({ kind: "none" });
  const [linkPassword, setLinkPassword] = React.useState("");
  const [onboardFullName, setOnboardFullName] = React.useState("");
  const [onboardStoreName, setOnboardStoreName] = React.useState("");
  const [onboardTimezone, setOnboardTimezone] = React.useState("Asia/Jakarta");
  const [onboardBusinessType, setOnboardBusinessType] =
    React.useState<StoreBusinessType>("culinary");
  const [onboardExpiryDays, setOnboardExpiryDays] = React.useState(3);
  const [onboardExpiryPolicy, setOnboardExpiryPolicy] =
    React.useState<ExpiryUsablePolicy>("inclusive_expiry_date");
  const [onboardConsignmentEnabled, setOnboardConsignmentEnabled] = React.useState(false);

  const reason = searchParams.get("reason");
  const nextPath = sanitizeNextPath(searchParams.get("next"));
  const nextQrCode = React.useMemo(() => extractQrCodeFromNext(nextPath), [nextPath]);
  const umkmPasswordStrength = React.useMemo(
    () => evaluatePasswordStrength(regPassword),
    [regPassword],
  );
  const supPasswordStrength = React.useMemo(
    () => evaluatePasswordStrength(supPassword),
    [supPassword],
  );

  React.useEffect(() => {
    const nextVisual: AuthVisualMode =
      googleFlow.kind === "onboarding_required" ? "onboarding" : authMode;
    onModeChange?.(nextVisual);
  }, [authMode, googleFlow.kind, onModeChange]);

  React.useEffect(() => {
    const errParam = searchParams.get("google_error");
    if (errParam) {
      if (errParam.toLowerCase() === "account_pending_approval") {
        setGoogleFlow({
          kind: "account_pending",
          email: searchParams.get("email"),
          message: "Akun Google Anda menunggu persetujuan Pemilik Toko.",
        });
      } else {
        setSubmitError(mapGoogleErrorCode(errParam));
      }
      return;
    }

    const flowParam = searchParams.get("google_flow");
    const tokenParam = searchParams.get("token");
    if (flowParam === "onboarding" && tokenParam) {
      const qEmail = searchParams.get("email") ?? "";
      const qName = searchParams.get("name");
      setOnboardFullName(qName ?? "");
      setGoogleFlow({
        kind: "onboarding_required",
        continuationToken: tokenParam,
        googleEmail: qEmail,
        googleName: qName,
        googleAvatarUrl: null,
      });
    } else if (flowParam === "link" && tokenParam) {
      setGoogleFlow({
        kind: "link_required",
        continuationToken: tokenParam,
        googleEmail: searchParams.get("email") ?? "",
        googleName: searchParams.get("name"),
        googleAvatarUrl: null,
        existingRole: null,
        message: "Masukkan kata sandi Kulakan Anda untuk menautkan akun Google.",
      });
    }
  }, [searchParams, nextQrCode]);

  const navigateOnce = React.useCallback(
    (destination: string) => {
      if (hasNavigatedRef.current) return;
      hasNavigatedRef.current = true;
      onRedirectingChange?.(true);
      router.replace(destination);
    },
    [router, onRedirectingChange],
  );

  // Pre-warm destination bundle in background while user fills the auth form so entry is instant
  React.useEffect(() => {
    if (status !== "unauthenticated") return;
    hasNavigatedRef.current = false;
    onRedirectingChange?.(false);
    setShowFallbackRedirect(false);
    if (typeof router.prefetch === "function") {
      const target =
        nextPath ??
        (authMode === "register" && registerAccountKind === "supplier"
          ? "/supplier-portal"
          : "/dashboard");
      router.prefetch(target);
    }
  }, [status, authMode, registerAccountKind, nextPath, router, onRedirectingChange]);

  const authenticatedDestination =
    status === "authenticated" && user
      ? nextPath && canAccessRoute(user, nextPath)
        ? nextPath
        : getRoleLandingRoute(user)
      : null;

  React.useEffect(() => {
    if (!authenticatedDestination) return;
    navigateOnce(authenticatedDestination);
    const timer = window.setTimeout(() => {
      setShowFallbackRedirect(true);
    }, 3500);
    return () => window.clearTimeout(timer);
  }, [authenticatedDestination, navigateOnce]);

  if (status === "loading") {
    return (
      <LoadingState
        title="Memeriksa sesi masuk..."
        description="Mohon tunggu sebentar."
        className="w-full max-w-md"
      />
    );
  }

  if (status === "authenticated" && user && authenticatedDestination) {
    return (
      <LoadingState
        title="Berhasil masuk! Membuka workspace..."
        description="Menyiapkan halaman utama Anda."
        className="w-full max-w-md"
        action={
          showFallbackRedirect ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              rightIcon={<ArrowRight className="h-3.5 w-3.5" />}
              onClick={() => window.location.assign(authenticatedDestination)}
            >
              Buka Halaman Sekarang
            </Button>
          ) : undefined
        }
      />
    );
  }

  const switchAuthMode = (target: "login" | "register") => {
    setAuthMode(target);
    setSubmitError(null);
    setSuccessNotice(null);
    setFieldErrors({});
    setRegErrors({});
    setSupErrors({});
    if (target === "register") {
      setRegisterStep(1);
      setSupStep(supResolvedInvite ? 2 : 1);
    }
  };

  const switchAccountKind = (kind: "umkm" | "supplier") => {
    setRegisterAccountKind(kind);
    setSubmitError(null);
    setSuccessNotice(null);
    setRegErrors({});
    setSupErrors({});
  };

  const handleGoogleOutcome = (res: GoogleAuthOutcomeResponse) => {
    if (res.outcome === "authenticated" && res.user) {
      setSuccessNotice(res.message || "Berhasil masuk dengan akun Google.");
      establishAuthenticatedUser(res.user);
      const destination =
        nextPath && canAccessRoute(res.user, nextPath)
          ? nextPath
          : getRoleLandingRoute(res.user);
      navigateOnce(destination);
      return;
    }

    if (res.outcome === "link_required" && res.continuation_token) {
      setLinkPassword("");
      setGoogleFlow({
        kind: "link_required",
        continuationToken: res.continuation_token,
        googleEmail: res.google_email ?? "",
        googleName: res.google_name,
        googleAvatarUrl: res.google_avatar_url,
        existingRole: res.existing_role,
        message: res.message,
      });
      return;
    }

    if (res.outcome === "onboarding_required" && res.continuation_token) {
      setOnboardFullName(res.google_name ?? "");
      setOnboardStoreName("");
      setOnboardBusinessType("culinary");
      setOnboardConsignmentEnabled(false);
      setOnboardExpiryDays(3);
      setOnboardExpiryPolicy("inclusive_expiry_date");
      setGoogleFlow({
        kind: "onboarding_required",
        continuationToken: res.continuation_token,
        googleEmail: res.google_email ?? "",
        googleName: res.google_name,
        googleAvatarUrl: res.google_avatar_url,
      });
      return;
    }

    if (res.outcome === "account_pending") {
      setGoogleFlow({
        kind: "account_pending",
        email: res.google_email,
        message: res.message,
      });
    }
  };

  const handleApiFailure = (error: unknown, fallbackTitle: string) => {
    if (error instanceof ApiClientError) {
      if (error.code === "ACCOUNT_PENDING_APPROVAL") {
        setGoogleFlow({
          kind: "account_pending",
          email: null,
          message: error.userMessage,
        });
        return;
      }
      if (error.isNetworkError || error.isTimeoutError) {
        setSubmitError({
          tone: "warning",
          title: "Koneksi Terputus",
          message: error.userMessage,
          nextStep: "Periksa koneksi internet Anda lalu coba kembali.",
        });
        return;
      }
      setSubmitError({
        tone: "danger",
        title: error.userTitle || fallbackTitle,
        message: error.userMessage,
        nextStep: error.nextStep,
      });
      return;
    }
    setSubmitError({
      tone: "danger",
      title: fallbackTitle,
      message: "Terjadi kendala saat memproses autentikasi Anda.",
      nextStep: "Coba kembali beberapa saat lagi.",
    });
  };

  const handleGoogleCredential = async ({ idToken, nonce }: GoogleCredentialResult) => {
    setSubmitError(null);
    setSuccessNotice(null);
    clearSessionNotice();
    setIsGoogleBusy(true);
    try {
      const activeActivationToken =
        authMode === "register" && registerAccountKind === "supplier" && supResolvedInvite
          ? supTokenInput.trim()
          : undefined;
      const res = await authService.verifyGoogleIdToken({
        id_token: idToken,
        nonce,
        ...(nextQrCode ? { supplier_qr_payload: nextQrCode } : {}),
        ...(activeActivationToken ? { activation_token: activeActivationToken } : {}),
      });
      handleGoogleOutcome(res);
    } catch (error) {
      handleApiFailure(error, "Autentikasi Google Gagal");
    } finally {
      setIsGoogleBusy(false);
    }
  };

  const handleGoogleClientError = (err: GoogleSignInError) => {
    setSubmitError({
      tone: err.kind === "cancelled" ? "info" : err.kind === "network" ? "warning" : "danger",
      title:
        err.kind === "cancelled"
          ? "Login Google Dibatalkan"
          : err.kind === "network"
            ? "Gangguan Jaringan Google"
            : "Autentikasi Google Gagal",
      message: err.message,
    });
  };

  const handleSubmitLinkExisting = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (googleFlow.kind !== "link_required") return;
    if (!linkPassword) {
      setSubmitError({
        tone: "warning",
        title: "Kata Sandi Wajib Diisi",
        message: "Masukkan kata sandi Kulakan Anda.",
      });
      return;
    }
    setSubmitError(null);
    setIsGoogleBusy(true);
    try {
      const res = await authService.linkExistingGoogleAccount({
        continuation_token: googleFlow.continuationToken,
        password: linkPassword,
        ...(nextQrCode ? { supplier_qr_payload: nextQrCode } : {}),
      });
      handleGoogleOutcome(res);
    } catch (error) {
      handleApiFailure(error, "Gagal Menautkan Akun Google");
    } finally {
      setIsGoogleBusy(false);
    }
  };

  const handleSubmitOnboarding = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (googleFlow.kind !== "onboarding_required") return;
    setSubmitError(null);

    if (onboardFullName.trim().length < 2 || onboardStoreName.trim().length < 2) {
      setSubmitError({
        tone: "warning",
        title: "Data Belum Lengkap",
        message: "Nama lengkap dan nama toko minimal 2 karakter.",
      });
      return;
    }
    setIsGoogleBusy(true);
    try {
      const res = await authService.onboardGoogleUmkm({
        continuation_token: googleFlow.continuationToken,
        full_name: onboardFullName.trim(),
        store_name: onboardStoreName.trim(),
        timezone: onboardTimezone,
        business_type: onboardBusinessType,
        consignment_enabled: onboardConsignmentEnabled,
        expiry_warning_days: onboardExpiryDays,
        expiry_usable_until_policy: onboardExpiryPolicy,
      });
      handleGoogleOutcome(res);
    } catch (error) {
      handleApiFailure(error, "Pendaftaran Toko Gagal");
    } finally {
      setIsGoogleBusy(false);
    }
  };

  const resetGoogleFlow = () => {
    setGoogleFlow({ kind: "none" });
    setSubmitError(null);
    setSuccessNotice(null);
    setLinkPassword("");
  };

  const validateLogin = (): boolean => {
    const errors: { email?: string; password?: string } = {};
    const trimmedEmail = email.trim();

    if (!trimmedEmail) {
      errors.email = "Email wajib diisi.";
    } else if (!EMAIL_PATTERN.test(trimmedEmail)) {
      errors.email = "Format email belum valid.";
    }

    if (!password) {
      errors.password = "Kata sandi wajib diisi.";
    }

    setFieldErrors(errors);
    return Object.keys(errors).length === 0;
  };

  const handleSubmitLogin = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSubmitError(null);
    setSuccessNotice(null);
    clearSessionNotice();

    if (!validateLogin()) {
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
      navigateOnce(destination);
    } catch (error) {
      if (error instanceof ApiClientError) {
        setSubmitError({
          tone: "danger",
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
          tone: "danger",
          title: "Gagal masuk",
          message: "Kendala saat memproses permintaan masuk.",
          nextStep: "Coba kembali beberapa saat lagi.",
        });
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  const validateRegisterStep1 = (): boolean => {
    const nextErrors: typeof regErrors = {};
    const cleanName = regFullName.trim();
    const cleanEmail = regEmail.trim();

    if (cleanName.length < 2) {
      nextErrors.fullName = "Nama minimal 2 karakter.";
    }
    if (!cleanEmail) {
      nextErrors.email = "Email wajib diisi.";
    } else if (!EMAIL_PATTERN.test(cleanEmail)) {
      nextErrors.email = "Format email belum valid.";
    }
    if (!umkmPasswordStrength.isPolicyValid) {
      nextErrors.password = "Minimal 8 karakter dengan huruf & angka.";
    }
    if (regConfirmPassword !== regPassword) {
      nextErrors.confirmPassword = "Kata sandi tidak cocok.";
    }

    setRegErrors((prev) => ({ ...prev, ...nextErrors }));
    return Object.keys(nextErrors).length === 0;
  };

  const handleContinueToStep2 = () => {
    setSubmitError(null);
    setRegErrors({});
    if (validateRegisterStep1()) {
      setRegisterStep(2);
    }
  };

  const handleSubmitRegisterUmkm = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSubmitError(null);
    setSuccessNotice(null);
    clearSessionNotice();

    const step2Errors: typeof regErrors = {};
    if (regStoreName.trim().length < 2) {
      step2Errors.storeName = "Nama toko minimal 2 karakter.";
    }
    if (!regAcceptedTerms) {
      step2Errors.terms = "Harap centang konfirmasi pemilik usaha.";
    }
    if (Object.keys(step2Errors).length > 0) {
      setRegErrors(step2Errors);
      return;
    }

    setIsSubmitting(true);
    try {
      const createdUser = await registerUmkm({
        full_name: regFullName.trim(),
        email: regEmail.trim().toLowerCase(),
        password: regPassword,
        store_name: regStoreName.trim(),
        business_type: regBusinessType,
        timezone: regTimezone,
        consignment_enabled: regConsignmentEnabled,
        expiry_warning_days: regExpiryDays,
        expiry_usable_until_policy: regExpiryPolicy,
      });
      navigateOnce(getRoleLandingRoute(createdUser));
    } catch (error) {
      if (error instanceof ApiClientError) {
        if (error.code === "EMAIL_ALREADY_REGISTERED") {
          setRegisterStep(1);
          setRegErrors({ email: "Email sudah terdaftar." });
        }
        setSubmitError({
          tone: "danger",
          title: error.userTitle || "Pendaftaran Gagal",
          message: error.userMessage,
          nextStep: error.nextStep,
        });
      } else {
        setSubmitError({
          tone: "danger",
          title: "Pendaftaran Gagal",
          message: "Kendala saat membuat workspace.",
          nextStep: "Coba kembali sebentar lagi.",
        });
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleResolveSupplierInvite = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSubmitError(null);
    setSupErrors({});
    const cleaned = supTokenInput.trim();
    if (cleaned.length < 10) {
      setSupErrors({ token: "Masukkan kode QR atau token undangan resmi dari UMKM." });
      return;
    }
    setIsResolvingInvite(true);
    try {
      const res = await supplierService.resolvePublicActivationInvitation(cleaned);
      setSupResolvedInvite(res);
      if (!supFullName.trim()) {
        setSupFullName(res.supplier_name);
      }
      setSupStep(2);
    } catch (error) {
      handleApiFailure(error, "Undangan Tidak Valid");
    } finally {
      setIsResolvingInvite(false);
    }
  };

  const handleSubmitRegisterSupplier = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSubmitError(null);
    setSuccessNotice(null);
    clearSessionNotice();

    const errs: typeof supErrors = {};
    if (supFullName.trim().length < 2) {
      errs.fullName = "Nama minimal 2 karakter.";
    }
    if (!supEmail.trim()) {
      errs.email = "Email wajib diisi.";
    } else if (!EMAIL_PATTERN.test(supEmail.trim())) {
      errs.email = "Format email belum valid.";
    }
    if (!supPasswordStrength.isPolicyValid) {
      errs.password = "Minimal 8 karakter dengan huruf & angka.";
    }
    if (supConfirmPassword !== supPassword) {
      errs.confirmPassword = "Kata sandi tidak cocok.";
    }
    if (Object.keys(errs).length > 0) {
      setSupErrors(errs);
      return;
    }

    setIsSubmitting(true);
    try {
      const res = await authService.registerSupplier({
        activation_token: supTokenInput.trim(),
        full_name: supFullName.trim(),
        email: supEmail.trim().toLowerCase(),
        password: supPassword,
        ...(supWhatsapp.trim() ? { whatsapp_phone: supWhatsapp.trim() } : {}),
      });
      if (res.outcome === "authenticated" && res.user) {
        establishAuthenticatedUser(res.user);
        navigateOnce("/supplier-portal");
        return;
      }
      setGoogleFlow({
        kind: "account_pending",
        email: supEmail.trim().toLowerCase(),
        message: res.message,
      });
    } catch (error) {
      handleApiFailure(error, "Aktivasi Akun Supplier Gagal");
    } finally {
      setIsSubmitting(false);
    }
  };

  // Sub-view 1: Account Pending Approval
  if (googleFlow.kind === "account_pending") {
    return (
      <Card padding="lg" emphasis="strong" className="animate-auth-swap w-full max-w-md shadow-md">
        <div className="mb-4 flex flex-col items-start gap-3">
          <BrandLogo />
          <div className="inline-flex h-10 w-10 items-center justify-center rounded-2xl border border-warning-border bg-warning-soft text-warning">
            <Clock className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <h1 className="text-xl font-bold tracking-tight text-text-primary">
              Akun Menunggu Persetujuan
            </h1>
            <p className="mt-1 text-sm text-text-secondary">{googleFlow.message}</p>
            {googleFlow.email ? (
              <p className="mt-1.5 font-mono text-xs text-text-muted">{googleFlow.email}</p>
            ) : null}
          </div>
        </div>
        <Button
          type="button"
          variant="outline"
          fullWidth
          leftIcon={<ArrowLeft className="h-4 w-4" />}
          onClick={resetGoogleFlow}
        >
          Kembali
        </Button>
      </Card>
    );
  }

  // Sub-view 2: Verified Account Linking
  if (googleFlow.kind === "link_required") {
    return (
      <Card padding="lg" emphasis="strong" className="animate-auth-swap w-full max-w-md shadow-md">
        <div className="mb-4 flex flex-col items-start gap-2.5">
          <BrandLogo />
          <h1 className="text-xl font-bold tracking-tight text-text-primary">
            Tautkan Akun Google Anda
          </h1>
          <p className="text-xs text-text-secondary">{googleFlow.message}</p>
        </div>

        <div className="mb-4 flex items-center gap-3 rounded-2xl border border-border bg-surface-subtle p-3">
          <Avatar
            name={googleFlow.googleName || googleFlow.googleEmail || "G"}
            src={googleFlow.googleAvatarUrl}
            size="md"
          />
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-semibold text-text-primary">
              {googleFlow.googleName || "Akun Google"}
            </p>
            <p className="truncate text-xs text-text-muted">{googleFlow.googleEmail}</p>
            {googleFlow.existingRole ? (
              <p className="mt-0.5 text-[11px] font-medium text-primary">
                {ROLE_LABELS[googleFlow.existingRole]}
              </p>
            ) : null}
          </div>
        </div>

        {submitError ? (
          <Alert
            tone={submitError.tone}
            title={submitError.title}
            message={submitError.message}
            nextStep={submitError.nextStep}
            className="mb-4"
          />
        ) : null}

        <form onSubmit={(e) => void handleSubmitLinkExisting(e)} className="flex flex-col gap-3.5">
          <PasswordInput
            name="link_password"
            label="Kata Sandi Kulakan Saat Ini"
            placeholder="Masukkan kata sandi"
            autoComplete="current-password"
            required
            disabled={isGoogleBusy}
            value={linkPassword}
            leftAddon={<Lock className="h-4 w-4" />}
            onChange={(e) => setLinkPassword(e.target.value)}
          />
          <Button
            type="submit"
            variant="primary"
            size="lg"
            fullWidth
            isLoading={isGoogleBusy}
            loadingText="Menautkan..."
            leftIcon={<Link2 className="h-4 w-4" />}
          >
            Verifikasi &amp; Tautkan Google
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            disabled={isGoogleBusy}
            leftIcon={<ArrowLeft className="h-4 w-4" />}
            onClick={resetGoogleFlow}
          >
            Batal
          </Button>
        </form>
      </Card>
    );
  }

  // Sub-view 3: Concise Google UMKM Onboarding
  if (googleFlow.kind === "onboarding_required") {
    return (
      <Card padding="lg" emphasis="strong" className="animate-auth-swap w-full max-w-md shadow-md">
        <div className="mb-4 flex flex-col items-start gap-2.5">
          <BrandLogo />
          <div>
            <h1 className="text-xl font-bold tracking-tight text-text-primary">
              Lengkapi Akun Kulakan
            </h1>
            <p className="mt-0.5 text-xs text-text-secondary">
              Pendaftaran Workspace UMKM Baru
            </p>
          </div>
        </div>

        <div className="mb-4 flex items-center gap-3 rounded-2xl border border-success-border bg-success-soft/60 p-2.5">
          <Avatar
            name={googleFlow.googleName || googleFlow.googleEmail || "G"}
            src={googleFlow.googleAvatarUrl}
            size="sm"
          />
          <div className="min-w-0 flex-1">
            <p className="flex items-center gap-1 text-[11px] font-semibold text-success">
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              Terverifikasi
            </p>
            <p className="truncate text-xs font-medium text-text-primary">
              {googleFlow.googleEmail}
            </p>
          </div>
        </div>

        {submitError ? (
          <Alert
            tone={submitError.tone}
            title={submitError.title}
            message={submitError.message}
            nextStep={submitError.nextStep}
            className="mb-4"
          />
        ) : null}

        <form onSubmit={(e) => void handleSubmitOnboarding(e)} className="flex flex-col gap-3">
          <Input
            name="onboard_full_name"
            label="Nama Lengkap"
            placeholder="Contoh: Sari Kusuma"
            required
            disabled={isGoogleBusy}
            value={onboardFullName}
            leftAddon={<User className="h-4 w-4" />}
            onChange={(e) => setOnboardFullName(e.target.value)}
          />

          <StoreProfileFields
            idPrefix="onboard_store"
            storeName={onboardStoreName}
            onStoreNameChange={setOnboardStoreName}
            businessType={onboardBusinessType}
            onBusinessTypeChange={(nextType, defaultConsign) => {
              setOnboardBusinessType(nextType);
              setOnboardConsignmentEnabled(defaultConsign);
            }}
            timezone={onboardTimezone}
            onTimezoneChange={setOnboardTimezone}
            expiryWarningDays={onboardExpiryDays}
            onExpiryWarningDaysChange={setOnboardExpiryDays}
            expiryPolicy={onboardExpiryPolicy}
            onExpiryPolicyChange={setOnboardExpiryPolicy}
            consignmentEnabled={onboardConsignmentEnabled}
            onConsignmentEnabledChange={setOnboardConsignmentEnabled}
            disabled={isGoogleBusy}
          />

          <Button
            type="submit"
            variant="primary"
            size="lg"
            fullWidth
            isLoading={isGoogleBusy}
            loadingText="Menyiapkan..."
            className="mt-1"
          >
            Buat Toko &amp; Masuk Dashboard
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            disabled={isGoogleBusy}
            leftIcon={<ArrowLeft className="h-4 w-4" />}
            onClick={resetGoogleFlow}
          >
            Kembali
          </Button>
        </form>
      </Card>
    );
  }

  const isSupplierQrVerification = Boolean(
    nextPath &&
      (nextPath === "/supplier-portal/qr" ||
        nextPath.startsWith("/supplier-portal/qr?") ||
        nextPath.startsWith("/supplier-portal/qr/")),
  );

  const expiredBannerMessage =
    sessionNotice ??
    (reason === "session_expired" ? "Sesi berakhir. Silakan masuk kembali." : null);

  return (
    <Card padding="lg" emphasis="strong" className="w-full max-w-md shadow-md">
      {/* Compact Brand Header + 2-Tab Mode Switcher */}
      <div className="mb-5 flex flex-col gap-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <BrandLogo />
          <div
            role="tablist"
            aria-label="Pilih mode autentikasi"
            className="inline-flex rounded-2xl border border-border-subtle bg-surface-subtle p-1"
          >
            <button
              type="button"
              role="tab"
              aria-selected={authMode === "login"}
              onClick={() => switchAuthMode("login")}
              className={cn(
                "rounded-xl px-4 py-1.5 text-xs font-bold transition-all duration-150",
                authMode === "login"
                  ? "bg-primary text-primary-foreground shadow-xs"
                  : "text-text-secondary hover:text-text-primary",
              )}
            >
              Masuk
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={authMode === "register"}
              onClick={() => switchAuthMode("register")}
              className={cn(
                "rounded-xl px-4 py-1.5 text-xs font-bold transition-all duration-150",
                authMode === "register"
                  ? "bg-primary text-primary-foreground shadow-xs"
                  : "text-text-secondary hover:text-text-primary",
              )}
            >
              Daftar
            </button>
          </div>
        </div>

        <h1
          key={`${authMode}-${registerAccountKind}`}
          className="animate-auth-swap text-xl font-bold tracking-tight text-text-primary sm:text-2xl"
        >
          {authMode === "login"
            ? "Masuk ke Akun"
            : registerAccountKind === "umkm"
              ? "Daftar UMKM"
              : "Daftar Supplier"}
        </h1>
      </div>

      {isSupplierQrVerification ? (
        <Alert
          tone="info"
          title="Verifikasi QR Pemasok"
          message="Masuk untuk membuka Portal Pemasok."
          className="mb-4"
        />
      ) : null}

      {expiredBannerMessage ? (
        <Alert
          tone="warning"
          title="Sesi Berakhir"
          message={expiredBannerMessage}
          className="mb-4"
        />
      ) : null}

      {successNotice ? (
        <Alert tone="success" title="Berhasil" message={successNotice} className="mb-4" />
      ) : null}

      {submitError ? (
        <Alert
          tone={submitError.tone}
          title={submitError.title}
          message={submitError.message}
          nextStep={submitError.nextStep}
          className="mb-4"
        />
      ) : null}

      {authMode === "login" ? (
        <div key="login-panel" className="animate-auth-swap">
          <GoogleSignInButton
            label="Continue with Google"
            disabled={isSubmitting}
            isBusy={isGoogleBusy}
            nextPath={nextPath}
            supplierQrPayload={nextQrCode || null}
            onCredential={handleGoogleCredential}
            onError={handleGoogleClientError}
          />

          <Divider label="atau" className="my-4" />

          <form
            onSubmit={(e) => void handleSubmitLogin(e)}
            noValidate
            className="flex flex-col gap-3.5"
          >
            <Input
              name="email"
              type="email"
              label="Email"
              placeholder="nama@tokoanda.id"
              autoComplete="email"
              inputMode="email"
              required
              disabled={isSubmitting || isGoogleBusy}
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
              disabled={isSubmitting || isGoogleBusy}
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
              disabled={isGoogleBusy}
              isLoading={isSubmitting}
              loadingText="Memverifikasi..."
              leftIcon={<LogIn className="h-4 w-4" />}
              className="mt-1"
            >
              Masuk
            </Button>
          </form>

          <p className="mt-4 text-center text-xs text-text-secondary">
            Belum punya akun?{" "}
            <button
              type="button"
              onClick={() => switchAuthMode("register")}
              className="font-bold text-primary hover:text-primary-hover"
            >
              Daftar sekarang
            </button>
          </p>
        </div>
      ) : (
        <div key={`register-${registerAccountKind}`} className="animate-auth-swap">
          {/* Clean Account Kind Selector: UMKM vs Supplier */}
          <div
            role="radiogroup"
            aria-label="Jenis pendaftaran akun"
            className="mb-4 grid grid-cols-2 gap-2"
          >
            <button
              type="button"
              role="radio"
              aria-checked={registerAccountKind === "umkm"}
              onClick={() => switchAccountKind("umkm")}
              className={cn(
                "flex items-center justify-center gap-1.5 rounded-xl border-2 py-2 text-xs font-bold transition-all",
                registerAccountKind === "umkm"
                  ? "border-primary bg-primary-soft/80 text-text-primary"
                  : "border-border-subtle bg-surface text-text-secondary hover:border-border",
              )}
            >
              <Store className="h-3.5 w-3.5" aria-hidden="true" />
              <span>UMKM</span>
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={registerAccountKind === "supplier"}
              onClick={() => switchAccountKind("supplier")}
              className={cn(
                "flex items-center justify-center gap-1.5 rounded-xl border-2 py-2 text-xs font-bold transition-all",
                registerAccountKind === "supplier"
                  ? "border-primary bg-primary-soft/80 text-text-primary"
                  : "border-border-subtle bg-surface text-text-secondary hover:border-border",
              )}
            >
              <Truck className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Supplier</span>
            </button>
          </div>

          {registerAccountKind === "umkm" ? (
            <div key={`umkm-step-${registerStep}`} className="animate-auth-swap">
              {/* Minimal Inline Stepper (no extra boxed border) */}
              <div className="mb-4 flex items-center gap-3 text-xs font-semibold">
                <button
                  type="button"
                  onClick={() => setRegisterStep(1)}
                  className={cn(
                    "inline-flex items-center gap-1.5 transition-colors",
                    registerStep === 1 ? "text-primary" : "text-success",
                  )}
                >
                  <span
                    className={cn(
                      "flex h-5 w-5 items-center justify-center rounded-full text-[11px] font-bold text-white",
                      registerStep === 1 ? "bg-primary" : "bg-success",
                    )}
                  >
                    {registerStep > 1 ? <Check className="h-3 w-3" /> : "1"}
                  </span>
                  <span>Akun</span>
                </button>
                <span className="h-px flex-1 bg-border-subtle" aria-hidden="true" />
                <button
                  type="button"
                  onClick={() => {
                    if (validateRegisterStep1()) setRegisterStep(2);
                  }}
                  className={cn(
                    "inline-flex items-center gap-1.5 transition-colors",
                    registerStep === 2 ? "text-primary" : "text-text-muted",
                  )}
                >
                  <span
                    className={cn(
                      "flex h-5 w-5 items-center justify-center rounded-full text-[11px] font-bold",
                      registerStep === 2
                        ? "bg-primary text-white"
                        : "bg-surface-subtle text-text-secondary",
                    )}
                  >
                    2
                  </span>
                  <span>Toko</span>
                </button>
              </div>

              {registerStep === 1 ? (
                <>
                  <GoogleSignInButton
                    label="Daftar dengan Google"
                    disabled={isSubmitting}
                    isBusy={isGoogleBusy}
                    nextPath={nextPath}
                    onCredential={handleGoogleCredential}
                    onError={handleGoogleClientError}
                  />
                  <Divider label="atau" className="my-4" />
                </>
              ) : null}

              <form
                onSubmit={(e) => void handleSubmitRegisterUmkm(e)}
                noValidate
                className="flex flex-col gap-3"
              >
                {registerStep === 1 ? (
                  <>
                    <Input
                      name="register_full_name"
                      label="Nama Lengkap"
                      placeholder="Contoh: Budi Santoso"
                      autoComplete="name"
                      required
                      disabled={isSubmitting || isGoogleBusy}
                      value={regFullName}
                      error={regErrors.fullName}
                      leftAddon={<User className="h-4 w-4" />}
                      onChange={(e) => {
                        setRegFullName(e.target.value);
                        if (regErrors.fullName) {
                          setRegErrors((prev) => ({ ...prev, fullName: undefined }));
                        }
                      }}
                    />

                    <Input
                      name="register_email"
                      type="email"
                      label="Email"
                      placeholder="pemilik@warunganda.id"
                      autoComplete="email"
                      inputMode="email"
                      required
                      disabled={isSubmitting || isGoogleBusy}
                      value={regEmail}
                      error={regErrors.email}
                      leftAddon={<Mail className="h-4 w-4" />}
                      onChange={(e) => {
                        setRegEmail(e.target.value);
                        if (regErrors.email) {
                          setRegErrors((prev) => ({ ...prev, email: undefined }));
                        }
                      }}
                    />

                    <div>
                      <PasswordInput
                        name="register_password"
                        label="Kata Sandi"
                        placeholder="Min. 8 karakter (huruf & angka)"
                        autoComplete="new-password"
                        required
                        disabled={isSubmitting || isGoogleBusy}
                        value={regPassword}
                        error={regErrors.password}
                        leftAddon={<Lock className="h-4 w-4" />}
                        onChange={(e) => {
                          setRegPassword(e.target.value);
                          if (regErrors.password) {
                            setRegErrors((prev) => ({ ...prev, password: undefined }));
                          }
                        }}
                      />
                      <div className="mt-1.5 flex items-center gap-2">
                        <div className="grid flex-1 grid-cols-4 gap-1" aria-hidden="true">
                          {[1, 2, 3, 4].map((bar) => (
                            <span
                              key={bar}
                              className={cn(
                                "h-1 rounded-full transition-colors duration-200",
                                umkmPasswordStrength.score >= bar
                                  ? umkmPasswordStrength.barColor
                                  : "bg-surface-hover",
                              )}
                            />
                          ))}
                        </div>
                        <span
                          className={cn(
                            "text-[11px] font-semibold",
                            umkmPasswordStrength.label
                              ? umkmPasswordStrength.textColor
                              : "text-text-muted",
                          )}
                        >
                          {umkmPasswordStrength.label || "Min. 8 huruf & angka"}
                        </span>
                      </div>
                    </div>

                    <PasswordInput
                      name="register_confirm_password"
                      label="Konfirmasi Kata Sandi"
                      placeholder="Ketik ulang kata sandi"
                      autoComplete="new-password"
                      required
                      disabled={isSubmitting || isGoogleBusy}
                      value={regConfirmPassword}
                      error={regErrors.confirmPassword}
                      leftAddon={<Lock className="h-4 w-4" />}
                      onChange={(e) => {
                        setRegConfirmPassword(e.target.value);
                        if (regErrors.confirmPassword) {
                          setRegErrors((prev) => ({ ...prev, confirmPassword: undefined }));
                        }
                      }}
                    />

                    <Button
                      type="button"
                      variant="primary"
                      size="lg"
                      fullWidth
                      disabled={isGoogleBusy}
                      rightIcon={<ArrowRight className="h-4 w-4" />}
                      onClick={handleContinueToStep2}
                      className="mt-1"
                    >
                      Lanjut
                    </Button>
                  </>
                ) : (
                  <>
                    <StoreProfileFields
                      idPrefix="register_store"
                      storeName={regStoreName}
                      onStoreNameChange={(val) => {
                        setRegStoreName(val);
                        if (regErrors.storeName) {
                          setRegErrors((prev) => ({ ...prev, storeName: undefined }));
                        }
                      }}
                      storeNameError={regErrors.storeName}
                      businessType={regBusinessType}
                      onBusinessTypeChange={(nextType, defaultConsign) => {
                        setRegBusinessType(nextType);
                        setRegConsignmentEnabled(defaultConsign);
                      }}
                      timezone={regTimezone}
                      onTimezoneChange={setRegTimezone}
                      expiryWarningDays={regExpiryDays}
                      onExpiryWarningDaysChange={setRegExpiryDays}
                      expiryPolicy={regExpiryPolicy}
                      onExpiryPolicyChange={setRegExpiryPolicy}
                      consignmentEnabled={regConsignmentEnabled}
                      onConsignmentEnabledChange={setRegConsignmentEnabled}
                      disabled={isSubmitting || isGoogleBusy}
                    />

                    <div>
                      <label className="flex cursor-pointer items-center gap-2.5 px-0.5 py-1 text-xs font-medium text-text-primary">
                        <input
                          type="checkbox"
                          checked={regAcceptedTerms}
                          disabled={isSubmitting || isGoogleBusy}
                          onChange={(e) => {
                            setRegAcceptedTerms(e.target.checked);
                            if (regErrors.terms) {
                              setRegErrors((prev) => ({ ...prev, terms: undefined }));
                            }
                          }}
                          className="h-4 w-4 rounded border-border accent-primary"
                        />
                        <span>Saya mendaftar sebagai Pemilik Toko UMKM.</span>
                      </label>
                      {regErrors.terms ? (
                        <p role="alert" className="mt-1 text-xs font-medium text-danger">
                          {regErrors.terms}
                        </p>
                      ) : null}
                    </div>

                    <div className="mt-1 flex items-center gap-2.5">
                      <Button
                        type="button"
                        variant="outline"
                        size="lg"
                        disabled={isSubmitting || isGoogleBusy}
                        leftIcon={<ArrowLeft className="h-4 w-4" />}
                        onClick={() => {
                          setSubmitError(null);
                          setRegisterStep(1);
                        }}
                      >
                        Kembali
                      </Button>
                      <Button
                        type="submit"
                        variant="primary"
                        size="lg"
                        fullWidth
                        disabled={isGoogleBusy}
                        isLoading={isSubmitting}
                        loadingText="Membuat..."
                        leftIcon={<UserPlus className="h-4 w-4" />}
                      >
                        Buat Akun
                      </Button>
                    </div>
                  </>
                )}
              </form>
            </div>
          ) : (
            /* Supplier Registration (2 clean steps bound to UMKM invitation QR/token) */
            <div key={`supplier-step-${supStep}`} className="animate-auth-swap">
              <div className="mb-4 flex items-center gap-3 text-xs font-semibold">
                <button
                  type="button"
                  onClick={() => setSupStep(1)}
                  className={cn(
                    "inline-flex items-center gap-1.5 transition-colors",
                    supStep === 1 ? "text-primary" : "text-success",
                  )}
                >
                  <span
                    className={cn(
                      "flex h-5 w-5 items-center justify-center rounded-full text-[11px] font-bold text-white",
                      supStep === 1 ? "bg-primary" : "bg-success",
                    )}
                  >
                    {supStep > 1 ? <Check className="h-3 w-3" /> : "1"}
                  </span>
                  <span>Undangan</span>
                </button>
                <span className="h-px flex-1 bg-border-subtle" aria-hidden="true" />
                <span
                  className={cn(
                    "inline-flex items-center gap-1.5",
                    supStep === 2 ? "text-primary" : "text-text-muted",
                  )}
                >
                  <span
                    className={cn(
                      "flex h-5 w-5 items-center justify-center rounded-full text-[11px] font-bold",
                      supStep === 2
                        ? "bg-primary text-white"
                        : "bg-surface-subtle text-text-secondary",
                    )}
                  >
                    2
                  </span>
                  <span>Akun</span>
                </span>
              </div>

              {supStep === 1 ? (
                <form
                  onSubmit={(e) => void handleResolveSupplierInvite(e)}
                  noValidate
                  className="flex flex-col gap-3.5"
                >
                  <Input
                    name="supplier_activation_token"
                    label="Kode Undangan / QR Aktivasi"
                    placeholder="KULAKAN:ACTIVATE:V1:..."
                    required
                    disabled={isResolvingInvite}
                    value={supTokenInput}
                    error={supErrors.token}
                    leftAddon={<QrCode className="h-4 w-4" />}
                    onChange={(e) => {
                      setSupTokenInput(e.target.value);
                      if (supErrors.token) setSupErrors({});
                    }}
                  />

                  <Button
                    type="submit"
                    variant="primary"
                    size="lg"
                    fullWidth
                    isLoading={isResolvingInvite}
                    loadingText="Memeriksa undangan..."
                    rightIcon={<ArrowRight className="h-4 w-4" />}
                  >
                    Periksa Undangan
                  </Button>

                  <p className="text-center text-[11px] text-text-muted">
                    Gunakan kode atau QR undangan resmi dari Pemilik Toko UMKM mitra Anda.
                  </p>
                </form>
              ) : (
                <>
                  {supResolvedInvite ? (
                    <div className="mb-3.5 flex items-center justify-between gap-2 rounded-xl border border-success-border bg-success-soft/55 px-3 py-2 text-xs">
                      <div className="min-w-0">
                        <p className="truncate font-bold text-text-primary">
                          {supResolvedInvite.supplier_name}
                        </p>
                        <p className="truncate text-[11px] text-text-secondary">
                          {supResolvedInvite.store_name} · {supResolvedInvite.supplier_code}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          setSupStep(1);
                          setSubmitError(null);
                        }}
                        className="shrink-0 font-bold text-primary hover:underline"
                      >
                        Ganti
                      </button>
                    </div>
                  ) : null}

                  <GoogleSignInButton
                    label="Aktivasi dengan Google"
                    disabled={isSubmitting}
                    isBusy={isGoogleBusy}
                    activationToken={supTokenInput.trim()}
                    onCredential={handleGoogleCredential}
                    onError={handleGoogleClientError}
                  />

                  <Divider label="atau" className="my-3.5" />

                  <form
                    onSubmit={(e) => void handleSubmitRegisterSupplier(e)}
                    noValidate
                    className="flex flex-col gap-3"
                  >
                    <Input
                      name="supplier_full_name"
                      label="Nama Lengkap"
                      placeholder="Nama pemilik / kontak pemasok"
                      autoComplete="name"
                      required
                      disabled={isSubmitting || isGoogleBusy}
                      value={supFullName}
                      error={supErrors.fullName}
                      leftAddon={<User className="h-4 w-4" />}
                      onChange={(e) => {
                        setSupFullName(e.target.value);
                        if (supErrors.fullName) {
                          setSupErrors((prev) => ({ ...prev, fullName: undefined }));
                        }
                      }}
                    />

                    <Input
                      name="supplier_email"
                      type="email"
                      label="Email"
                      placeholder={
                        supResolvedInvite?.requires_email_match
                          ? "Sesuai email undangan toko"
                          : "kontak@pemasok.id"
                      }
                      autoComplete="email"
                      inputMode="email"
                      required
                      disabled={isSubmitting || isGoogleBusy}
                      value={supEmail}
                      error={supErrors.email}
                      leftAddon={<Mail className="h-4 w-4" />}
                      onChange={(e) => {
                        setSupEmail(e.target.value);
                        if (supErrors.email) {
                          setSupErrors((prev) => ({ ...prev, email: undefined }));
                        }
                      }}
                    />

                    <div>
                      <PasswordInput
                        name="supplier_password"
                        label="Kata Sandi"
                        placeholder="Min. 8 karakter (huruf & angka)"
                        autoComplete="new-password"
                        required
                        disabled={isSubmitting || isGoogleBusy}
                        value={supPassword}
                        error={supErrors.password}
                        leftAddon={<Lock className="h-4 w-4" />}
                        onChange={(e) => {
                          setSupPassword(e.target.value);
                          if (supErrors.password) {
                            setSupErrors((prev) => ({ ...prev, password: undefined }));
                          }
                        }}
                      />
                      <div className="mt-1.5 flex items-center gap-2">
                        <div className="grid flex-1 grid-cols-4 gap-1" aria-hidden="true">
                          {[1, 2, 3, 4].map((bar) => (
                            <span
                              key={bar}
                              className={cn(
                                "h-1 rounded-full transition-colors duration-200",
                                supPasswordStrength.score >= bar
                                  ? supPasswordStrength.barColor
                                  : "bg-surface-hover",
                              )}
                            />
                          ))}
                        </div>
                        <span
                          className={cn(
                            "text-[11px] font-semibold",
                            supPasswordStrength.label
                              ? supPasswordStrength.textColor
                              : "text-text-muted",
                          )}
                        >
                          {supPasswordStrength.label || "Min. 8 huruf & angka"}
                        </span>
                      </div>
                    </div>

                    <PasswordInput
                      name="supplier_confirm_password"
                      label="Konfirmasi Kata Sandi"
                      placeholder="Ketik ulang kata sandi"
                      autoComplete="new-password"
                      required
                      disabled={isSubmitting || isGoogleBusy}
                      value={supConfirmPassword}
                      error={supErrors.confirmPassword}
                      leftAddon={<Lock className="h-4 w-4" />}
                      onChange={(e) => {
                        setSupConfirmPassword(e.target.value);
                        if (supErrors.confirmPassword) {
                          setSupErrors((prev) => ({ ...prev, confirmPassword: undefined }));
                        }
                      }}
                    />

                    <Input
                      name="supplier_whatsapp"
                      label="No. WhatsApp (opsional)"
                      placeholder="0812xxxxxxxx"
                      inputMode="tel"
                      disabled={isSubmitting || isGoogleBusy}
                      value={supWhatsapp}
                      leftAddon={<Phone className="h-4 w-4" />}
                      onChange={(e) => setSupWhatsapp(e.target.value)}
                    />

                    <div className="mt-1 flex items-center gap-2.5">
                      <Button
                        type="button"
                        variant="outline"
                        size="lg"
                        disabled={isSubmitting || isGoogleBusy}
                        leftIcon={<ArrowLeft className="h-4 w-4" />}
                        onClick={() => setSupStep(1)}
                      >
                        Kembali
                      </Button>
                      <Button
                        type="submit"
                        variant="primary"
                        size="lg"
                        fullWidth
                        disabled={isGoogleBusy}
                        isLoading={isSubmitting}
                        loadingText="Mengaktifkan..."
                        leftIcon={<UserPlus className="h-4 w-4" />}
                      >
                        Aktifkan Akun
                      </Button>
                    </div>
                  </form>
                </>
              )}
            </div>
          )}

          <p className="mt-4 text-center text-xs text-text-secondary">
            Sudah punya akun?{" "}
            <button
              type="button"
              onClick={() => switchAuthMode("login")}
              className="font-bold text-primary hover:text-primary-hover"
            >
              Masuk di sini
            </button>
          </p>
        </div>
      )}
    </Card>
  );
}
