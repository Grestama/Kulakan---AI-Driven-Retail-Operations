"use client";

import * as React from "react";
import Link from "next/link";
import { Printer, Receipt, RefreshCw, ShoppingBag, XCircle } from "lucide-react";
import { posService } from "@/services";
import { useAuth } from "@/features/auth/AuthProvider";
import { formatDateTimeID, formatNumber } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type { PosReceiptResponse, SaleRecord, SaleStatus } from "@/types/pos";
import {
  EmptyState,
  ErrorState,
  Modal,
  useToast,
} from "@/components/feedback";
import { CurrencyDisplay, PaymentStatusBadge } from "@/components/shared";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  DataTable,
  FilterBar,
  Input,
  PageHeader,
  SearchInput,
  Select,
  TablePagination,
  type DataTableColumn,
} from "@/components/ui";

export function CashierTransactionsFeature() {
  const { user } = useAuth();
  const { pushToast } = useToast();

  const [sales, setSales] = React.useState<SaleRecord[]>([]);
  const [total, setTotal] = React.useState(0);
  const [offset, setOffset] = React.useState(0);
  const limit = 20;
  const [statusFilter, setStatusFilter] = React.useState<string>("");
  const [searchTerm, setSearchTerm] = React.useState("");
  const [isLoading, setIsLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiClientError | null>(null);

  const [selectedSale, setSelectedSale] = React.useState<SaleRecord | null>(null);
  const [receiptModal, setReceiptModal] = React.useState<PosReceiptResponse | null>(null);
  const [cancellingSale, setCancellingSale] = React.useState<SaleRecord | null>(null);
  const [cancelReason, setCancelReason] = React.useState("");
  const [isBusy, setIsBusy] = React.useState(false);

  const loadSales = React.useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const res = await posService.listSales({
        status: statusFilter ? (statusFilter as SaleStatus) : undefined,
        offset,
        limit,
      });
      setSales(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError({
              status: 0,
              code: "UNKNOWN",
              userTitle: "Gagal memuat riwayat transaksi",
              userMessage: "Daftar transaksi belum dapat dimuat saat ini.",
              nextStep: "Coba muat ulang.",
              isRetryable: true,
            }),
      );
    } finally {
      setIsLoading(false);
    }
  }, [statusFilter, offset]);

  React.useEffect(() => {
    void loadSales();
  }, [loadSales]);

  const filteredSales = React.useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    if (!q) return sales;
    return sales.filter(
      (s) =>
        (s.transaction_number ?? "").toLowerCase().includes(q) ||
        s.items.some((it) => it.product_name_snapshot.toLowerCase().includes(q)),
    );
  }, [sales, searchTerm]);

  const handleOpenReceipt = async (sale: SaleRecord) => {
    setIsBusy(true);
    try {
      const rec =
        sale.status === "paid"
          ? await posService.getFinalReceipt(sale.id)
          : await posService.getReceiptPreview(sale.id);
      setReceiptModal(rec);
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal memuat struk",
        message: apiErr?.userMessage ?? "Coba kembali.",
      });
    } finally {
      setIsBusy(false);
    }
  };

  const handleCancelUnpaidSale = async () => {
    if (!cancellingSale || cancelReason.trim().length < 3) return;
    setIsBusy(true);
    try {
      await posService.cancelSale(cancellingSale.id, cancelReason.trim());
      pushToast({ tone: "info", title: "Pesanan dibatalkan" });
      setCancellingSale(null);
      setCancelReason("");
      await loadSales();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal membatalkan pesanan",
        message: apiErr?.userMessage ?? "Pesanan berstatus lunas atau QRIS aktif tidak dapat dibatalkan di sini.",
      });
    } finally {
      setIsBusy(false);
    }
  };

  const columns: DataTableColumn<SaleRecord>[] = [
    {
      key: "tx",
      header: "No. Transaksi",
      render: (row) => (
        <div>
          <p className="font-mono text-xs font-semibold text-text-primary">
            {row.transaction_number ?? row.id.slice(0, 8)}
          </p>
          <p className="text-[11px] text-text-muted">{formatDateTimeID(row.transaction_date)}</p>
        </div>
      ),
    },
    {
      key: "items",
      header: "Item",
      render: (row) => (
        <span className="text-xs text-text-secondary">
          {formatNumber(row.items.length)} item
        </span>
      ),
    },
    {
      key: "method",
      header: "Metode",
      render: (row) => (
        <Badge tone="neutral">
          {row.payment_method === "cash"
            ? "Tunai"
            : row.payment_method
              ? "QRIS"
              : "Belum dipilih"}
        </Badge>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (row) => (
        <PaymentStatusBadge
          status={
            row.status as
              | "paid"
              | "awaiting_payment"
              | "failed"
              | "expired"
              | "cancelled"
          }
        />
      ),
    },
    {
      key: "total",
      header: "Total",
      align: "right",
      render: (row) => <CurrencyDisplay amount={row.grand_total} className="text-sm" />,
    },
    {
      key: "actions",
      header: "Aksi",
      align: "right",
      render: (row) => (
        <div className="flex justify-end gap-1.5">
          <Button variant="ghost" size="sm" onClick={() => setSelectedSale(row)}>
            Detail
          </Button>
          <Button
            variant="outline"
            size="sm"
            leftIcon={<Receipt className="h-3.5 w-3.5" />}
            onClick={() => void handleOpenReceipt(row)}
          >
            Struk
          </Button>
          {row.status === "awaiting_payment" ? (
            <Button
              variant="ghost"
              size="sm"
              className="text-danger hover:bg-danger-soft"
              leftIcon={<XCircle className="h-3.5 w-3.5" />}
              onClick={() => {
                setCancellingSale(row);
                setCancelReason("");
              }}
            >
              Batal
            </Button>
          ) : null}
        </div>
      ),
    },
  ];

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title={user?.role === "cashier" ? "Transaksi Saya" : "Riwayat Transaksi POS"}
        description={
          user?.role === "cashier"
            ? "Daftar transaksi yang Anda proses, status pembayaran, dan cetak ulang struk."
            : "Riwayat transaksi Point of Sale di toko Anda."
        }
        breadcrumbs={[{ label: "Kulakan" }, { label: "Transaksi" }]}
        actions={
          <div className="flex flex-wrap gap-2">
            <Link href="/pos">
              <Button variant="primary" size="sm" leftIcon={<ShoppingBag className="h-4 w-4" />}>
                Buka POS
              </Button>
            </Link>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => void loadSales()}
              leftIcon={<RefreshCw className="h-4 w-4" />}
            >
              Muat Ulang
            </Button>
          </div>
        }
      />

      <FilterBar
        collapsibleOnMobile
        mobileLabel="Cari &amp; Saring Transaksi"
        stickyLabel="Cari &amp; Filter Transaksi"
        activeCount={(searchTerm ? 1 : 0) + (statusFilter ? 1 : 0)}
      >
        <SearchInput
          value={searchTerm}
          onChange={setSearchTerm}
          placeholder="Cari nomor transaksi atau nama menu..."
          className="w-full sm:min-w-[16rem] sm:flex-1"
        />
        <Select
          aria-label="Filter status transaksi"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setOffset(0);
          }}
          options={[
            { value: "", label: "Semua Status" },
            { value: "paid", label: "Lunas" },
            { value: "awaiting_payment", label: "Menunggu Pembayaran" },
            { value: "cancelled", label: "Dibatalkan" },
            { value: "expired", label: "Kedaluwarsa" },
            { value: "failed", label: "Gagal" },
          ]}
          containerClassName="w-full sm:w-52 shrink-0"
        />
      </FilterBar>

      <Card padding="lg">
        <CardHeader>
          <CardTitle>Daftar Transaksi</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">

          {error ? (
            <ErrorState
              title={error.userTitle}
              description={error.userMessage}
              onRetry={() => void loadSales()}
            />
          ) : (
            <DataTable
              columns={columns}
              data={filteredSales}
              rowKey={(row) => row.id}
              isLoading={isLoading}
              emptyState={
                <EmptyState
                  title="Belum Ada Transaksi"
                  description="Transaksi yang Anda buat di Point of Sale akan tampil di sini."
                />
              }
            />
          )}

          {total > limit ? (
            <TablePagination
              total={total}
              limit={limit}
              offset={offset}
              onOffsetChange={setOffset}
            />
          ) : null}
        </CardContent>
      </Card>

      {/* Sale Detail Modal */}
      <Modal
        open={Boolean(selectedSale)}
        onClose={() => setSelectedSale(null)}
        title={`Detail Transaksi ${selectedSale?.transaction_number ?? ""}`}
        size="md"
      >
        {selectedSale ? (
          <div className="flex flex-col gap-4 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-surface-subtle p-3">
              <div>
                <p className="text-xs text-text-muted">Waktu Transaksi</p>
                <p className="font-semibold">{formatDateTimeID(selectedSale.transaction_date)}</p>
              </div>
              <PaymentStatusBadge
                status={
                  selectedSale.status as
                    | "paid"
                    | "awaiting_payment"
                    | "failed"
                    | "expired"
                    | "cancelled"
                }
              />
            </div>

            <ul className="divide-y divide-border rounded-xl border border-border">
              {selectedSale.items.map((item) => (
                <li key={item.id} className="flex items-center justify-between gap-2 p-3">
                  <div>
                    <p className="font-medium text-text-primary">{item.product_name_snapshot}</p>
                    <p className="text-xs text-text-muted">
                      {item.quantity} {item.unit_snapshot} ×{" "}
                      <CurrencyDisplay amount={item.unit_price_snapshot} />
                    </p>
                  </div>
                  <CurrencyDisplay amount={item.subtotal} />
                </li>
              ))}
            </ul>

            <div className="flex items-center justify-between border-t border-border pt-3 font-bold">
              <span>Total</span>
              <CurrencyDisplay amount={selectedSale.grand_total} className="text-base" />
            </div>

            <div className="flex justify-end gap-2">
              <Button
                variant="outline"
                leftIcon={<Receipt className="h-4 w-4" />}
                onClick={() => {
                  const target = selectedSale;
                  setSelectedSale(null);
                  void handleOpenReceipt(target);
                }}
              >
                Lihat Struk
              </Button>
            </div>
          </div>
        ) : null}
      </Modal>

      {/* Receipt Modal with Print */}
      <Modal
        open={Boolean(receiptModal)}
        onClose={() => setReceiptModal(null)}
        title={receiptModal?.is_final_payment_proof ? "Struk Resmi (Lunas)" : "Pratinjau Struk"}
        size="md"
      >
        {receiptModal ? (
          <div className="flex flex-col gap-3 text-sm">
            <div className="rounded-xl border border-border bg-surface-subtle p-4 text-center">
              <p className="font-bold text-text-primary">{receiptModal.store.store_name}</p>
              <p className="mt-0.5 font-mono text-xs text-text-muted">
                {receiptModal.transaction_number ?? receiptModal.sale_id}
              </p>
              <p className="mt-1 text-xs text-text-secondary">
                Kasir: {receiptModal.cashier.cashier_name} ·{" "}
                {formatDateTimeID(receiptModal.transaction_date)}
              </p>
            </div>

            <ul className="divide-y divide-border rounded-xl border border-border">
              {receiptModal.items.map((it) => (
                <li key={it.line_number} className="flex items-center justify-between gap-2 p-2.5">
                  <div>
                    <p className="font-medium">{it.product_name}</p>
                    <p className="text-xs text-text-muted">
                      {it.quantity} {it.unit} × <CurrencyDisplay amount={it.unit_price} />
                    </p>
                  </div>
                  <CurrencyDisplay amount={it.subtotal} />
                </li>
              ))}
            </ul>

            <div className="flex items-center justify-between border-t border-border pt-2 font-bold">
              <span>Total Pembayaran</span>
              <CurrencyDisplay amount={receiptModal.grand_total} className="text-base" />
            </div>

            {receiptModal.notice ? (
              <p className="rounded-xl bg-info-soft p-2.5 text-xs text-info">
                {receiptModal.notice}
              </p>
            ) : null}

            <div className="flex justify-end gap-2 pt-2">
              <Button variant="ghost" onClick={() => setReceiptModal(null)}>
                Tutup
              </Button>
              <Button
                variant="primary"
                leftIcon={<Printer className="h-4 w-4" />}
                onClick={() => window.print()}
              >
                Cetak Struk
              </Button>
            </div>
          </div>
        ) : null}
      </Modal>

      {/* Cancel Unpaid Sale Modal */}
      <Modal
        open={Boolean(cancellingSale)}
        onClose={() => setCancellingSale(null)}
        title="Batalkan Pesanan Belum Lunas?"
        size="sm"
        footer={
          <>
            <Button variant="outline" size="sm" onClick={() => setCancellingSale(null)} disabled={isBusy}>
              Kembali
            </Button>
            <Button
              variant="danger"
              size="sm"
              isLoading={isBusy}
              onClick={() => void handleCancelUnpaidSale()}
            >
              Ya, Batalkan
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3">
          <p className="text-sm text-text-secondary">
            Pesanan {cancellingSale?.transaction_number ?? ""} akan dibatalkan.
          </p>
          <Input
            label="Alasan Pembatalan"
            placeholder="Contoh: Pelanggan membatalkan pesanan"
            value={cancelReason}
            onChange={(e) => setCancelReason(e.target.value)}
            required
          />
        </div>
      </Modal>
    </div>
  );
}
