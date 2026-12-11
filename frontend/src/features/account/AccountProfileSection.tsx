"use client";

import * as React from "react";
import {
  CheckCircle2,
  KeyRound,
  Laptop,
  Lock,
  LogOut,
  RefreshCw,
  Save,
  ShieldCheck,
  Store,
  Trash2,
  User,
} from "lucide-react";
import { useAuth } from "@/features/auth/AuthProvider";
import {
  GoogleSignInButton,
  type GoogleCredentialResult,
  type GoogleSignInError,
} from "@/features/auth/GoogleSignInButton";
import { authService } from "@/services/auth.service";
import { formatDateID, formatDateTimeID } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type { AccountProfile, AccountStatus, UserSessionSummary } from "@/types/auth";
import { Alert, ErrorState, InlineLoader } from "@/components/feedback";
import { UserRoleBadge } from "@/components/shared";
import {
  Avatar,
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Input,
  StatusBadge,
} from "@/components/ui";

const ACCOUNT_STATUS_META: Record<
  AccountStatus,
  { label: string; tone: "success" | "warning" | "danger" | "neutral" }
> = {
  active: { label: "Aktif", tone: "success" },
  pending: { label: "Menunggu Persetujuan", tone: "warning" },
  suspended: { label: "Ditangguhkan", tone: "warning" },
  disabled: { label: "Dinonaktifkan", tone: "danger" },
};

function summarizeUserAgent(raw: string | null): string {
  if (!raw) return "Perangkat tidak diketahui";
  const ua = raw.toLowerCase();
  const browser = ua.includes("edg")
    ? "Microsoft Edge"
    : ua.includes("chrome")
      ? "Google Chrome"
      : ua.includes("firefox")
        ? "Mozilla Firefox"
        : ua.includes("safari")
          ? "Safari"
          : "Browser / Klien API";
  const os = ua.includes("windows")
    ? "Windows"
    : ua.includes("android")
      ? "Android"
      : ua.includes("iphone") || ua.includes("ipad")
        ? "iOS"
        : ua.includes("mac os")
          ? "macOS"
          : ua.includes("linux")
            ? "Linux"
            : "";
  return os ? `${browser} · ${os}` : browser;
}

export interface AccountProfileSectionProps {
  /** Compact heading style when embedded inside Settings or Supplier Portal tab 06. */
  compact?: boolean;
}

/**
 * Self-service Account Profile, Google Identity Link & Active Session Manager (Subphase 14.9).
 * Clearly separates internal Kulakan account data from provider-sourced Google attributes.
 */
export function AccountProfileSection({ compact = false }: AccountProfileSectionProps) {
  const { logout, refreshUser } = useAuth();

  const [profile, setProfile] = React.useState<AccountProfile | null>(null);
  const [sessions, setSessions] = React.useState<UserSessionSummary[]>([]);
  const [isLoading, setIsLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const [fullName, setFullName] = React.useState("");
  const [isSaving, setIsSaving] = React.useState(false);
  const [isLinkingGoogle, setIsLinkingGoogle] = React.useState(false);
  const [revokingId, setRevokingId] = React.useState<string | null>(null);
  const [feedback, setFeedback] = React.useState<{
    tone: "success" | "danger" | "warning" | "info";
    title: string;
    message: string;
  } | null>(null);

  const loadAccountData = React.useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const [prof, sess] = await Promise.all([
        authService.getMyAccountProfile(),
        authService.listMySessions(),
      ]);
      setProfile(prof);
      setFullName(prof.full_name);
      setSessions(sess.items);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err.userMessage
          : "Informasi akun Anda belum dapat dimuat saat ini.",
      );
    } finally {
      setIsLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadAccountData();
  }, [loadAccountData]);

  const handleSaveName = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!profile) return;
    const trimmed = fullName.trim();
    if (trimmed.length < 2) {
      setFeedback({
        tone: "warning",
        title: "Nama terlalu pendek",
        message: "Nama tampilan internal minimal 2 karakter.",
      });
      return;
    }
    setIsSaving(true);
    setFeedback(null);
    try {
      const updated = await authService.updateMyAccountProfile(trimmed);
      setProfile(updated);
      setFullName(updated.full_name);
      await refreshUser();
      setFeedback({
        tone: "success",
        title: "Profil diperbarui",
        message: "Nama tampilan internal Kulakan Anda berhasil disimpan.",
      });
    } catch (err) {
      setFeedback({
        tone: "danger",
        title: "Gagal menyimpan profil",
        message:
          err instanceof ApiClientError
            ? err.userMessage
            : "Terjadi kendala saat menyimpan perubahan profil.",
      });
    } finally {
      setIsSaving(false);
    }
  };

  const handleLinkGoogle = async ({ idToken, nonce }: GoogleCredentialResult) => {
    setIsLinkingGoogle(true);
    setFeedback(null);
    try {
      const updated = await authService.linkGoogleToCurrentUser(idToken, nonce);
      setProfile(updated);
      await refreshUser();
      setFeedback({
        tone: "success",
        title: "Akun Google tertaut",
        message: "Mulai sekarang Anda dapat masuk dengan satu klik menggunakan Continue with Google.",
      });
    } catch (err) {
      setFeedback({
        tone: "danger",
        title: "Gagal menautkan Google",
        message:
          err instanceof ApiClientError
            ? err.userMessage
            : "Identitas Google tidak dapat dihubungkan saat ini.",
      });
    } finally {
      setIsLinkingGoogle(false);
    }
  };

  const handleGoogleError = (err: GoogleSignInError) => {
    setFeedback({
      tone: err.kind === "cancelled" ? "info" : "warning",
      title: err.kind === "cancelled" ? "Penautan dibatalkan" : "Kendala Google Sign-In",
      message: err.message,
    });
  };

  const handleRevokeSession = async (session: UserSessionSummary) => {
    setRevokingId(session.id);
    setFeedback(null);
    try {
      await authService.revokeMySession(session.id);
      if (session.is_current) {
        await logout();
        return;
      }
      setSessions((prev) => prev.filter((item) => item.id !== session.id));
      setFeedback({
        tone: "success",
        title: "Sesi dicabut",
        message: "Sesi perangkat tersebut telah diakhiri.",
      });
    } catch (err) {
      setFeedback({
        tone: "danger",
        title: "Gagal mencabut sesi",
        message:
          err instanceof ApiClientError
            ? err.userMessage
            : "Sesi tidak dapat dicabut saat ini.",
      });
    } finally {
      setRevokingId(null);
    }
  };

  if (isLoading && !profile) {
    return (
      <div className="flex min-h-[10rem] items-center justify-center rounded-3xl border border-border bg-surface p-6">
        <InlineLoader label="Memuat informasi akun & keamanan..." />
      </div>
    );
  }

  if (error && !profile) {
    return (
      <ErrorState
        title="Gagal memuat profil akun"
        description={error}
        onRetry={() => void loadAccountData()}
      />
    );
  }

  if (!profile) return null;

  const statusMeta = ACCOUNT_STATUS_META[profile.account_status] ?? {
    label: profile.account_status,
    tone: "neutral" as const,
  };
  const nameChanged = fullName.trim() !== profile.full_name;

  return (
    <div className="flex flex-col gap-4">
      {!compact ? (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-bold tracking-tight text-text-primary sm:text-2xl">
              Profil &amp; Pengaturan Akun
            </h1>
            <p className="mt-0.5 text-sm text-text-secondary">
              Kelola data profil internal Kulakan, identitas login Google, dan sesi perangkat aktif.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              leftIcon={<RefreshCw className="h-3.5 w-3.5" />}
              onClick={() => void loadAccountData()}
            >
              Muat Ulang
            </Button>
            <Button
              type="button"
              variant="danger"
              size="sm"
              leftIcon={<LogOut className="h-3.5 w-3.5" />}
              onClick={() => void logout()}
            >
              Keluar
            </Button>
          </div>
        </div>
      ) : null}

      {feedback ? (
        <Alert tone={feedback.tone} title={feedback.title} message={feedback.message} />
      ) : null}

      {/* Symmetrical 2-Column Comparison: Internal Kulakan Profile vs Google Identity */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 lg:items-stretch">
        <Card className="flex h-full flex-col">
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <div>
                <CardTitle className="text-base">Informasi Akun Internal Kulakan</CardTitle>
                <CardDescription>
                  Data peran, status akun, dan nama tampilan di dalam sistem Kulakan.
                </CardDescription>
              </div>
              <StatusBadge tone={statusMeta.tone} label={statusMeta.label} />
            </div>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col justify-between gap-4">
            <div className="flex items-center gap-3.5 rounded-2xl border border-border bg-surface-subtle p-3.5">
              <Avatar name={profile.full_name} src={profile.avatar_url} size="lg" />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-bold text-text-primary">{profile.full_name}</p>
                <p className="truncate text-xs text-text-muted">{profile.email}</p>
                <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                  <UserRoleBadge role={profile.role} />
                  {profile.email_verified ? (
                    <Badge tone="success">Email Terverifikasi</Badge>
                  ) : null}
                </div>
              </div>
            </div>

            <form onSubmit={(e) => void handleSaveName(e)} className="flex flex-col gap-3">
              <Input
                name="internal_full_name"
                label="Nama Tampilan Internal (Dapat Diubah)"
                value={fullName}
                disabled={isSaving}
                leftAddon={<User className="h-4 w-4" />}
                onChange={(e) => setFullName(e.target.value)}
              />

              <div className="rounded-xl border border-border bg-surface-subtle/60 px-3.5 py-2.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 font-medium text-text-secondary">
                    <Lock className="h-3.5 w-3.5 text-text-muted" aria-hidden="true" />
                    Email Utama (Terkunci)
                  </span>
                  <span className="truncate font-mono text-[11px] text-text-primary">
                    {profile.email}
                  </span>
                </div>
                <p className="mt-1 text-[11px] text-text-muted">
                  Email tidak dapat diubah langsung dari halaman ini untuk menjaga integritas
                  verifikasi identitas.
                </p>
              </div>

              <div className="flex justify-end">
                <Button
                  type="submit"
                  variant="primary"
                  size="sm"
                  disabled={!nameChanged || isSaving}
                  isLoading={isSaving}
                  leftIcon={<Save className="h-3.5 w-3.5" />}
                >
                  Simpan Nama
                </Button>
              </div>
            </form>

            <dl className="divide-y divide-border/70 border-t border-border/70 pt-2 text-xs">
              {profile.store_name ? (
                <div className="flex items-center justify-between gap-2 py-2">
                  <dt className="inline-flex items-center gap-1.5 text-text-muted">
                    <Store className="h-3.5 w-3.5" aria-hidden="true" />
                    Toko Terkait
                  </dt>
                  <dd className="font-semibold text-text-primary">{profile.store_name}</dd>
                </div>
              ) : null}
              {profile.supplier_code ? (
                <div className="flex items-center justify-between gap-2 py-2">
                  <dt className="inline-flex items-center gap-1.5 text-text-muted">
                    <Lock className="h-3.5 w-3.5" aria-hidden="true" />
                    Identitas Pemasok
                  </dt>
                  <dd className="font-mono font-semibold text-text-primary">
                    {profile.supplier_name} ({profile.supplier_code})
                  </dd>
                </div>
              ) : null}
              <div className="flex items-center justify-between gap-2 py-2">
                <dt className="text-text-muted">Akun Dibuat</dt>
                <dd className="font-medium text-text-primary">
                  {formatDateID(profile.created_at)}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-2 py-2 last:pb-0">
                <dt className="text-text-muted">Login Terakhir</dt>
                <dd className="font-medium text-text-primary">
                  {profile.last_login_at ? formatDateTimeID(profile.last_login_at) : "-"}
                </dd>
              </div>
            </dl>
          </CardContent>
        </Card>

        <Card className="flex h-full flex-col">
          <CardHeader>
            <CardTitle className="text-base">Identitas Login &amp; Sumber Google</CardTitle>
            <CardDescription>
              Informasi asli dari penyedia autentikasi (dipisahkan dari data internal Kulakan).
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col justify-between gap-4">
            <div>
              <p className="mb-2 text-xs font-semibold text-text-muted">Metode Login Aktif</p>
              <div className="flex flex-wrap gap-2">
                {profile.auth_providers.includes("google") ? (
                  <Badge tone="success">
                    <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                    Google OIDC
                  </Badge>
                ) : null}
                {profile.has_local_credentials ? (
                  <Badge tone="info">
                    <KeyRound className="h-3.5 w-3.5" aria-hidden="true" />
                    Email &amp; Sandi Kulakan
                  </Badge>
                ) : null}
              </div>
            </div>

            {profile.google_identity ? (
              <div className="rounded-2xl border border-success-border bg-success-soft/40 p-4 text-xs">
                <div className="flex items-center gap-3">
                  <Avatar
                    name={
                      profile.google_identity.provider_display_name ||
                      profile.google_identity.provider_email ||
                      "G"
                    }
                    src={profile.google_identity.provider_avatar_url}
                    size="md"
                  />
                  <div className="min-w-0 flex-1">
                    <p className="inline-flex items-center gap-1 font-bold text-success">
                      <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                      Terhubung dengan Google
                    </p>
                    <p className="truncate font-semibold text-text-primary">
                      {profile.google_identity.provider_display_name ?? "-"}
                    </p>
                    <p className="truncate text-text-secondary">
                      {profile.google_identity.provider_email ?? "-"}
                    </p>
                  </div>
                </div>
                <dl className="mt-3 space-y-1.5 border-t border-success-border/60 pt-2.5 text-[11px]">
                  <div className="flex justify-between gap-2">
                    <dt className="text-text-muted">Status Email Google:</dt>
                    <dd className="font-semibold text-text-primary">
                      {profile.google_identity.provider_email_verified
                        ? "Terverifikasi"
                        : "Belum terverifikasi"}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-text-muted">Tertaut Sejak:</dt>
                    <dd className="font-medium text-text-primary">
                      {formatDateTimeID(profile.google_identity.linked_at)}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-text-muted">Login Google Terakhir:</dt>
                    <dd className="font-medium text-text-primary">
                      {profile.google_identity.last_authenticated_at
                        ? formatDateTimeID(profile.google_identity.last_authenticated_at)
                        : "-"}
                    </dd>
                  </div>
                </dl>
              </div>
            ) : (
              <div className="flex flex-col gap-3 rounded-2xl border border-dashed border-border p-4">
                <p className="text-xs font-semibold text-text-primary">
                  Akun Google belum tertaut
                </p>
                <p className="text-xs leading-relaxed text-text-secondary">
                  Hubungkan akun Google Anda untuk login lebih cepat tanpa mengetik kata sandi.
                  Penautan memakai Google <code>sub</code> unik agar akun tidak terduplikasi.
                </p>
                <GoogleSignInButton
                  label="Continue with Google"
                  isBusy={isLinkingGoogle}
                  onCredential={handleLinkGoogle}
                  onError={handleGoogleError}
                />
              </div>
            )}

            <div className="rounded-xl border border-border bg-surface-subtle px-3.5 py-2.5 text-[11px] leading-relaxed text-text-muted">
              Scope minimum Google: <code>openid</code>, <code>email</code>, <code>profile</code>.
              Kulakan tidak mengakses Gmail, Google Drive, atau Calendar Anda.
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Active Sessions */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between gap-3 pb-3">
          <div>
            <CardTitle className="text-base">Sesi Login Aktif ({sessions.length})</CardTitle>
            <CardDescription>
              Daftar perangkat yang sedang masuk ke akun Anda.
            </CardDescription>
          </div>
          {compact ? (
            <Button
              type="button"
              variant="danger"
              size="sm"
              leftIcon={<LogOut className="h-3.5 w-3.5" />}
              onClick={() => void logout()}
              className="shrink-0 whitespace-nowrap"
            >
              Keluar
            </Button>
          ) : null}
        </CardHeader>
        <CardContent>
          {sessions.length === 0 ? (
            <p className="rounded-2xl border border-dashed border-border p-4 text-center text-xs text-text-muted">
              Tidak ada sesi aktif lainnya.
            </p>
          ) : (
            <div className="divide-y divide-border rounded-2xl border border-border bg-surface-subtle/40">
              {sessions.map((sess) => (
                <div
                  key={sess.id}
                  className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-xs"
                >
                  <div className="flex min-w-0 items-start gap-2.5">
                    <Laptop
                      className="mt-0.5 h-4 w-4 shrink-0 text-primary"
                      aria-hidden="true"
                    />
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold text-text-primary">
                          {summarizeUserAgent(sess.user_agent)}
                        </span>
                        {sess.is_current ? <Badge tone="success">Sesi Ini</Badge> : null}
                      </div>
                      <p className="mt-0.5 text-[11px] text-text-muted">
                        Aktif terakhir {formatDateTimeID(sess.last_used_at)}
                        {sess.ip_address ? ` · IP ${sess.ip_address}` : ""} &middot; Berakhir{" "}
                        {formatDateID(sess.expires_at)}
                      </p>
                    </div>
                  </div>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    isLoading={revokingId === sess.id}
                    leftIcon={<Trash2 className="h-3.5 w-3.5" />}
                    onClick={() => void handleRevokeSession(sess)}
                    className="shrink-0 whitespace-nowrap"
                  >
                    {sess.is_current ? "Keluar" : "Cabut"}
                  </Button>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
