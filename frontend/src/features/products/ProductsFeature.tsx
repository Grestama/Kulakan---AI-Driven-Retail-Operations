"use client";

import * as React from "react";
import Link from "next/link";
import {
  ArrowRight,
  Edit3,
  Package,
  Plus,
  Power,
  Tag,
  Trash2,
} from "lucide-react";
import { dashboardService, productService } from "@/services";
import { useAuth } from "@/features/auth/AuthProvider";
import { hasPermission } from "@/lib/permissions/rbac";
import { formatNumber } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type { DashboardProductStockItem } from "@/types/dashboard";
import type {
  ProductAliasItem,
  ProductItem,
  ProductSortField,
  ProductStatus,
} from "@/types/product";
import {
  Alert,
  ConfirmationDialog,
  Drawer,
  EmptyState,
  ErrorState,
  Modal,
  useToast,
} from "@/components/feedback";
import { CurrencyDisplay, StockStatusBadge } from "@/components/shared";
import {
  Badge,
  Button,
  DataTable,
  FilterBar,
  Input,
  PageHeader,
  SearchInput,
  Select,
  Skeleton,
  StatusBadge,
  TablePagination,
  type DataTableColumn,
} from "@/components/ui";

const PAGE_LIMIT = 15;

export function ProductsFeature() {
  const { user } = useAuth();
  const { pushToast } = useToast();
  const canManage = hasPermission(user, "products:manage");
  const canUpdatePrice = hasPermission(user, "products:price_update");
  const canReadInventory = hasPermission(user, "inventory:read");

  const [search, setSearch] = React.useState("");
  const [statusFilter, setStatusFilter] = React.useState<"" | ProductStatus>("");
  const [sortBy, setSortBy] = React.useState<ProductSortField>("name");
  const [offset, setOffset] = React.useState(0);

  const [products, setProducts] = React.useState<ProductItem[]>([]);
  const [total, setTotal] = React.useState(0);
  const [stockMap, setStockMap] = React.useState<Record<string, DashboardProductStockItem>>({});
  const [isLoadingStock, setIsLoadingStock] = React.useState(canReadInventory);
  const [isLoading, setIsLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiClientError | null>(null);

  // Create/Edit Product modal state
  const [formOpen, setFormOpen] = React.useState(false);
  const [editingProduct, setEditingProduct] = React.useState<ProductItem | null>(null);
  const [name, setName] = React.useState("");
  const [category, setCategory] = React.useState("");
  const [unit, setUnit] = React.useState("");
  const [salePrice, setSalePrice] = React.useState("");
  const [shelfLifeDays, setShelfLifeDays] = React.useState("");
  const [minStockThreshold, setMinStockThreshold] = React.useState("");
  const [initialAliases, setInitialAliases] = React.useState("");
  const [formError, setFormError] = React.useState<string | null>(null);
  const [isSaving, setIsSaving] = React.useState(false);
  const [confirmSaveOpen, setConfirmSaveOpen] = React.useState(false);

  // Deactivate confirm
  const [deactivatingProduct, setDeactivatingProduct] = React.useState<ProductItem | null>(null);
  const [isDeactivating, setIsDeactivating] = React.useState(false);

  // Alias management drawer
  const [aliasProduct, setAliasProduct] = React.useState<ProductItem | null>(null);
  const [aliases, setAliases] = React.useState<ProductAliasItem[]>([]);
  const [newAlias, setNewAlias] = React.useState("");
  const [aliasWarning, setAliasWarning] = React.useState<string | null>(null);
  const [isAliasBusy, setIsAliasBusy] = React.useState(false);

  const loadInventorySummary = React.useCallback(async () => {
    if (!canReadInventory) {
      setStockMap({});
      setIsLoadingStock(false);
      return;
    }
    try {
      const invRes = await dashboardService.getInventorySummary({ limit: 200, offset: 0 });
      const nextMap: Record<string, DashboardProductStockItem> = {};
      for (const item of invRes.items) {
        nextMap[item.product_id] = item;
      }
      setStockMap(nextMap);
    } catch {
      // Keep catalog listing usable if inventory summary momentarily fails
    } finally {
      setIsLoadingStock(false);
    }
  }, [canReadInventory]);

  const loadProducts = React.useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const res = await productService.listProducts({
        search: search.trim() || undefined,
        status: statusFilter || undefined,
        sort_by: sortBy,
        sort_order: "asc",
        offset,
        limit: PAGE_LIMIT,
      });
      setProducts(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError({
              status: 0,
              code: "UNKNOWN",
              userTitle: "Gagal memuat katalog produk",
              userMessage: "Daftar produk tidak dapat diambil dari server.",
              nextStep: "Coba muat ulang kembali.",
              isRetryable: true,
            }),
      );
    } finally {
      setIsLoading(false);
    }
  }, [search, statusFilter, sortBy, offset]);

  React.useEffect(() => {
    void loadInventorySummary();
  }, [loadInventorySummary]);

  const hasMountedRef = React.useRef(false);
  const prevSearchRef = React.useRef(search);

  React.useEffect(() => {
    const isInitialMount = !hasMountedRef.current;
    const searchChanged = prevSearchRef.current !== search;
    hasMountedRef.current = true;
    prevSearchRef.current = search;

    if (isInitialMount || !searchChanged) {
      void loadProducts();
      return;
    }

    const timer = setTimeout(() => {
      void loadProducts();
    }, 200);
    return () => clearTimeout(timer);
  }, [loadProducts, search]);

  const openCreateModal = () => {
    setEditingProduct(null);
    setName("");
    setCategory("");
    setUnit("kotak");
    setSalePrice("");
    setShelfLifeDays("");
    setMinStockThreshold("");
    setInitialAliases("");
    setFormError(null);
    setFormOpen(true);
  };

  const openEditModal = (item: ProductItem) => {
    setEditingProduct(item);
    setName(item.name);
    setCategory(item.category);
    setUnit(item.unit);
    setSalePrice(String(Number(item.sale_price)));
    setShelfLifeDays(item.shelf_life_days !== null ? String(item.shelf_life_days) : "");
    setMinStockThreshold(
      item.min_stock_threshold !== null ? String(item.min_stock_threshold) : "",
    );
    setInitialAliases("");
    setFormError(null);
    setFormOpen(true);
  };

  const validateAndRequestSave = () => {
    if (!name.trim() || !category.trim() || !unit.trim() || !salePrice.trim()) {
      setFormError("Nama produk, kategori, satuan, dan harga jual wajib diisi.");
      return;
    }
    const priceNum = Number(salePrice);
    if (!Number.isFinite(priceNum) || priceNum <= 0) {
      setFormError("Harga jual harus berupa angka lebih dari 0.");
      return;
    }
    setFormError(null);

    // Require explicit confirmation when editing an existing product (especially price changes)
    if (editingProduct) {
      setConfirmSaveOpen(true);
    } else {
      void performSaveProduct();
    }
  };

  const performSaveProduct = async () => {
    setIsSaving(true);
    setFormError(null);
    try {
      const parsedShelf = shelfLifeDays.trim() ? Number.parseInt(shelfLifeDays, 10) : null;
      const parsedMinStock = minStockThreshold.trim()
        ? Number.parseInt(minStockThreshold, 10)
        : null;

      if (editingProduct) {
        const updatePayload: {
          name: string;
          category: string;
          unit: string;
          sale_price?: string;
          shelf_life_days: number | null;
          min_stock_threshold: number | null;
        } = {
          name: name.trim(),
          category: category.trim(),
          unit: unit.trim(),
          shelf_life_days: parsedShelf,
          min_stock_threshold: parsedMinStock,
        };
        if (canUpdatePrice) {
          updatePayload.sale_price = Number(salePrice).toFixed(2);
        }
        await productService.updateProduct(editingProduct.id, updatePayload);
        pushToast({
          tone: "success",
          title: "Produk diperbarui",
          message: `Perubahan untuk "${name.trim()}" telah tersimpan (transaksi lama tetap tidak berubah).`,
        });
      } else {
        const aliasList = initialAliases
          .split(",")
          .map((a) => a.trim())
          .filter(Boolean);
        await productService.createProduct({
          name: name.trim(),
          category: category.trim(),
          unit: unit.trim(),
          sale_price: Number(salePrice).toFixed(2),
          shelf_life_days: parsedShelf,
          min_stock_threshold: parsedMinStock,
          aliases: aliasList.length > 0 ? aliasList : undefined,
        });
        pushToast({
          tone: "success",
          title: "Produk ditambahkan",
          message: `"${name.trim()}" kini aktif pada katalog toko.`,
        });
      }
      setConfirmSaveOpen(false);
      setFormOpen(false);
      await Promise.all([loadProducts(), loadInventorySummary()]);
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      setFormError(apiErr?.userMessage ?? "Gagal menyimpan data produk.");
      setConfirmSaveOpen(false);
    } finally {
      setIsSaving(false);
    }
  };

  const handleConfirmDeactivate = async () => {
    if (!deactivatingProduct) return;
    setIsDeactivating(true);
    try {
      await productService.deactivateProduct(deactivatingProduct.id);
      pushToast({
        tone: "success",
        title: "Produk dinonaktifkan",
        message: `"${deactivatingProduct.name}" tidak lagi dapat dipilih pada transaksi kasir baru.`,
      });
      setDeactivatingProduct(null);
      await Promise.all([loadProducts(), loadInventorySummary()]);
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menonaktifkan produk",
        message: apiErr?.userMessage ?? "Coba kembali beberapa saat.",
      });
    } finally {
      setIsDeactivating(false);
    }
  };

  const openAliasDrawer = async (product: ProductItem) => {
    setAliasProduct(product);
    setNewAlias("");
    setAliasWarning(null);
    setIsAliasBusy(true);
    try {
      const res = await productService.listAliases(product.id, false);
      setAliases(res.items);
    } catch {
      setAliases(product.aliases.filter((a) => a.is_active));
    } finally {
      setIsAliasBusy(false);
    }
  };

  const handleAddAlias = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!aliasProduct || !newAlias.trim()) return;
    setIsAliasBusy(true);
    setAliasWarning(null);
    try {
      const res = await productService.createAlias(aliasProduct.id, newAlias.trim());
      setAliases((prev) => [...prev, res.alias]);
      setNewAlias("");
      if (res.has_ambiguous_matches) {
        setAliasWarning(
          "Alias ini juga mirip dengan produk lain. Sistem tetap memisahkan produk dan akan meminta konfirmasi kasir saat pengenalan suara.",
        );
      }
      pushToast({
        tone: "success",
        title: "Alias ditambahkan",
        message: `Alias "${res.alias.alias}" siap dikenali oleh kasir suara.`,
      });
      await loadProducts();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      setAliasWarning(apiErr?.userMessage ?? "Gagal menambahkan alias.");
    } finally {
      setIsAliasBusy(false);
    }
  };

  const handleDeactivateAlias = async (alias: ProductAliasItem) => {
    if (!aliasProduct) return;
    setIsAliasBusy(true);
    try {
      await productService.deactivateAlias(aliasProduct.id, alias.id);
      setAliases((prev) => prev.filter((a) => a.id !== alias.id));
      pushToast({
        tone: "info",
        title: "Alias dihapus",
        message: `Alias "${alias.alias}" telah dinonaktifkan.`,
      });
      await loadProducts();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      setAliasWarning(apiErr?.userMessage ?? "Gagal menonaktifkan alias.");
    } finally {
      setIsAliasBusy(false);
    }
  };

  const columns: DataTableColumn<ProductItem>[] = [
    {
      key: "name",
      header: "Produk & Alias",
      render: (row) => {
        const activeAliases = row.aliases.filter((a) => a.is_active);
        return (
          <div className="min-w-[12rem]">
            <p className="font-semibold text-text-primary">{row.name}</p>
            <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-text-muted">
              <span>{row.category}</span>
              <span>&middot;</span>
              <span>per {row.unit}</span>
              {row.shelf_life_days ? (
                <>
                  <span>&middot;</span>
                  <span>Umur simpan {row.shelf_life_days} hr</span>
                </>
              ) : null}
            </div>
            {activeAliases.length > 0 ? (
              <div className="mt-1.5 flex flex-wrap gap-1">
                {activeAliases.slice(0, 3).map((al) => (
                  <span
                    key={al.id}
                    className="rounded-full bg-primary-soft px-2 py-0.5 text-[11px] font-medium text-primary"
                  >
                    {al.alias}
                  </span>
                ))}
                {activeAliases.length > 3 ? (
                  <span className="text-[11px] text-text-muted">
                    +{activeAliases.length - 3} lainnya
                  </span>
                ) : null}
              </div>
            ) : null}
          </div>
        );
      },
    },
    {
      key: "sale_price",
      header: "Harga Jual",
      numeric: true,
      render: (row) => <CurrencyDisplay amount={row.sale_price} />,
    },
    ...(canReadInventory
      ? [
          {
            key: "stock",
            header: "Stok Layak Jual",
            render: (row: ProductItem) => {
              const st = stockMap[row.id];
              if (!st) {
                if (isLoadingStock) {
                  return (
                    <div className="flex flex-col items-start gap-1.5 py-0.5" aria-hidden="true">
                      <Skeleton className="h-4 w-16 rounded-md" />
                      <Skeleton className="h-5 w-20 rounded-full" />
                    </div>
                  );
                }
                return <span className="text-xs text-text-muted">-</span>;
              }
              const stockKind = st.is_out_of_stock
                ? "out_of_stock"
                : st.is_low_stock
                  ? "low_stock"
                  : st.threshold_source === "unconfigured"
                    ? "unconfigured"
                    : "available";
              return (
                <div className="flex flex-col items-start gap-1">
                  <span className="text-sm font-semibold tabular-nums">
                    {formatNumber(st.available_sellable_units)} {row.unit}
                  </span>
                  <StockStatusBadge status={stockKind} />
                </div>
              );
            },
          } satisfies DataTableColumn<ProductItem>,
        ]
      : []),
    {
      key: "status",
      header: "Status",
      render: (row) => (
        <StatusBadge
          tone={row.status === "active" ? "success" : "neutral"}
          label={row.status === "active" ? "Aktif" : "Nonaktif"}
        />
      ),
    },
    ...(canManage
      ? [
          {
            key: "actions",
            header: "Tindakan",
            align: "right" as const,
            render: (row: ProductItem) => (
              <div className="flex items-center justify-end gap-1.5">
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => void openAliasDrawer(row)}
                  leftIcon={<Tag className="h-3.5 w-3.5" />}
                >
                  Alias
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => openEditModal(row)}
                  leftIcon={<Edit3 className="h-3.5 w-3.5" />}
                >
                  Ubah
                </Button>
                {row.status === "active" ? (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => setDeactivatingProduct(row)}
                    aria-label={`Nonaktifkan ${row.name}`}
                    className="text-danger hover:bg-danger-soft"
                  >
                    <Power className="h-4 w-4" />
                  </Button>
                ) : null}
              </div>
            ),
          } satisfies DataTableColumn<ProductItem>,
        ]
      : []),
  ];

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="Katalog Bahan & Produk"
        icon={<Package className="h-5 w-5" />}
        accentTone="info"
        breadcrumbs={[{ label: "Kulakan" }, { label: "Katalog Produk" }]}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {canReadInventory ? (
              <Link href="/inventory">
                <Button variant="outline" size="sm" rightIcon={<ArrowRight className="h-4 w-4" />}>
                  Batch &amp; FEFO
                </Button>
              </Link>
            ) : null}
            {canManage ? (
              <Button
                variant="secondary"
                size="sm"
                onClick={openCreateModal}
                leftIcon={<Plus className="h-4 w-4" />}
              >
                Tambah Produk
              </Button>
            ) : null}
          </div>
        }
      />

      <FilterBar
        collapsibleOnMobile
        mobileLabel="Cari &amp; Urutkan Produk"
        stickyLabel="Cari &amp; Filter Produk"
        activeCount={(search ? 1 : 0) + (statusFilter ? 1 : 0)}
      >
        <SearchInput
          value={search}
          onChange={(v) => {
            setSearch(v);
            setOffset(0);
          }}
          placeholder="Cari nama produk atau kategori..."
          className="w-full sm:min-w-[16rem] sm:flex-1"
        />
        <Select
          aria-label="Filter status produk"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value as "" | ProductStatus);
            setOffset(0);
          }}
          options={[
            { value: "", label: "Semua Status" },
            { value: "active", label: "Aktif" },
            { value: "inactive", label: "Nonaktif" },
          ]}
          containerClassName="w-full sm:w-48 shrink-0"
        />
        <Select
          aria-label="Urutkan produk"
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value as ProductSortField)}
          options={[
            { value: "name", label: "Urut: Nama (A-Z)" },
            { value: "sale_price", label: "Urut: Harga Jual" },
            { value: "category", label: "Urut: Kategori" },
            { value: "updated_at", label: "Urut: Terbaru Diubah" },
          ]}
          containerClassName="w-full sm:w-52 shrink-0"
        />
      </FilterBar>

      {error ? (
        <ErrorState
          title={error.userTitle}
          description={error.userMessage}
          nextStep={error.nextStep}
          requestId={error.requestId}
          onRetry={() => void loadProducts()}
        />
      ) : (
        <>
          <DataTable
            columns={columns}
            data={products}
            rowKey={(r) => r.id}
            caption="Daftar katalog produk toko"
            isLoading={isLoading}
            emptyState={
              <EmptyState
                title="Belum ada produk di katalog"
                description="Tambahkan produk oleh-oleh beserta harga jual resmi agar dapat digunakan di POS dan penerimaan konsinyasi."
                action={
                  canManage ? (
                    <Button
                      variant="primary"
                      onClick={openCreateModal}
                      leftIcon={<Plus className="h-4 w-4" />}
                    >
                      Tambah Produk Pertama
                    </Button>
                  ) : undefined
                }
              />
            }
          />
          {total > PAGE_LIMIT ? (
            <TablePagination
              total={total}
              offset={offset}
              limit={PAGE_LIMIT}
              onOffsetChange={setOffset}
            />
          ) : null}
        </>
      )}

      {/* Create / Edit Product Modal */}
      <Modal
        open={formOpen}
        onClose={() => setFormOpen(false)}
        title={editingProduct ? "Ubah Produk" : "Tambah Produk Baru"}
        description={
          editingProduct
            ? "Perubahan harga jual hanya berlaku untuk transaksi baru dan tidak mengubah riwayat transaksi selesai."
            : "Isi informasi katalog dasar produk sesuai ketentuan toko."
        }
        footer={
          <>
            <Button variant="outline" onClick={() => setFormOpen(false)}>
              Batal
            </Button>
            <Button variant="primary" isLoading={isSaving} onClick={validateAndRequestSave}>
              {editingProduct ? "Simpan Perubahan" : "Tambah Produk"}
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3.5">
          {formError ? <Alert tone="danger" message={formError} /> : null}
          <Input
            label="Nama Produk"
            required
            placeholder="Contoh: Bakpia Pathok Kacang Hijau"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
            <Input
              label="Kategori"
              required
              placeholder="Contoh: Oleh-Oleh"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            />
            <Input
              label="Satuan"
              required
              placeholder="kotak, bungkus, toples"
              value={unit}
              onChange={(e) => setUnit(e.target.value)}
            />
          </div>
          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-3">
            <Input
              label="Harga Jual (Rp)"
              type="number"
              min="1"
              step="100"
              required
              disabled={Boolean(editingProduct && !canUpdatePrice)}
              placeholder="25000"
              value={salePrice}
              onChange={(e) => setSalePrice(e.target.value)}
              helperText={
                editingProduct && !canUpdatePrice
                  ? "Perubahan harga jual memerlukan izin Pemilik Toko."
                  : undefined
              }
            />
            <Input
              label="Umur Simpan (Hari)"
              type="number"
              min="1"
              placeholder="Opsional"
              value={shelfLifeDays}
              onChange={(e) => setShelfLifeDays(e.target.value)}
            />
            <Input
              label="Batas Stok Kritis"
              type="number"
              min="0"
              placeholder="Opsional"
              value={minStockThreshold}
              onChange={(e) => setMinStockThreshold(e.target.value)}
              helperText="Kosongkan bila ikut default toko"
            />
          </div>
          {!editingProduct ? (
            <Input
              label="Alias Penyebutan Suara (Opsional)"
              placeholder="Pisahkan dengan koma, misal: bakpia ijo, pia kacang"
              value={initialAliases}
              onChange={(e) => setInitialAliases(e.target.value)}
            />
          ) : null}
        </div>
      </Modal>

      <ConfirmationDialog
        open={confirmSaveOpen}
        onClose={() => setConfirmSaveOpen(false)}
        onConfirm={performSaveProduct}
        title="Konfirmasi Perubahan Produk?"
        description={`Simpan pembaruan untuk "${name.trim()}"? Perubahan harga akan tercatat pada log audit toko.`}
        confirmLabel="Ya, Simpan"
        isLoading={isSaving}
      />

      <ConfirmationDialog
        open={Boolean(deactivatingProduct)}
        onClose={() => setDeactivatingProduct(null)}
        onConfirm={handleConfirmDeactivate}
        title="Nonaktifkan Produk?"
        description={`Produk "${deactivatingProduct?.name ?? ""}" tidak akan muncul pada transaksi penjualan baru, tetapi riwayat transaksi dan batch lama tetap terjaga.`}
        confirmLabel="Ya, Nonaktifkan"
        tone="danger"
        isLoading={isDeactivating}
      />

      {/* Alias Drawer (FR-004) */}
      <Drawer
        open={Boolean(aliasProduct)}
        onClose={() => setAliasProduct(null)}
        title={`Alias: ${aliasProduct?.name ?? ""}`}
        side="right"
      >
        <p className="mb-4 text-xs leading-relaxed text-text-secondary">
          Tambahkan nama informal atau sebutan lokal agar kasir suara lebih akurat mengenali produk
          ini.
        </p>

        {aliasWarning ? (
          <Alert tone="warning" message={aliasWarning} className="mb-4" />
        ) : null}

        <form onSubmit={(e) => void handleAddAlias(e)} className="mb-5 flex gap-2">
          <Input
            aria-label="Alias produk baru"
            placeholder="Contoh: bakpia ijo"
            value={newAlias}
            onChange={(e) => setNewAlias(e.target.value)}
            containerClassName="flex-1"
          />
          <Button type="submit" variant="primary" size="md" isLoading={isAliasBusy}>
            Tambah
          </Button>
        </form>

        {aliases.length === 0 ? (
          <EmptyState
            title="Belum ada alias"
            description="Tambahkan alias nama produk untuk mempermudah transaksi suara."
          />
        ) : (
          <ul className="flex flex-col gap-2">
            {aliases.map((al) => (
              <li
                key={al.id}
                className="flex items-center justify-between gap-2 rounded-2xl border border-border bg-surface-subtle px-3.5 py-2.5"
              >
                <div>
                  <p className="text-sm font-medium text-text-primary">{al.alias}</p>
                  <Badge tone="neutral" className="mt-1 font-mono text-[10px]">
                    {al.normalized_alias}
                  </Badge>
                </div>
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={isAliasBusy}
                  onClick={() => void handleDeactivateAlias(al)}
                  aria-label={`Hapus alias ${al.alias}`}
                  className="text-danger hover:bg-danger-soft"
                >
                  <Trash2 className="h-4 w-4" />
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Drawer>
    </div>
  );
}
