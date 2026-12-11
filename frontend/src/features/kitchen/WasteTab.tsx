"use client";

import * as React from "react";
import { Plus, RefreshCw, Trash2 } from "lucide-react";
import { kitchenService, productService } from "@/services";
import type { KitchenWasteItem, WasteCategory } from "@/types/kitchen";
import type { ProductItem } from "@/types/product";
import { formatCurrencyIDR, formatDateTimeID } from "@/lib/utils/format";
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
  Select,
  Skeleton,
} from "@/components/ui";

const WASTE_REASONS: Array<{ value: WasteCategory; label: string }> = [
  { value: "expired", label: "Kedaluwarsa" },
  { value: "contaminated", label: "Basi / Terkontaminasi" },
  { value: "cooking_error", label: "Gosong / Salah Masak" },
  { value: "damaged", label: "Rusak / Tumpah" },
  { value: "prep_loss", label: "Susut / Trimming Persiapan" },
  { value: "unused", label: "Sisa Tidak Terpakai" },
  { value: "other", label: "Lainnya" },
];

export default function WasteTab({ canManage }: { canManage: boolean }) {
  const { pushToast } = useToast();
  const [items, setItems] = React.useState<KitchenWasteItem[]>([]);
  const [products, setProducts] = React.useState<ProductItem[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const [productId, setProductId] = React.useState("");
  const [quantity, setQuantity] = React.useState("1");
  const [reasonCategory, setReasonCategory] = React.useState<WasteCategory>("contaminated");
  const [reasonText, setReasonText] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [wasteRes, prodRes] = await Promise.all([
        kitchenService.listWaste({ limit: 50 }),
        productService.listProducts({ limit: 200, status: "active" }),
      ]);
      setItems(wasteRes.items);
      setProducts(prodRes.items);
    } catch {
      setError("Gagal memuat data pencatatan waste dapur.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  const totalCost = React.useMemo(
    () =>
      items.reduce(
        (acc, row) => acc + (row.estimated_cost_value ? Number(row.estimated_cost_value) : 0),
        0,
      ),
    [items],
  );

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const selectedProd = products.find((p) => p.id === productId);
    if (!selectedProd) return;
    setSubmitting(true);
    try {
      await kitchenService.recordWaste({
        ingredient_product_id: selectedProd.id,
        quantity,
        unit: selectedProd.unit,
        waste_category: reasonCategory,
        reason: reasonText.trim() || `Waste kategori ${reasonCategory}`,
      });
      pushToast({
        tone: "success",
        title: "Waste dapur tercatat",
        message: "Saldo batch dan biaya waste aktual telah diperbarui.",
      });
      setQuantity("1");
      setReasonText("");
      await loadData();
    } catch (err) {
      pushToast({
        tone: "danger",
        title: "Gagal mencatat waste",
        message: err instanceof Error ? err.message : "Periksa ketersediaan stok batch.",
      });
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return <Skeleton className="h-48 w-full rounded-xl" />;
  }

  return (
    <div className="space-y-4">
      {error && <Alert tone="danger" title="Kesalahan" message={error} />}

      {canManage && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base">
              <Trash2 className="h-4 w-4 text-danger" />
              Catat Bahan Terbuang (Waste)
            </CardTitle>
            <CardDescription>
              Nilai waste dihitung dari harga beli batch aktual.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form
              onSubmit={handleSubmit}
              className="grid grid-cols-1 gap-3 md:grid-cols-6 md:items-end"
            >
              <div className="md:col-span-2">
                <label className="mb-1 block text-xs font-medium">Bahan Baku</label>
                <Select
                  value={productId}
                  onChange={(e) => setProductId(e.target.value)}
                  options={[
                    { value: "", label: "Pilih bahan..." },
                    ...products.map((p) => ({ value: p.id, label: `${p.name} (${p.unit})` })),
                  ]}
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Jumlah</label>
                <Input
                  type="number"
                  min={1}
                  value={quantity}
                  onChange={(e) => setQuantity(e.target.value)}
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Kategori Alasan</label>
                <Select
                  value={reasonCategory}
                  onChange={(e) => setReasonCategory(e.target.value as WasteCategory)}
                  options={WASTE_REASONS}
                />
              </div>
              <div className="md:col-span-2 flex gap-2">
                <div className="flex-1">
                  <label className="mb-1 block text-xs font-medium">Keterangan</label>
                  <Input
                    value={reasonText}
                    onChange={(e) => setReasonText(e.target.value)}
                    placeholder="Keterangan minimal 3 karakter..."
                  />
                </div>
                <Button type="submit" disabled={submitting} className="self-end">
                  <Plus className="mr-1 h-4 w-4" />
                  Catat
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader className="flex flex-row items-center justify-between pb-3">
          <div>
            <CardTitle className="text-base">
              Riwayat Waste • Total: {formatCurrencyIDR(totalCost)}
            </CardTitle>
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
              title="Belum ada catatan bahan terbuang"
              description="Catat bahan basi, kedaluwarsa, atau susut produksi agar selisih stok opname tetap transparan."
            />
          ) : (
            <div className="space-y-2">
              {items.map((w) => (
                <div
                  key={w.id}
                  className="flex flex-col justify-between gap-2 rounded-lg border border-border p-3 sm:flex-row sm:items-center"
                >
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold">{w.ingredient_name_snapshot}</span>
                      <Badge tone="warning">{w.waste_category}</Badge>
                      {w.batch_code_snapshot && <Badge tone="neutral">{w.batch_code_snapshot}</Badge>}
                    </div>
                    <p className="mt-1 text-xs text-muted-foreground">
                      {formatDateTimeID(w.recorded_at)} • {w.quantity_base} {w.base_unit} •{" "}
                      {w.reason}
                    </p>
                  </div>
                  <div className="text-right text-sm font-semibold text-rose-600">
                    {w.estimated_cost_value
                      ? formatCurrencyIDR(Number(w.estimated_cost_value))
                      : "Biaya batch tdk tercatat"}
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
