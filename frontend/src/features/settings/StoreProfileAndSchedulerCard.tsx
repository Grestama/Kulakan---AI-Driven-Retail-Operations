"use client";

import * as React from "react";
import { CalendarClock, RefreshCw, Store } from "lucide-react";
import { notificationService, traceabilityService } from "@/services";
import type {
  DailyExpirySchedulerStatusResponse,
  StoreBusinessProfileResponse,
} from "@/types/traceability";
import { formatDateTimeID } from "@/lib/utils/format";
import { useToast } from "@/components/feedback";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Checkbox,
  Select,
  Skeleton,
} from "@/components/ui";

export function StoreProfileAndSchedulerCard() {
  const { pushToast } = useToast();
  const [profile, setProfile] = React.useState<StoreBusinessProfileResponse | null>(null);
  const [scheduler, setScheduler] = React.useState<DailyExpirySchedulerStatusResponse | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [saving, setSaving] = React.useState(false);
  const [runningManual, setRunningManual] = React.useState(false);

  const load = React.useCallback(async () => {
    setLoading(true);
    try {
      const [p, s] = await Promise.all([
        traceabilityService.getStoreProfile(),
        traceabilityService.getExpirySchedulerStatus(),
      ]);
      setProfile(p);
      setScheduler(s);
    } catch {
      // Non-blocking secondary settings card
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void load();
  }, [load]);

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!profile) return;
    setSaving(true);
    try {
      const updated = await traceabilityService.updateStoreProfile({
        business_type: profile.business_type,
        consignment_enabled: profile.consignment_enabled,
        expiry_usable_until_policy: profile.expiry_usable_until_policy,
      });
      setProfile(updated);
      pushToast({
        tone: "success",
        title: "Profil bisnis tersimpan",
        message: "Pengaturan jenis usaha, visibilitas konsinyasi & kebijakan FEFO diperbarui.",
      });
    } catch (err) {
      pushToast({
        tone: "danger",
        title: "Gagal menyimpan profil bisnis",
        message: err instanceof Error ? err.message : "Terjadi kesalahan.",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleManualSweep = async () => {
    setRunningManual(true);
    try {
      const res = await notificationService.evaluateAlerts();
      pushToast({
        tone: "success",
        title: "Pemeriksaan peringatan selesai",
        message: `Dibuat: ${res.created_count} baru, ${res.deduplicated_existing_count} tetap aktif, ${res.auto_resolved_count} selesai.`,
      });
      await load();
    } catch (err) {
      pushToast({
        tone: "danger",
        title: "Gagal menjalankan pemeriksaan peringatan",
        message: err instanceof Error ? err.message : "Coba lagi.",
      });
    } finally {
      setRunningManual(false);
    }
  };

  if (loading) {
    return <Skeleton className="h-44 w-full rounded-xl" />;
  }

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      {profile && (
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Store className="h-5 w-5 text-primary" />
              <div>
                <CardTitle>Profil Operasional Toko (Phase 12)</CardTitle>
                <CardDescription>
                  Pisahkan alur UMKM kuliner dari konsinyasi tanpa menghapus data historis.
                </CardDescription>
              </div>
            </div>
          </CardHeader>
          <CardContent>
            <form onSubmit={(e) => void handleSaveProfile(e)} className="space-y-4">
              <Select
                label="Jenis Usaha"
                value={profile.business_type}
                onChange={(e) =>
                  setProfile({
                    ...profile,
                    business_type: e.target.value as StoreBusinessProfileResponse["business_type"],
                  })
                }
                options={[
                  { value: "culinary", label: "Kuliner / F&B (Fokus Nota Pintar & Bahan Baku)" },
                  { value: "retail_consignment", label: "Toko Oleh-Oleh / Konsinyasi" },
                  { value: "hybrid", label: "Hybrid (Kuliner + Konsinyasi)" },
                ]}
              />
              <Select
                label="Kebijakan Kelayakan Tanggal Kedaluwarsa (Belanja Besok)"
                value={profile.expiry_usable_until_policy}
                onChange={(e) =>
                  setProfile({
                    ...profile,
                    expiry_usable_until_policy: e.target
                      .value as StoreBusinessProfileResponse["expiry_usable_until_policy"],
                  })
                }
                options={[
                  {
                    value: "inclusive_expiry_date",
                    label: "Layak sampai tepat tanggal kedaluwarsa (expiry_date >= target)",
                  },
                  {
                    value: "strict_before_expiry",
                    label: "Ketat: harus sebelum tanggal kedaluwarsa (expiry_date > target)",
                  },
                ]}
              />
              <Checkbox
                label="Aktifkan modul Penerimaan Konsinyasi pada navigasi utama"
                checked={profile.consignment_enabled}
                onChange={(e) =>
                  setProfile({ ...profile, consignment_enabled: e.target.checked })
                }
              />
              <div className="flex justify-end">
                <Button type="submit" variant="primary" size="sm" isLoading={saving}>
                  Simpan Profil Bisnis
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      {scheduler && (
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <CalendarClock className="h-5 w-5 text-primary" />
                <div>
                  <CardTitle>Pemantauan Kedaluwarsa Harian</CardTitle>
                  <CardDescription>
                    Scheduler harian tunggal terintegrasi dengan tombol &ldquo;Periksa
                    Peringatan&rdquo; (idempoten).
                  </CardDescription>
                </div>
              </div>
              <Badge tone={scheduler.running ? "success" : "neutral"}>
                {scheduler.running ? "Aktif" : "Siaga"}
              </Badge>
            </div>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="grid grid-cols-2 gap-2 rounded-lg border border-border bg-muted/30 p-3">
              <div>
                <span className="text-muted-foreground">Status Terakhir</span>
                <p className="font-semibold">{scheduler.last_run_status}</p>
              </div>
              <div>
                <span className="text-muted-foreground">Terakhir Dijalankan</span>
                <p className="font-semibold">
                  {scheduler.last_run_at ? formatDateTimeID(scheduler.last_run_at) : "Belum pernah"}
                </p>
              </div>
              <div>
                <span className="text-muted-foreground">Batch Terverifikasi / Perkiraan</span>
                <p className="font-semibold">
                  {scheduler.last_run_confirmed_batches_checked} terverifikasi ·{" "}
                  {scheduler.last_run_estimated_batches_checked} perkiraan
                </p>
              </div>
              <div>
                <span className="text-muted-foreground">Batch Tanpa Tanggal ED</span>
                <p className="font-semibold">{scheduler.last_run_missing_expiry_batches} batch</p>
              </div>
            </div>
            <p className="text-muted-foreground">{scheduler.manual_fallback_note}</p>
            <div className="flex justify-end">
              <Button
                type="button"
                variant="outline"
                size="sm"
                isLoading={runningManual}
                onClick={() => void handleManualSweep()}
                leftIcon={<RefreshCw className="h-3.5 w-3.5" />}
              >
                Periksa Peringatan
              </Button>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
