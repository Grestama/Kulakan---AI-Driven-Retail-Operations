"use client";

import * as React from "react";
import { RefreshCw, RotateCcw } from "lucide-react";
import { kitchenService } from "@/services";
import type { SaleConsumptionItem } from "@/types/kitchen";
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
  Skeleton,
} from "@/components/ui";

export default function ConsumptionTab({ canManage }: { canManage: boolean }) {
  const { pushToast } = useToast();
  const [items, setItems] = React.useState<SaleConsumptionItem[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await kitchenService.listConsumptions({ limit: 50 });
      setItems(res.items);
    } catch {
      setError("Gagal memuat riwayat konsumsi bahan berbasis penjualan.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  if (loading) {
    return <Skeleton className="h-48 w-full rounded-xl" />;
  }

  return (
    <div className="space-y-4">
      {error && <Alert tone="danger" title="Kesalahan" message={error} />}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between pb-3">
          <div>
            <CardTitle className="text-base">Konsumsi Bahan Otomatis (FEFO)</CardTitle>
            <CardDescription>
              Potongan bahan otomatis dari transaksi penjualan berdasarkan resep aktif.
            </CardDescription>
          </div>
          <Button
            variant="outline"
            size="sm"
            leftIcon={<RefreshCw className="h-3.5 w-3.5" />}
            onClick={() => void loadData()}
          >
            Muat Ulang
          </Button>
        </CardHeader>
        <CardContent>
          {items.length === 0 ? (
            <EmptyState
              title="Belum ada catatan konsumsi bahan"
              description="Ketika menu yang memiliki resep aktif terjual lunas di POS, potongan batch bahan akan muncul di sini."
            />
          ) : (
            <div className="space-y-3">
              {items.map((c) => (
                <div key={c.id} className="rounded-lg border border-border p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-sm font-semibold">
                        {c.transaction_number ?? c.sale_id.slice(0, 8)}
                      </span>
                      <Badge
                        tone={
                          c.status === "completed"
                            ? "success"
                            : c.status === "requires_review"
                              ? "warning"
                              : "neutral"
                        }
                      >
                        {c.status}
                      </Badge>
                    </div>
                    <div className="flex items-center gap-2">
                      {canManage && (c.pending_lines_count > 0 || c.review_lines_count > 0) && (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={async () => {
                            await kitchenService.retryConsumption(c.sale_id);
                            pushToast({
                              tone: "success",
                              title: "Alokasi ulang FEFO dijalankan",
                            });
                            await loadData();
                          }}
                        >
                          <RotateCcw className="mr-1 h-3.5 w-3.5" />
                          Coba Alokasi Ulang
                        </Button>
                      )}
                    </div>
                  </div>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {formatDateTimeID(c.created_at)} • {c.lines.length} bahan
                  </p>
                  <div className="mt-2 grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                    {c.lines.map((ln) => (
                      <div
                        key={ln.id}
                        className="flex items-center justify-between rounded bg-muted/40 px-2.5 py-1.5 text-xs"
                      >
                        <span className="font-medium">{ln.ingredient_name_snapshot ?? "-"}</span>
                        <span>
                          {ln.deducted_quantity_base}/{ln.required_quantity_base_int ?? 0}{" "}
                          {ln.base_unit ?? ""}
                          {ln.shortage_quantity_base > 0 && (
                            <span className="ml-1 font-semibold text-amber-600">
                              (kurang {ln.shortage_quantity_base})
                            </span>
                          )}
                        </span>
                      </div>
                    ))}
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
