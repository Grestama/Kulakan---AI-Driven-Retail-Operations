"use client";

import * as React from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ListChecks,
  RefreshCw,
  Share2,
  ShoppingCart,
  TrendingUp,
} from "lucide-react";
import { procurementService } from "@/services";
import type {
  BelanjaBesokCapacityResponse,
  ForecastingReadinessResponse,
  PriceAlertListResponse,
  RestockRecommendationsResponse,
  ShoppingListRecord,
  ShoppingListWhatsAppShareResponse,
} from "@/types/procurement";
import { formatCurrencyIDR } from "@/lib/utils/format";
import { Alert, EmptyState, Modal, useToast } from "@/components/feedback";
import { JejakNotaButton } from "@/components/shared";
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

export default function ProcurementTab({ canManage }: { canManage: boolean }) {
  const { pushToast } = useToast();
  const [recs, setRecs] = React.useState<RestockRecommendationsResponse | null>(null);
  const [lists, setLists] = React.useState<ShoppingListRecord[]>([]);
  const [alerts, setAlerts] = React.useState<PriceAlertListResponse | null>(null);
  const [capacity, setCapacity] = React.useState<BelanjaBesokCapacityResponse | null>(null);
  const [readiness, setReadiness] = React.useState<ForecastingReadinessResponse | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [waShare, setWaShare] = React.useState<ShoppingListWhatsAppShareResponse | null>(null);

  const loadAll = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [recRes, listRes, alertRes, capRes, readyRes] = await Promise.all([
        procurementService.getRecommendations({ only_needed: true }),
        procurementService.listShoppingLists(),
        procurementService.listPriceAlerts(),
        procurementService.getBelanjaBesokCapacity(),
        procurementService.getForecastingReadiness(),
      ]);
      setRecs(recRes);
      setLists(listRes.items);
      setAlerts(alertRes);
      setCapacity(capRes);
      setReadiness(readyRes);
    } catch {
      setError("Gagal memuat data Procurement Intelligence.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleCreateFromRecs = async () => {
    setBusy(true);
    try {
      const today = new Date().toISOString().slice(0, 10);
      await procurementService.createShoppingList({
        title: `Daftar Belanja ${today}`,
        planned_for_date: today,
        from_recommendations: true,
      });
      pushToast({
        tone: "success",
        title: "Draft daftar belanja dibuat",
        message: "Daftar belanja berstatus draft (tidak otomatis membuat transaksi pembelian).",
      });
      await loadAll();
    } catch (err) {
      pushToast({
        tone: "danger",
        title: "Gagal membuat daftar belanja",
        message: err instanceof Error ? err.message : "Terjadi kesalahan.",
      });
    } finally {
      setBusy(false);
    }
  };

  const handleEvaluatePriceAlerts = async () => {
    setBusy(true);
    try {
      const updated = await procurementService.evaluatePriceAlerts();
      setAlerts(updated);
      pushToast({
        tone: "success",
        title: "Evaluasi harga selesai",
        message: `${updated.open_count} peringatan perubahan harga terbuka ditemukan.`,
      });
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-24 w-full rounded-xl" />
        <Skeleton className="h-52 w-full rounded-xl" />
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {error && <Alert tone="danger" title="Kesalahan" message={error} />}

      {/* KPI Summary */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground">Bahan Perlu Restock</p>
            <p className="mt-1 text-2xl font-bold text-amber-600">
              {recs?.needs_restock_count ?? 0}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground">Estimasi Biaya Belanja</p>
            <p className="mt-1 text-xl font-bold">
              {formatCurrencyIDR(Number(recs?.estimated_total_procurement_cost ?? 0))}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground">Peringatan Harga Terbuka</p>
            <p className="mt-1 text-2xl font-bold text-rose-600">{alerts?.open_count ?? 0}</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground">Status Prediksi Permintaan</p>
            <p className="mt-1 text-xs font-semibold text-muted-foreground">
              {readiness?.readiness_status === "not_ready_insufficient_data"
                ? "Belum Siap (Rule-Based Aktif)"
                : "Baseline Awal Saja"}
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Smart Restock Recommendations */}
      <Card>
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-2 pb-3">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <ShoppingCart className="h-4 w-4 text-primary" />
              Rekomendasi Restock
            </CardTitle>
            <CardDescription>
              Bahan di bawah batas minimum stok (batch kedaluwarsa tidak dihitung).
            </CardDescription>
          </div>
          <div className="flex gap-2">
            <Button
              variant="outline"
              size="sm"
              leftIcon={<RefreshCw className="h-3.5 w-3.5" />}
              onClick={() => void loadAll()}
            >
              Muat Ulang
            </Button>
            {canManage && recs && recs.items.length > 0 && (
              <Button
                size="sm"
                leftIcon={<ListChecks className="h-3.5 w-3.5" />}
                onClick={() => void handleCreateFromRecs()}
                disabled={busy}
              >
                Buat Daftar Belanja
              </Button>
            )}
          </div>
        </CardHeader>
        <CardContent>
          {!recs || recs.items.length === 0 ? (
            <EmptyState
              title="Stok bahan mencukupi"
              description="Tidak ada bahan baku yang berada di bawah batas stok minimum saat ini."
            />
          ) : (
            <div className="space-y-2">
              {recs.items.map((item) => (
                <div
                  key={item.product_id}
                  className="flex flex-col justify-between gap-2 rounded-lg border border-border p-3 sm:flex-row sm:items-center"
                >
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold">{item.product_name}</span>
                      <Badge tone={item.priority === "critical" ? "danger" : "warning"}>
                        {item.priority}
                      </Badge>
                      {item.preferred_supplier_name && (
                        <Badge tone="neutral">{item.preferred_supplier_name}</Badge>
                      )}
                    </div>
                    <p className="mt-1 text-xs text-muted-foreground">{item.reason_detail}</p>
                  </div>
                  <div className="text-right">
                    <p className="text-sm font-bold text-primary">
                      Beli {item.recommended_purchase_quantity} {item.purchase_unit}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      {item.estimated_total_cost
                        ? `Est. ${formatCurrencyIDR(Number(item.estimated_total_cost))}`
                        : "Belum ada riwayat harga"}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Shopping Lists & Price Alerts Grid */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">Daftar Belanja ({lists.length})</CardTitle>
            <CardDescription>
              Terpisah dari transaksi pembelian; tautkan ke nota pembelian setelah belanja selesai.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {lists.length === 0 ? (
              <EmptyState
                title="Belum ada daftar belanja"
                description="Klik 'Buat Daftar Belanja' dari rekomendasi restock di atas."
              />
            ) : (
              <div className="space-y-2">
                {lists.slice(0, 6).map((sl) => (
                  <div
                    key={sl.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border p-2.5 text-sm"
                  >
                    <div>
                      <p className="font-medium">
                        {sl.title}{" "}
                        <span className="font-mono text-xs text-muted-foreground">
                          ({sl.list_number})
                        </span>
                      </p>
                      <p className="text-xs text-muted-foreground">
                        {sl.items.length} item • Est.{" "}
                        {formatCurrencyIDR(Number(sl.total_estimated_cost))}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <Badge tone={sl.status === "approved" ? "success" : "neutral"}>
                        {sl.status}
                      </Badge>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={async () => {
                          try {
                            const share = await procurementService.getShoppingListWhatsAppShare(
                              sl.id,
                            );
                            setWaShare(share);
                          } catch (err) {
                            pushToast({
                              tone: "danger",
                              title: "Tidak dapat membuat tautan WhatsApp",
                              message:
                                err instanceof Error ? err.message : "Daftar belanja kosong.",
                            });
                          }
                        }}
                      >
                        <Share2 className="mr-1 h-3.5 w-3.5" />
                        Bagikan WA
                      </Button>
                      {canManage && sl.status === "draft" && (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={async () => {
                            await procurementService.updateShoppingListStatus(sl.id, "approved");
                            pushToast({ tone: "success", title: "Daftar belanja disetujui" });
                            await loadAll();
                          }}
                        >
                          <CheckCircle2 className="mr-1 h-3.5 w-3.5" />
                          Setujui
                        </Button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between pb-3">
            <div>
              <CardTitle className="flex items-center gap-2 text-base">
                <TrendingUp className="h-4 w-4 text-danger" />
                Perubahan Harga Pemasok
              </CardTitle>
              <CardDescription>
                Perbandingan harga satuan dari nota pembelian terkonfirmasi.
              </CardDescription>
            </div>
            {canManage && (
              <Button
                size="sm"
                variant="outline"
                onClick={() => void handleEvaluatePriceAlerts()}
                disabled={busy}
              >
                Pindai Nota
              </Button>
            )}
          </CardHeader>
          <CardContent>
            {!alerts || alerts.items.length === 0 ? (
              <EmptyState
                title="Belum ada lonjakan harga"
                description="Peringatan akan muncul otomatis saat harga nota terbaru naik/turun >= 5%."
              />
            ) : (
              <div className="space-y-2">
                {alerts.items.slice(0, 6).map((a) => (
                  <div
                    key={a.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border p-2.5 text-xs"
                  >
                    <div>
                      <div className="flex items-center gap-1.5">
                        <span className="font-semibold text-sm">{a.product_name}</span>
                        <Badge tone={a.direction === "increase" ? "danger" : "success"}>
                          {Number(a.change_percentage) > 0
                            ? `+${a.change_percentage}%`
                            : `${a.change_percentage}%`}
                        </Badge>
                        <Badge tone="neutral">{a.comparison_scope}</Badge>
                      </div>
                      <p className="mt-0.5 text-muted-foreground">
                        {formatCurrencyIDR(Number(a.previous_unit_price))} →{" "}
                        {formatCurrencyIDR(Number(a.current_unit_price))} / {a.normalized_unit}
                        {a.supplier_name ? ` (${a.supplier_name})` : ""}
                      </p>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <JejakNotaButton sourceType="price_alert" sourceId={a.id} />
                      {canManage && a.status === "open" && (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={async () => {
                            await procurementService.updatePriceAlertStatus(a.id, "acknowledged");
                            await loadAll();
                          }}
                        >
                          Tandai Ditinjau
                        </Button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Belanja Besok Rule-Based Capacity + Forecasting Readiness */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {capacity && (
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-base">Kapasitas Produksi Menu (Rule-Based)</CardTitle>
              <CardDescription>{capacity.disclaimer}</CardDescription>
            </CardHeader>
            <CardContent>
              {capacity.menus.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  Aktifkan resep bahan baku pada tab Resep untuk melihat kapasitas porsi teoretis
                  dan bahan pembatas (*limiting ingredient*).
                </p>
              ) : (
                <div className="space-y-2">
                  {capacity.menus.slice(0, 6).map((m) => (
                    <div
                      key={m.menu_product_id}
                      className="flex items-center justify-between rounded bg-muted/40 px-3 py-2 text-xs"
                    >
                      <div>
                        <span className="font-semibold">{m.menu_name}</span>
                        {m.limiting_ingredient && (
                          <p className="text-muted-foreground">
                            Pembatas: {m.limiting_ingredient.ingredient_name} (sisa{" "}
                            {m.limiting_ingredient.usable_stock} {m.limiting_ingredient.base_unit})
                          </p>
                        )}
                      </div>
                      <Badge tone={m.max_producible_portions === 0 ? "danger" : "neutral"}>
                        Maks. {m.max_producible_portions} {m.output_unit}
                      </Badge>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        )}

        {readiness && (
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-base">
                <AlertTriangle className="h-4 w-4 text-amber-500" />
                Audit Kesiapan Forecasting Data
              </CardTitle>
              <CardDescription>{readiness.explanation}</CardDescription>
            </CardHeader>
            <CardContent className="space-y-2 text-xs">
              <div className="flex justify-between">
                <span className="text-muted-foreground">Hari Penjualan Final Tercatat</span>
                <span className="font-semibold">
                  {readiness.active_sales_days} / {readiness.minimum_required_sales_days} hari
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Nota Pembelian Terkonfirmasi</span>
                <span className="font-semibold">
                  {readiness.confirmed_purchase_count} / {readiness.minimum_required_purchases} nota
                </span>
              </div>
              <ul className="list-disc space-y-1 pl-4 text-muted-foreground">
                {readiness.recommendations.map((rec, i) => (
                  <li key={i}>{rec}</li>
                ))}
              </ul>
            </CardContent>
          </Card>
        )}
      </div>

      <Modal
        open={waShare !== null}
        onClose={() => setWaShare(null)}
        title={waShare ? `Bagikan Manual via WhatsApp — ${waShare.title}` : "Bagikan WhatsApp"}
        description="Tautan wa.me dibuka secara manual oleh pemilik (tidak mengirim otomatis & tidak memanggil WhatsApp Business API)."
        size="md"
      >
        {waShare && (
          <div className="space-y-3 text-xs">
            <Alert tone="info" title="Pengiriman Manual (wa.me)" message={waShare.manual_share_note} />
            <pre className="max-h-60 overflow-y-auto whitespace-pre-wrap rounded-lg border border-border bg-muted/40 p-3 font-sans text-xs">
              {waShare.message_text}
            </pre>
            <div className="flex flex-wrap justify-end gap-2">
              <Button
                size="sm"
                variant="outline"
                onClick={async () => {
                  await navigator.clipboard?.writeText(waShare.message_text);
                  pushToast({ tone: "success", title: "Teks daftar belanja disalin" });
                }}
              >
                Salin Teks
              </Button>
              <a
                href={waShare.whatsapp_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex h-8 items-center justify-center rounded-md bg-emerald-600 px-3 text-xs font-semibold text-white hover:bg-emerald-700"
              >
                Buka WhatsApp (wa.me)
              </a>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
