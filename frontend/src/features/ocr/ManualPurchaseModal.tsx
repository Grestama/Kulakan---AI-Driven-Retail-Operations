"use client";

import * as React from "react";
import { Plus, Trash2 } from "lucide-react";
import { purchaseService } from "@/services";
import { ApiClientError } from "@/types/api";
import type { ExpirationStatus } from "@/types/inventory";
import type { ProductItem } from "@/types/product";
import type { PurchaseRecord } from "@/types/purchase";
import type { SupplierItem } from "@/types/supplier";
import { Alert, Modal, useToast } from "@/components/feedback";
import { CurrencyDisplay } from "@/components/shared";
import { Button, Checkbox, Input, Select } from "@/components/ui";
import { STANDARD_CULINARY_UNITS } from "@/features/ocr/PurchaseLineItemsEditor";

interface ManualItemDraft {
  key: string;
  product_name: string;
  product_id: string;
  quantity: string;
  unit: string;
  unit_price: string;
  expiration_status: ExpirationStatus;
  expiration_date: string;
}

function makeEmptyManualItem(): ManualItemDraft {
  return {
    key: `mp-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    product_name: "",
    product_id: "",
    quantity: "1",
    unit: "pcs",
    unit_price: "",
    expiration_status: "unknown_needs_inspection",
    expiration_date: "",
  };
}

export interface ManualPurchaseModalProps {
  open: boolean;
  onClose: () => void;
  products: ProductItem[];
  suppliers: SupplierItem[];
  onCreated: (purchase: PurchaseRecord) => void;
  canApprovePurchase?: boolean;
}

export function ManualPurchaseModal({
  open,
  onClose,
  products,
  suppliers,
  onCreated,
  canApprovePurchase = true,
}: ManualPurchaseModalProps) {
  const { pushToast } = useToast();
  const [supplierId, setSupplierId] = React.useState("");
  const [supplierName, setSupplierName] = React.useState("");
  const [invoiceNumber, setInvoiceNumber] = React.useState("");
  const [transactionDate, setTransactionDate] = React.useState("");
  const [discount, setDiscount] = React.useState("0");
  const [tax, setTax] = React.useState("0");
  const [additionalFee, setAdditionalFee] = React.useState("0");
  const [notes, setNotes] = React.useState("");
  const [postToInventory, setPostToInventory] = React.useState(false);
  const [items, setItems] = React.useState<ManualItemDraft[]>([makeEmptyManualItem()]);
  const [validationError, setValidationError] = React.useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = React.useState(false);
  const submitNonceRef = React.useRef<string>(`mp-${Date.now()}`);

  React.useEffect(() => {
    if (open) {
      submitNonceRef.current = `mp-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      setValidationError(null);
    }
  }, [open]);

  const itemsSubtotal = React.useMemo(() => {
    let sum = 0;
    for (const item of items) {
      const q = Number(item.quantity);
      const p = Number(item.unit_price);
      if (Number.isFinite(q) && q > 0 && Number.isFinite(p) && p >= 0) {
        sum += q * p;
      }
    }
    return sum;
  }, [items]);

  const estimatedTotal = Math.max(
    0,
    itemsSubtotal - Number(discount || 0) + Number(tax || 0) + Number(additionalFee || 0),
  );

  const handleSubmit = async () => {
    setValidationError(null);
    for (let i = 0; i < items.length; i += 1) {
      const it = items[i];
      if (!it.product_name.trim()) {
        setValidationError(`Baris #${i + 1}: nama barang wajib diisi.`);
        return;
      }
      const q = Number(it.quantity);
      if (!Number.isInteger(q) || q < 1) {
        setValidationError(`Baris #${i + 1}: jumlah harus bilangan bulat minimal 1.`);
        return;
      }
      if (it.unit_price.trim()) {
        const p = Number(it.unit_price);
        if (!Number.isFinite(p) || p < 0) {
          setValidationError(`Baris #${i + 1}: harga satuan tidak boleh negatif.`);
          return;
        }
      }
      if (it.expiration_status === "known" && !it.expiration_date) {
        setValidationError(
          `Baris #${i + 1}: tanggal kedaluwarsa wajib diisi jika status 'Ada Tanggal'.`,
        );
        return;
      }
      if (postToInventory && !it.product_id) {
        setValidationError(
          `Baris #${i + 1}: pilih produk katalog atau matikan opsi posting langsung ke stok.`,
        );
        return;
      }
    }

    setIsSubmitting(true);
    try {
      const created = await purchaseService.createPurchase(
        {
          supplier_id: supplierId || null,
          supplier_name: supplierName.trim() || null,
          invoice_number: invoiceNumber.trim() || null,
          transaction_date: transactionDate || null,
          discount_amount: Number(discount || 0).toFixed(2),
          tax_amount: Number(tax || 0).toFixed(2),
          additional_fee_amount: Number(additionalFee || 0).toFixed(2),
          notes: notes.trim() || null,
          post_to_inventory: canApprovePurchase ? postToInventory : false,
          items: items.map((it) => {
            const q = Number(it.quantity);
            const hasPrice = it.unit_price.trim() !== "";
            const p = hasPrice ? Number(it.unit_price) : null;
            return {
              product_name: it.product_name.trim(),
              product_id: it.product_id || null,
              quantity: q,
              unit: it.unit || "pcs",
              unit_price: p !== null ? p.toFixed(2) : null,
              subtotal: p !== null ? (q * p).toFixed(2) : null,
              expiration_status: it.expiration_status,
              expiration_date: it.expiration_status === "known" ? it.expiration_date : null,
            };
          }),
        },
        submitNonceRef.current,
      );
      pushToast({
        tone: "success",
        title: "Pembelian manual tersimpan",
        message: `${created.purchase_number} berhasil dicatat${
          created.inventory_posting_status === "posted_to_inventory"
            ? " dan masuk ke batch stok."
            : "."
        }`,
      });
      setItems([makeEmptyManualItem()]);
      setInvoiceNumber("");
      setNotes("");
      onCreated(created);
      onClose();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      setValidationError(
        apiErr?.userMessage ?? "Gagal menyimpan catatan pembelian manual. Periksa kembali isian Anda.",
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Catat Pembelian Manual (Tanpa OCR)"
      description="Gunakan jalur ini jika nota tidak terbaca atau ingin mencatat pembelian bahan secara langsung."
      size="lg"
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            Batal
          </Button>
          <Button
            variant="primary"
            isLoading={isSubmitting}
            onClick={() => void handleSubmit()}
          >
            Simpan Pembelian
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        {validationError ? <Alert tone="danger" message={validationError} /> : null}

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Select
            label="Pilih Pemasok Katalog (Opsional)"
            value={supplierId}
            onChange={(e) => {
              const id = e.target.value;
              setSupplierId(id);
              const found = suppliers.find((s) => s.id === id);
              if (found && !supplierName.trim()) {
                setSupplierName(found.name);
              }
            }}
            options={[
              { value: "", label: "Pemasok umum / belum terdaftar" },
              ...suppliers.map((s) => ({ value: s.id, label: s.name })),
            ]}
          />
          <Input
            label="Nama Toko / Pemasok"
            value={supplierName}
            onChange={(e) => setSupplierName(e.target.value)}
            placeholder="Contoh: Toko Bahan Kue Jaya"
          />
          <Input
            label="Nomor Nota / Invoice"
            value={invoiceNumber}
            onChange={(e) => setInvoiceNumber(e.target.value)}
          />
          <Input
            label="Tanggal Nota"
            type="date"
            value={transactionDate}
            onChange={(e) => setTransactionDate(e.target.value)}
          />
        </div>

        <div className="flex flex-col gap-2.5">
          <div className="flex items-center justify-between">
            <p className="text-xs font-semibold uppercase tracking-wide text-text-muted">
              Daftar Barang ({items.length})
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setItems((prev) => [...prev, makeEmptyManualItem()])}
              leftIcon={<Plus className="h-3.5 w-3.5" />}
            >
              Tambah Baris
            </Button>
          </div>

          {items.map((item, idx) => (
            <div
              key={item.key}
              className="rounded-2xl border border-border bg-surface-subtle/50 p-3 text-xs"
            >
              <div className="mb-2 flex items-center justify-between">
                <span className="font-bold text-text-secondary">Item #{idx + 1}</span>
                {items.length > 1 ? (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="text-danger"
                    onClick={() =>
                      setItems((prev) => prev.filter((row) => row.key !== item.key))
                    }
                    leftIcon={<Trash2 className="h-3.5 w-3.5" />}
                  >
                    Hapus
                  </Button>
                ) : null}
              </div>

              <div className="grid grid-cols-1 gap-2 sm:grid-cols-12">
                <div className="sm:col-span-5">
                  <Input
                    label="Nama Barang"
                    value={item.product_name}
                    onChange={(e) =>
                      setItems((prev) =>
                        prev.map((r) =>
                          r.key === item.key ? { ...r, product_name: e.target.value } : r,
                        ),
                      )
                    }
                  />
                </div>
                <div className="sm:col-span-2">
                  <Input
                    label="Jumlah"
                    type="number"
                    min={1}
                    value={item.quantity}
                    onChange={(e) =>
                      setItems((prev) =>
                        prev.map((r) =>
                          r.key === item.key ? { ...r, quantity: e.target.value } : r,
                        ),
                      )
                    }
                  />
                </div>
                <div className="sm:col-span-2">
                  <Select
                    label="Satuan"
                    value={item.unit}
                    onChange={(e) =>
                      setItems((prev) =>
                        prev.map((r) =>
                          r.key === item.key ? { ...r, unit: e.target.value } : r,
                        ),
                      )
                    }
                    options={[...STANDARD_CULINARY_UNITS]}
                  />
                </div>
                <div className="sm:col-span-3">
                  <Input
                    label="Harga Satuan (Rp)"
                    type="number"
                    min={0}
                    value={item.unit_price}
                    onChange={(e) =>
                      setItems((prev) =>
                        prev.map((r) =>
                          r.key === item.key ? { ...r, unit_price: e.target.value } : r,
                        ),
                      )
                    }
                  />
                </div>
              </div>

              <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-12">
                <div className="sm:col-span-5">
                  <Select
                    label="Hubungkan Katalog"
                    value={item.product_id}
                    onChange={(e) => {
                      const pid = e.target.value;
                      const prod = products.find((p) => p.id === pid);
                      setItems((prev) =>
                        prev.map((r) =>
                          r.key === item.key
                            ? {
                                ...r,
                                product_id: pid,
                                product_name: r.product_name || (prod?.name ?? ""),
                                unit: prod?.unit ?? r.unit,
                              }
                            : r,
                        ),
                      );
                    }}
                    options={[
                      { value: "", label: "Belum dihubungkan ke katalog" },
                      ...products.map((p) => ({
                        value: p.id,
                        label: `${p.name} (${p.unit})`,
                      })),
                    ]}
                  />
                </div>
                <div className="sm:col-span-4">
                  <Select
                    label="Kedaluwarsa Barang"
                    value={item.expiration_status}
                    onChange={(e) =>
                      setItems((prev) =>
                        prev.map((r) =>
                          r.key === item.key
                            ? {
                                ...r,
                                expiration_status: e.target.value as ExpirationStatus,
                                expiration_date:
                                  e.target.value === "known" ? r.expiration_date : "",
                              }
                            : r,
                        ),
                      )
                    }
                    options={[
                      { value: "unknown_needs_inspection", label: "Belum diketahui" },
                      { value: "known", label: "Ada tanggal ED" },
                      { value: "not_applicable", label: "Tidak berlaku" },
                    ]}
                  />
                </div>
                {item.expiration_status === "known" ? (
                  <div className="sm:col-span-3">
                    <Input
                      label="Tanggal ED"
                      type="date"
                      value={item.expiration_date}
                      onChange={(e) =>
                        setItems((prev) =>
                          prev.map((r) =>
                            r.key === item.key ? { ...r, expiration_date: e.target.value } : r,
                          ),
                        )
                      }
                    />
                  </div>
                ) : null}
              </div>
            </div>
          ))}
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <Input
            label="Diskon (Rp)"
            type="number"
            min={0}
            value={discount}
            onChange={(e) => setDiscount(e.target.value)}
          />
          <Input
            label="Pajak / PPN (Rp)"
            type="number"
            min={0}
            value={tax}
            onChange={(e) => setTax(e.target.value)}
          />
          <Input
            label="Biaya Tambahan (Rp)"
            type="number"
            min={0}
            value={additionalFee}
            onChange={(e) => setAdditionalFee(e.target.value)}
          />
        </div>

        <Input
          label="Catatan Pembelian (Opsional)"
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
        />

        <div className="flex items-center justify-between rounded-2xl bg-surface-subtle px-4 py-2.5 text-sm">
          <span className="font-medium text-text-secondary">Estimasi Total Pembelian</span>
          <span className="font-bold text-text-primary">
            <CurrencyDisplay amount={estimatedTotal} />
          </span>
        </div>

        <Checkbox
          label="Langsung masukkan ke stok batch inventori"
          description={
            canApprovePurchase
              ? "Hanya dapat diaktifkan apabila seluruh item di atas sudah dihubungkan ke katalog."
              : "Posting langsung ke stok memerlukan izin Pemilik Toko. Catatan pembelian akan disimpan untuk menunggu persetujuan."
          }
          disabled={!canApprovePurchase}
          checked={canApprovePurchase ? postToInventory : false}
          onChange={(e) => setPostToInventory(e.target.checked)}
        />
      </div>
    </Modal>
  );
}
