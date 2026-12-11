"use client";

import * as React from "react";
import Link from "next/link";
import { CheckCircle2, Clock, Lock, PlayCircle, RefreshCw, ShoppingBag } from "lucide-react";
import { shiftService } from "@/services";
import { useAuth } from "@/features/auth/AuthProvider";
import { formatDateTimeID, formatNumber } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type { CashierShiftRecord } from "@/types/shift";
import { Alert, EmptyState, ErrorState, Modal, useToast } from "@/components/feedback";
import { CurrencyDisplay } from "@/components/shared";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  DataTable,
  Input,
  PageHeader,
  StatusBadge,
  Textarea,
  type DataTableColumn,
} from "@/components/ui";

export function CashierShiftFeature() {
  const { user } = useAuth();
  const { pushToast } = useToast();
  const isCashier = user?.role === "cashier";

  const [currentShift, setCurrentShift] = React.useState<CashierShiftRecord | null>(null);
  const [shifts, setShifts] = React.useState<CashierShiftRecord[]>([]);
  const [isLoading, setIsLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiClientError | null>(null);

  // Open Shift Modal/Form
  const [openingCash, setOpeningCash] = React.useState("0");
  const [openingNotes, setOpeningNotes] = React.useState("");
  const [isOpening, setIsOpening] = React.useState(false);

  // Close Shift Modal
  const [closeModalOpen, setCloseModalOpen] = React.useState(false);
  const [actualCash, setActualCash] = React.useState("");
  const [closingNotes, setClosingNotes] = React.useState("");
  const [isClosing, setIsClosing] = React.useState(false);

  const loadShifts = React.useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const [curr, listRes] = await Promise.all([
        shiftService.getCurrentShift().catch(() => null),
        shiftService.listShifts({ limit: 30, offset: 0 }),
      ]);
      setCurrentShift(curr);
      setShifts(listRes.items);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError({
              status: 0,
              code: "UNKNOWN",
              userTitle: "Gagal memuat data shift",
              userMessage: "Riwayat shift kasir belum dapat dimuat saat ini.",
              nextStep: "Coba muat ulang.",
              isRetryable: true,
            }),
      );
    } finally {
      setIsLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadShifts();
  }, [loadShifts]);

  const handleOpenShift = async (e: React.FormEvent) => {
    e.preventDefault();
    const numeric = Number(openingCash || "0");
    if (!Number.isFinite(numeric) || numeric < 0) return;

    setIsOpening(true);
    try {
      await shiftService.openShift({
        opening_cash: numeric.toFixed(2),
        opening_notes: openingNotes.trim() || undefined,
      });
      pushToast({
        tone: "success",
        title: "Shift Kasir Dimulai",
        message: "Transaksi POS Anda sekarang otomatis tercatat ke shift aktif ini.",
      });
      setOpeningCash("0");
      setOpeningNotes("");
      await loadShifts();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal memulai shift",
        message: apiErr?.userMessage ?? "Pastikan tidak ada shift lain yang masih terbuka.",
      });
    } finally {
      setIsOpening(false);
    }
  };

  const handleCloseShift = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!currentShift) return;
    const numeric = Number(actualCash || "0");
    if (!Number.isFinite(numeric) || numeric < 0) return;

    setIsClosing(true);
    try {
      await shiftService.closeShift(currentShift.id, {
        actual_cash: numeric.toFixed(2),
        closing_notes: closingNotes.trim() || undefined,
      });
      pushToast({
        tone: "success",
        title: "Shift Ditutup & Laporan Disimpan",
        message: "Selisih kas laci dan ringkasan tunai/QRIS telah dicatat permanen.",
      });
      setCloseModalOpen(false);
      setActualCash("");
      setClosingNotes("");
      await loadShifts();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menutup shift",
        message: apiErr?.userMessage ?? "Periksa kembali nominal kas fisik.",
      });
    } finally {
      setIsClosing(false);
    }
  };

  const livePreviewVariance = React.useMemo(() => {
    if (!currentShift || !actualCash.trim()) return null;
    const actual = Number(actualCash);
    const expected = Number(currentShift.expected_cash ?? "0");
    if (!Number.isFinite(actual) || !Number.isFinite(expected)) return null;
    return actual - expected;
  }, [currentShift, actualCash]);

  const shiftColumns: DataTableColumn<CashierShiftRecord>[] = [
    {
      key: "shift",
      header: "Shift",
      render: (row) => (
        <div>
          <p className="font-mono text-xs font-semibold text-text-primary">{row.shift_number}</p>
          <p className="text-xs text-text-muted">{row.cashier_name}</p>
        </div>
      ),
    },
    {
      key: "time",
      header: "Waktu",
      render: (row) => (
        <div className="text-xs text-text-secondary">
          <p>Buka: {formatDateTimeID(row.opened_at)}</p>
          {row.closed_at ? <p>Tutup: {formatDateTimeID(row.closed_at)}</p> : null}
        </div>
      ),
    },
    {
      key: "cash",
      header: "Tunai / Kas Laci",
      render: (row) => (
        <div className="text-xs">
          <p>
            Awal: <CurrencyDisplay amount={row.opening_cash} />
          </p>
          <p>
            Penjualan Tunai: <CurrencyDisplay amount={row.cash_sales_total} />
          </p>
        </div>
      ),
    },
    {
      key: "qris",
      header: "QRIS (Non-Tunai)",
      render: (row) => <CurrencyDisplay amount={row.qris_sales_total} className="text-xs" />,
    },
    {
      key: "variance",
      header: "Selisih Kas",
      render: (row) => {
        if (row.status === "open" || row.cash_variance === null) {
          return <span className="text-xs text-text-muted">Shift berjalan</span>;
        }
        const v = Number(row.cash_variance);
        return (
          <Badge tone={v === 0 ? "success" : v > 0 ? "info" : "danger"}>
            {v > 0 ? "+" : ""}
            <CurrencyDisplay amount={row.cash_variance} />
          </Badge>
        );
      },
    },
    {
      key: "status",
      header: "Status",
      render: (row) => (
        <StatusBadge
          tone={row.status === "open" ? "info" : "success"}
          label={row.status === "open" ? "Aktif" : "Ditutup"}
        />
      ),
    },
  ];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={isCashier ? "Shift Kasir Saya" : "Aktivitas Shift Kasir"}
        description={
          isCashier
            ? "Mulai shift dengan kas awal, pantau penjualan tunai vs QRIS, dan verifikasi kas fisik saat tutup shift."
            : "Pantau shift kasir yang sedang aktif, riwayat tutup shift, dan selisih kas fisik."
        }
        breadcrumbs={[{ label: "Kulakan" }, { label: "Shift Kasir" }]}
        actions={
          <div className="flex flex-wrap gap-2">
            <Link href="/pos">
              <Button variant="outline" size="sm" leftIcon={<ShoppingBag className="h-4 w-4" />}>
                Buka POS
              </Button>
            </Link>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => void loadShifts()}
              leftIcon={<RefreshCw className="h-4 w-4" />}
            >
              Muat Ulang
            </Button>
          </div>
        }
      />

      {currentShift ? (
        <Card variant="tonal-blue" padding="lg">
          <div className="flex flex-col gap-5 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex flex-col gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="success">Shift Sedang Berjalan</Badge>
                <span className="font-mono text-xs font-semibold text-text-secondary">
                  {currentShift.shift_number}
                </span>
              </div>
              <p className="text-lg font-bold text-text-primary">
                Dibuka pada {formatDateTimeID(currentShift.opened_at)}
              </p>
              <div className="grid grid-cols-2 gap-3 pt-1 sm:grid-cols-4">
                <div className="rounded-xl border border-border bg-surface p-3">
                  <p className="text-[11px] font-semibold uppercase text-text-muted">Modal Kas Awal</p>
                  <CurrencyDisplay amount={currentShift.opening_cash} className="mt-1 block text-base" />
                </div>
                <div className="rounded-xl border border-border bg-surface p-3">
                  <p className="text-[11px] font-semibold uppercase text-text-muted">Penjualan Tunai</p>
                  <CurrencyDisplay amount={currentShift.cash_sales_total} className="mt-1 block text-base" />
                </div>
                <div className="rounded-xl border border-border bg-surface p-3">
                  <p className="text-[11px] font-semibold uppercase text-text-muted">Estimasi Kas Laci</p>
                  <CurrencyDisplay
                    amount={currentShift.expected_cash ?? "0"}
                    className="mt-1 block text-base text-primary"
                  />
                </div>
                <div className="rounded-xl border border-border bg-surface p-3">
                  <p className="text-[11px] font-semibold uppercase text-text-muted">
                    QRIS (Non-Tunai)
                  </p>
                  <CurrencyDisplay amount={currentShift.qris_sales_total} className="mt-1 block text-base" />
                </div>
              </div>
              <p className="text-xs text-text-secondary">
                {formatNumber(currentShift.total_transactions_count)} transaksi lunas ·{" "}
                {formatNumber(currentShift.pending_transactions_count)} menunggu pembayaran.{" "}
                Pembayaran QRIS tidak dihitung sebagai kas fisik laci.
              </p>
            </div>
            <div className="flex shrink-0 flex-col gap-2 sm:flex-row lg:flex-col">
              <Button
                variant="danger"
                size="lg"
                leftIcon={<Lock className="h-4 w-4" />}
                onClick={() => {
                  setActualCash(String(Number(currentShift.expected_cash ?? "0")));
                  setCloseModalOpen(true);
                }}
              >
                Tutup Shift &amp; Hitung Kas
              </Button>
            </div>
          </div>
        </Card>
      ) : (
        <Card padding="lg">
          <CardHeader>
            <div className="flex items-center gap-2">
              <PlayCircle className="h-5 w-5 text-primary" aria-hidden="true" />
              <CardTitle>Mulai Shift Baru</CardTitle>
            </div>
            <CardDescription>
              Catat nominal uang tunai awal di laci sebelum melayani transaksi pelanggan.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleOpenShift} className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <Input
                label="Kas Awal Laci (Rp)"
                type="number"
                min={0}
                step="100"
                value={openingCash}
                onChange={(e) => setOpeningCash(e.target.value)}
                required
              />
              <Input
                label="Catatan Shift (Opsional)"
                placeholder="Contoh: Shift Pagi"
                value={openingNotes}
                onChange={(e) => setOpeningNotes(e.target.value)}
              />
              <div className="flex items-end">
                <Button
                  type="submit"
                  variant="primary"
                  fullWidth
                  isLoading={isOpening}
                  leftIcon={<Clock className="h-4 w-4" />}
                >
                  Mulai Shift Sekarang
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      {/* Shift History */}
      <Card padding="lg">
        <CardHeader>
          <CardTitle>{isCashier ? "Riwayat Shift Saya" : "Riwayat Seluruh Shift Kasir"}</CardTitle>
          <CardDescription>
            Shift yang telah ditutup bersifat permanen beserta catatan selisih kas fisiknya.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {error ? (
            <ErrorState
              title={error.userTitle}
              description={error.userMessage}
              onRetry={() => void loadShifts()}
            />
          ) : (
              <DataTable
                columns={shiftColumns}
                data={shifts}
                rowKey={(row) => row.id}
              isLoading={isLoading}
              emptyState={
                <EmptyState
                  icon={<CheckCircle2 className="h-7 w-7 text-text-muted" />}
                  title="Belum Ada Riwayat Shift"
                  description="Mulai shift kasir pertama Anda di formulir di atas."
                />
              }
            />
          )}
        </CardContent>
      </Card>

      {/* Close Shift Modal */}
      <Modal
        open={closeModalOpen}
        onClose={() => setCloseModalOpen(false)}
        title="Tutup Shift & Verifikasi Kas Fisik"
        size="md"
      >
        {currentShift ? (
          <form onSubmit={handleCloseShift} className="flex flex-col gap-4">
            <Alert
              tone="info"
              title="Perhitungan Kas Laci (Khusus Tunai)"
              message="Pembayaran QRIS dicatat terpisah dan tidak dimasukkan ke estimasi kas fisik laci."
            />
            <div className="grid grid-cols-2 gap-3 rounded-xl border border-border bg-surface-subtle p-3 text-xs">
              <div>
                <p className="text-text-muted">Kas Awal + Penjualan Tunai</p>
                <CurrencyDisplay
                  amount={currentShift.expected_cash ?? "0"}
                  className="mt-0.5 block text-sm"
                />
              </div>
              <div>
                <p className="text-text-muted">Total QRIS (Non-Tunai)</p>
                <CurrencyDisplay
                  amount={currentShift.qris_sales_total}
                  className="mt-0.5 block text-sm"
                />
              </div>
            </div>

            <Input
              label="Total Kas Fisik Hasil Hitung (Rp)"
              type="number"
              min={0}
              step="100"
              value={actualCash}
              onChange={(e) => setActualCash(e.target.value)}
              required
            />

            {livePreviewVariance !== null ? (
              <div className="flex items-center justify-between rounded-xl border border-border p-3 text-sm">
                <span className="font-medium text-text-secondary">Selisih Kas (Aktual - Sistem)</span>
                <Badge
                  tone={
                    livePreviewVariance === 0
                      ? "success"
                      : livePreviewVariance > 0
                        ? "info"
                        : "danger"
                  }
                >
                  {livePreviewVariance > 0 ? "+" : ""}
                  <CurrencyDisplay amount={livePreviewVariance.toFixed(2)} />
                </Badge>
              </div>
            ) : null}

            <Textarea
              label="Catatan Penutupan Shift (Opsional)"
              placeholder="Contoh: Selisih uang receh atau serah terima kasir berikutnya"
              value={closingNotes}
              onChange={(e) => setClosingNotes(e.target.value)}
              rows={2}
            />

            <div className="flex justify-end gap-2">
              <Button type="button" variant="ghost" onClick={() => setCloseModalOpen(false)}>
                Batal
              </Button>
              <Button type="submit" variant="danger" isLoading={isClosing}>
                Konfirmasi &amp; Tutup Shift
              </Button>
            </div>
          </form>
        ) : null}
      </Modal>
    </div>
  );
}
