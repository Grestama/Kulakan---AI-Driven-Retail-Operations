"use client";

import * as React from "react";
import { CheckSquare, ClipboardList, Plus, RefreshCw } from "lucide-react";
import { kitchenService } from "@/services";
import type { StockCountSessionItem } from "@/types/kitchen";
import { formatDateTimeID } from "@/lib/utils/format";
import { Alert, EmptyState, useToast } from "@/components/feedback";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Input,
  Skeleton,
} from "@/components/ui";

export default function StockCountTab({
  canManage,
  canApprove,
}: {
  canManage: boolean;
  canApprove?: boolean;
}) {
  const effectiveCanApprove = canApprove ?? canManage;
  const { pushToast } = useToast();
  const [sessions, setSessions] = React.useState<StockCountSessionItem[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [creating, setCreating] = React.useState(false);
  const [physicalDrafts, setPhysicalDrafts] = React.useState<Record<string, string>>({});

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await kitchenService.listStockCounts({ limit: 20 });
      setSessions(res.items);
    } catch {
      setError("Gagal memuat sesi stock opname.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleCreateSession = async () => {
    setCreating(true);
    try {
      await kitchenService.createStockCount({ notes: "Opname harian" });
      pushToast({
        tone: "success",
        title: "Sesi opname dibuat",
        message: "Masukkan jumlah fisik aktual lalu selesaikan sesi untuk mencatat penyesuaian.",
      });
      await loadData();
    } catch (err) {
      pushToast({
        tone: "danger",
        title: "Gagal membuat sesi opname",
        message: err instanceof Error ? err.message : "Terjadi kesalahan.",
      });
    } finally {
      setCreating(false);
    }
  };

  if (loading) {
    return <Skeleton className="h-48 w-full rounded-xl" />;
  }

  return (
    <div className="space-y-4">
      {error && <Alert tone="danger" title="Kesalahan" message={error} />}

      <Card>
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-2 pb-3">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <ClipboardList className="h-4 w-4 text-primary" />
              Stock Opname Harian
            </CardTitle>
            <CardDescription>
              Bandingkan stok sistem dengan hasil hitung fisik akhir hari.
            </CardDescription>
          </div>
          <div className="flex gap-2">
            <Button
              variant="outline"
              size="sm"
              leftIcon={<RefreshCw className="h-3.5 w-3.5" />}
              onClick={() => void loadData()}
            >
              Muat Ulang
            </Button>
            {canManage && (
              <Button
                size="sm"
                leftIcon={<Plus className="h-3.5 w-3.5" />}
                onClick={() => void handleCreateSession()}
                disabled={creating}
              >
                Buat Sesi Opname
              </Button>
            )}
          </div>
        </CardHeader>
        <CardContent>
          {sessions.length === 0 ? (
            <EmptyState
              title="Belum ada sesi stock opname"
              description="Mulai sesi opname akhir hari untuk mencocokkan stok sistem dengan stok fisik dapur."
            />
          ) : (
            <div className="space-y-4">
              {sessions.map((s) => (
                <div key={s.id} className="rounded-lg border border-border p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold">Opname {s.count_date}</span>
                      <Badge tone={s.status === "approved" ? "success" : "warning"}>
                        {s.status}
                      </Badge>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="text-xs text-muted-foreground">
                        {formatDateTimeID(s.created_at)}
                      </span>
                      {canManage && s.status === "draft" ? (
                        effectiveCanApprove ? (
                          <Button
                            size="sm"
                            onClick={async () => {
                              try {
                                const updates = s.items
                                  .filter((it) => physicalDrafts[it.id] !== undefined)
                                  .map((it) => ({
                                    item_id: it.id,
                                    physical_closing_stock: Number(physicalDrafts[it.id]),
                                  }));
                                if (updates.length > 0) {
                                  await kitchenService.updateStockCountItems(s.id, updates);
                                }
                                await kitchenService.approveStockCount(s.id);
                                pushToast({
                                  tone: "success",
                                  title: "Stock opname selesai",
                                  message: "Selisih telah dicatat sebagai movement stock_opname.",
                                });
                                await loadData();
                              } catch (err) {
                                pushToast({
                                  tone: "danger",
                                  title: "Gagal menyelesaikan opname",
                                  message:
                                    err instanceof Error
                                      ? err.message
                                      : "Terjadi kesalahan saat menyetujui stock opname.",
                                });
                              }
                            }}
                          >
                            <CheckSquare className="mr-1 h-3.5 w-3.5" />
                            Selesaikan Opname
                          </Button>
                        ) : (
                          <>
                            <Badge tone="warning">Menunggu Persetujuan Pemilik</Badge>
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={async () => {
                                try {
                                  const updates = s.items
                                    .filter((it) => physicalDrafts[it.id] !== undefined)
                                    .map((it) => ({
                                      item_id: it.id,
                                      physical_closing_stock: Number(physicalDrafts[it.id]),
                                    }));
                                  if (updates.length === 0) {
                                    pushToast({
                                      tone: "info",
                                      title: "Belum ada perubahan angka fisik",
                                    });
                                    return;
                                  }
                                  await kitchenService.updateStockCountItems(s.id, updates);
                                  pushToast({
                                    tone: "success",
                                    title: "Hitungan fisik tersimpan",
                                    message:
                                      "Menunggu persetujuan akhir Pemilik Toko untuk mencatat selisih stok.",
                                  });
                                  await loadData();
                                } catch (err) {
                                  pushToast({
                                    tone: "danger",
                                    title: "Gagal menyimpan hitungan fisik",
                                    message:
                                      err instanceof Error
                                        ? err.message
                                        : "Terjadi kesalahan saat menyimpan hitungan fisik.",
                                  });
                                }
                              }}
                            >
                              Simpan Hitungan Fisik
                            </Button>
                          </>
                        )
                      ) : null}
                    </div>
                  </div>
                  <div className="mt-3 overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-border text-muted-foreground">
                          <th className="py-1.5 pr-3">Bahan / Batch</th>
                          <th className="py-1.5 pr-3">Ekspektasi</th>
                          <th className="py-1.5 pr-3">Fisik</th>
                          <th className="py-1.5">Selisih</th>
                        </tr>
                      </thead>
                      <tbody>
                        {s.items.slice(0, 15).map((it) => (
                          <tr key={it.id} className="border-b border-border/50">
                            <td className="py-1.5 pr-3 font-medium">
                              {it.product_name_snapshot}{" "}
                              {it.batch_code_snapshot && (
                                <span className="text-muted-foreground">
                                  ({it.batch_code_snapshot})
                                </span>
                              )}
                            </td>
                            <td className="py-1.5 pr-3">
                              {it.theoretical_closing_stock} {it.unit_snapshot}
                            </td>
                            <td className="py-1.5 pr-3">
                              {s.status === "draft" && canManage ? (
                                <Input
                                  type="number"
                                  min={0}
                                  className="h-7 w-24 text-xs"
                                  value={
                                    physicalDrafts[it.id] ??
                                    (it.physical_closing_stock !== null
                                      ? String(it.physical_closing_stock)
                                      : String(it.theoretical_closing_stock))
                                  }
                                  onChange={(e) =>
                                    setPhysicalDrafts((prev) => ({
                                      ...prev,
                                      [it.id]: e.target.value,
                                    }))
                                  }
                                />
                              ) : (
                                <span>
                                  {it.physical_closing_stock ?? "-"} {it.unit_snapshot}
                                </span>
                              )}
                            </td>
                            <td className="py-1.5 font-semibold">
                              {it.variance_quantity !== null ? (
                                <span
                                  className={
                                    it.variance_quantity < 0
                                      ? "text-rose-600"
                                      : it.variance_quantity > 0
                                        ? "text-emerald-600"
                                        : "text-muted-foreground"
                                  }
                                >
                                  {it.variance_quantity > 0
                                    ? `+${it.variance_quantity}`
                                    : it.variance_quantity}
                                </span>
                              ) : (
                                "-"
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
