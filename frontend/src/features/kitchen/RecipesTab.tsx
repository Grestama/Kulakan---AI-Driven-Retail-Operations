"use client";

import * as React from "react";
import { ChefHat, CheckCircle2, Plus, RefreshCw } from "lucide-react";
import { kitchenService, productService } from "@/services";
import type { MenuRecipeOverviewResponse, RecipeItem } from "@/types/kitchen";
import type { ProductItem } from "@/types/product";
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

export default function RecipesTab({ canManage }: { canManage: boolean }) {
  const { pushToast } = useToast();
  const [overview, setOverview] = React.useState<MenuRecipeOverviewResponse | null>(null);
  const [recipes, setRecipes] = React.useState<RecipeItem[]>([]);
  const [products, setProducts] = React.useState<ProductItem[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  // Quick recipe builder state
  const [menuId, setMenuId] = React.useState("");
  const [ingredientId, setIngredientId] = React.useState("");
  const [qty, setQty] = React.useState("100");
  const [unit, setUnit] = React.useState("gram");
  const [outputUnit, setOutputUnit] = React.useState("porsi");
  const [submitting, setSubmitting] = React.useState(false);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, recList, prodList] = await Promise.all([
        kitchenService.getRecipeOverview(),
        kitchenService.listRecipes({ limit: 50 }),
        productService.listProducts({ limit: 200, status: "active" }),
      ]);
      setOverview(ov);
      setRecipes(recList.items);
      setProducts(prodList.items);
    } catch {
      setError("Gagal memuat data resep bahan baku.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleCreateRecipe = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!menuId || !ingredientId) return;
    setSubmitting(true);
    try {
      await kitchenService.createRecipe({
        menu_product_id: menuId,
        output_quantity: "1",
        output_unit: outputUnit.trim() || "porsi",
        activate_immediately: true,
        ingredients: [
          {
            ingredient_product_id: ingredientId,
            quantity: qty,
            unit: unit.trim() || "gram",
          },
        ],
      });
      pushToast({
        tone: "success",
        title: "Resep versi baru aktif",
        message: "Komposisi bahan baku berhasil disimpan dan siap untuk konsumsi FEFO.",
      });
      setMenuId("");
      setIngredientId("");
      await loadData();
    } catch (err) {
      pushToast({
        tone: "danger",
        title: "Gagal menyimpan resep",
        message: err instanceof Error ? err.message : "Periksa kompatibilitas satuan bahan.",
      });
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-24 w-full rounded-xl" />
        <Skeleton className="h-48 w-full rounded-xl" />
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {error && <Alert tone="danger" title="Kesalahan" message={error} />}

      {overview && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <Card>
            <CardContent className="p-4">
              <p className="text-xs text-muted-foreground">Total Produk / Menu</p>
              <p className="mt-1 text-2xl font-bold">{overview.total}</p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4">
              <p className="text-xs text-muted-foreground">Resep Aktif Terkonfigurasi</p>
              <p className="mt-1 text-2xl font-bold text-emerald-600">
                {overview.configured_active_count}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4">
              <p className="text-xs text-muted-foreground">Belum Ada Resep</p>
              <p className="mt-1 text-2xl font-bold text-amber-600">
                {overview.unconfigured_count}
              </p>
            </CardContent>
          </Card>
        </div>
      )}

      {canManage && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base">
              <ChefHat className="h-4 w-4 text-primary" />
              Buat Resep Menu
            </CardTitle>
            <CardDescription>
              Perubahan resep otomatis menyimpan versi baru tanpa mengubah riwayat lama.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form
              onSubmit={handleCreateRecipe}
              className="grid grid-cols-1 gap-3 md:grid-cols-6 md:items-end"
            >
              <div className="md:col-span-2">
                <label className="mb-1 block text-xs font-medium">Produk Menu</label>
                <Select
                  value={menuId}
                  onChange={(e) => setMenuId(e.target.value)}
                  options={[
                    { value: "", label: "Pilih menu..." },
                    ...products.map((p) => ({
                      value: p.id,
                      label: `${p.name} (${p.catalog_type ?? "standard"})`,
                    })),
                  ]}
                  required
                />
              </div>
              <div className="md:col-span-2">
                <label className="mb-1 block text-xs font-medium">Bahan Baku</label>
                <Select
                  value={ingredientId}
                  onChange={(e) => setIngredientId(e.target.value)}
                  options={[
                    { value: "", label: "Pilih bahan..." },
                    ...products.map((p) => ({
                      value: p.id,
                      label: `${p.name} (dasar: ${p.unit})`,
                    })),
                  ]}
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Takaran</label>
                <Input
                  type="number"
                  step="any"
                  min="0.001"
                  value={qty}
                  onChange={(e) => setQty(e.target.value)}
                  required
                />
              </div>
              <div className="flex gap-2">
                <div className="flex-1">
                  <label className="mb-1 block text-xs font-medium">Satuan</label>
                  <Input
                    value={unit}
                    onChange={(e) => setUnit(e.target.value)}
                    placeholder="gram / ml / pcs"
                    required
                  />
                </div>
                <div className="hidden">
                  <Input value={outputUnit} onChange={(e) => setOutputUnit(e.target.value)} />
                </div>
                <Button
                  type="submit"
                  disabled={submitting}
                  leftIcon={<Plus className="h-4 w-4" />}
                  className="self-end"
                >
                  Simpan
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader className="flex flex-row items-center justify-between pb-3">
          <div>
            <CardTitle className="text-base">Daftar Resep</CardTitle>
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
          {recipes.length === 0 ? (
            <EmptyState
              title="Belum ada resep terdaftar"
              description="Tambahkan resep menu pertama agar penjualan otomatis mengurangi batch bahan baku sesuai urutan FEFO."
            />
          ) : (
            <div className="space-y-3">
              {recipes.map((r) => (
                <div
                  key={r.id}
                  className="flex flex-col gap-2 rounded-lg border border-border bg-card p-3 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold">{r.menu_product_name}</span>
                      <Badge tone="neutral">v{r.recipe_version}</Badge>
                      <Badge tone={r.status === "active" ? "success" : "neutral"}>
                        {r.status}
                      </Badge>
                    </div>
                    <p className="mt-1 text-xs text-muted-foreground">
                      Output: {r.output_quantity} {r.output_unit} •{" "}
                      {r.ingredients
                        .map(
                          (ing) =>
                            `${ing.ingredient_product_name} (${ing.quantity} ${ing.unit})`,
                        )
                        .join(", ")}
                    </p>
                  </div>
                  {canManage && r.status === "draft" && (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={async () => {
                        await kitchenService.activateRecipe(r.id);
                        pushToast({ tone: "success", title: "Resep diaktifkan" });
                        await loadData();
                      }}
                    >
                      <CheckCircle2 className="mr-1 h-3.5 w-3.5" />
                      Aktifkan
                    </Button>
                  )}
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
