"use client";

import * as React from "react";
import {
  Download,
  Edit3,
  Link2,
  Plus,
  QrCode,
  RefreshCw,
  ShieldOff,
  Trash2,
  UserPlus,
} from "lucide-react";
import { productService, supplierService } from "@/services";
import { useAuth } from "@/features/auth/AuthProvider";
import { hasPermission } from "@/lib/permissions/rbac";
import { ApiClientError } from "@/types/api";
import type { ProductItem } from "@/types/product";
import type {
  CooperationStatus,
  SupplierItem,
  SupplierProductItem,
  SupplierQRResponse,
} from "@/types/supplier";
import {
  Alert,
  ConfirmationDialog,
  Drawer,
  EmptyState,
  ErrorState,
  Modal,
  useToast,
} from "@/components/feedback";
import {
  Badge,
  Button,
  DataTable,
  FilterBar,
  Input,
  PageHeader,
  PasswordInput,
  SearchInput,
  Select,
  StatusBadge,
  TablePagination,
  Textarea,
  type DataTableColumn,
} from "@/components/ui";

export function SuppliersFeature() {
  const { user } = useAuth();
  const { pushToast } = useToast();
  const canManage = hasPermission(user, "suppliers:manage");
  const canGenerateQR = hasPermission(user, "suppliers:qr:generate");
  const canRevokeQR = hasPermission(user, "suppliers:qr:revoke");
  const canManageUsers = hasPermission(user, "users:manage");

  const [search, setSearch] = React.useState("");
  const [statusFilter, setStatusFilter] = React.useState<"" | CooperationStatus>("");
  const [offset, setOffset] = React.useState(0);
  const [suppliers, setSuppliers] = React.useState<SupplierItem[]>([]);
  const [total, setTotal] = React.useState(0);
  const [isLoading, setIsLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiClientError | null>(null);

  // Create / Edit modal
  const [formOpen, setFormOpen] = React.useState(false);
  const [editing, setEditing] = React.useState<SupplierItem | null>(null);
  const [code, setCode] = React.useState("");
  const [name, setName] = React.useState("");
  const [contactPerson, setContactPerson] = React.useState("");
  const [phone, setPhone] = React.useState("");
  const [email, setEmail] = React.useState("");
  const [address, setAddress] = React.useState("");
  const [coopStatus, setCoopStatus] = React.useState<CooperationStatus>("active");
  const [isSaving, setIsSaving] = React.useState(false);

  // QR Modal
  const [qrSupplier, setQrSupplier] = React.useState<SupplierItem | null>(null);
  const [qrData, setQrData] = React.useState<SupplierQRResponse | null>(null);
  const [isQrLoading, setIsQrLoading] = React.useState(false);
  const [confirmRevokeQrOpen, setConfirmRevokeQrOpen] = React.useState(false);

  // Product Mapping Drawer
  const [mapSupplier, setMapSupplier] = React.useState<SupplierItem | null>(null);
  const [mappedProducts, setMappedProducts] = React.useState<SupplierProductItem[]>([]);
  const [catalogProducts, setCatalogProducts] = React.useState<ProductItem[]>([]);
  const [selectedProdId, setSelectedProdId] = React.useState("");
  const [isMappingBusy, setIsMappingBusy] = React.useState(false);

  // Account Link Modal (Owner only)
  const [accountSupplier, setAccountSupplier] = React.useState<SupplierItem | null>(null);
  const [accEmail, setAccEmail] = React.useState("");
  const [accFullName, setAccFullName] = React.useState("");
  const [accPassword, setAccPassword] = React.useState("");
  const [isLinkingAccount, setIsLinkingAccount] = React.useState(false);

  const loadSuppliers = React.useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const res = await supplierService.listSuppliers({
        search: search.trim() || undefined,
        cooperation_status: statusFilter || undefined,
        offset,
        limit: 15,
      });
      setSuppliers(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError({
              status: 0,
              code: "UNKNOWN",
              userTitle: "Gagal memuat daftar pemasok",
              userMessage: "Data mitra pemasok belum dapat dimuat.",
              nextStep: "Coba muat ulang kembali.",
              isRetryable: true,
            }),
      );
    } finally {
      setIsLoading(false);
    }
  }, [search, statusFilter, offset]);

  const hasMountedRef = React.useRef(false);
  const prevSearchRef = React.useRef(search);

  React.useEffect(() => {
    const isInitialMount = !hasMountedRef.current;
    const searchChanged = prevSearchRef.current !== search;
    hasMountedRef.current = true;
    prevSearchRef.current = search;

    if (isInitialMount || !searchChanged) {
      void loadSuppliers();
      return;
    }

    const timer = setTimeout(() => void loadSuppliers(), 200);
    return () => clearTimeout(timer);
  }, [loadSuppliers, search]);

  const openCreate = () => {
    setEditing(null);
    setCode("");
    setName("");
    setContactPerson("");
    setPhone("");
    setEmail("");
    setAddress("");
    setCoopStatus("active");
    setFormOpen(true);
  };

  const openEdit = (s: SupplierItem) => {
    setEditing(s);
    setCode(s.supplier_code);
    setName(s.name);
    setContactPerson(s.contact_person ?? "");
    setPhone(s.phone ?? "");
    setEmail(s.email ?? "");
    setAddress(s.address ?? "");
    setCoopStatus(s.cooperation_status);
    setFormOpen(true);
  };

  const handleSaveSupplier = async () => {
    if (!code.trim() || !name.trim()) return;
    setIsSaving(true);
    try {
      const payload = {
        supplier_code: code.trim(),
        name: name.trim(),
        contact_person: contactPerson.trim() || null,
        phone: phone.trim() || null,
        email: email.trim() || null,
        address: address.trim() || null,
        cooperation_status: coopStatus,
      };
      if (editing) {
        await supplierService.updateSupplier(editing.id, payload);
        pushToast({ tone: "success", title: "Data pemasok diperbarui" });
      } else {
        await supplierService.createSupplier(payload);
        pushToast({ tone: "success", title: "Mitra pemasok terdaftar" });
      }
      setFormOpen(false);
      await loadSuppliers();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menyimpan pemasok",
        message: apiErr?.userMessage ?? "Periksa kode dan data pemasok.",
      });
    } finally {
      setIsSaving(false);
    }
  };

  const openQRModal = async (supplier: SupplierItem) => {
    setQrSupplier(supplier);
    setQrData(null);
    setIsQrLoading(true);
    try {
      const qr = await supplierService.getSupplierQR(supplier.id);
      setQrData(qr);
    } catch {
      setQrData(null);
    } finally {
      setIsQrLoading(false);
    }
  };

  const handleGenerateQR = async (forceRegenerate: boolean) => {
    if (!qrSupplier) return;
    setIsQrLoading(true);
    try {
      const qr = await supplierService.generateSupplierQR(qrSupplier.id, forceRegenerate);
      setQrData(qr);
      pushToast({
        tone: "success",
        title: forceRegenerate ? "QR Pemasok diterbitkan ulang" : "QR Pemasok dibuat",
        message: "Identitas QR siap dicetak atau dipindai pada penerimaan konsinyasi.",
      });
      await loadSuppliers();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal membuat QR pemasok",
        message: apiErr?.userMessage ?? "Pastikan status pemasok aktif.",
      });
    } finally {
      setIsQrLoading(false);
    }
  };

  const handleRevokeQR = async () => {
    if (!qrSupplier) return;
    setIsQrLoading(true);
    try {
      await supplierService.revokeSupplierQR(qrSupplier.id, "Dicabut oleh Pemilik Toko");
      setQrData(null);
      setConfirmRevokeQrOpen(false);
      pushToast({
        tone: "info",
        title: "QR Pemasok dicabut",
        message: "Kode QR lama tidak lagi berlaku untuk penerimaan barang.",
      });
      await loadSuppliers();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal mencabut QR",
        message: apiErr?.userMessage ?? "Coba lagi.",
      });
    } finally {
      setIsQrLoading(false);
    }
  };

  const openMappingDrawer = async (supplier: SupplierItem) => {
    setMapSupplier(supplier);
    setSelectedProdId("");
    setIsMappingBusy(true);
    try {
      const [mapped, catalog] = await Promise.all([
        supplierService.listSupplierProducts(supplier.id),
        productService.listProducts({ status: "active", limit: 200, offset: 0 }),
      ]);
      setMappedProducts(mapped.items.filter((i) => i.relationship_status === "active"));
      setCatalogProducts(catalog.items);
    } finally {
      setIsMappingBusy(false);
    }
  };

  const handleAddProductMapping = async () => {
    if (!mapSupplier || !selectedProdId) return;
    setIsMappingBusy(true);
    try {
      const added = await supplierService.addSupplierProduct(mapSupplier.id, selectedProdId);
      setMappedProducts((prev) => [...prev, added]);
      setSelectedProdId("");
      pushToast({ tone: "success", title: "Produk ditautkan ke pemasok" });
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menautkan produk",
        message: apiErr?.userMessage ?? "Produk mungkin sudah tertaut.",
      });
    } finally {
      setIsMappingBusy(false);
    }
  };

  const handleRemoveProductMapping = async (item: SupplierProductItem) => {
    if (!mapSupplier) return;
    setIsMappingBusy(true);
    try {
      await supplierService.removeSupplierProduct(mapSupplier.id, item.product_id);
      setMappedProducts((prev) => prev.filter((p) => p.id !== item.id));
    } finally {
      setIsMappingBusy(false);
    }
  };

  const handleLinkAccount = async () => {
    if (!accountSupplier || !accEmail.trim() || !accFullName.trim() || accPassword.length < 8) {
      return;
    }
    setIsLinkingAccount(true);
    try {
      await supplierService.linkSupplierAccount(accountSupplier.id, {
        email: accEmail.trim().toLowerCase(),
        full_name: accFullName.trim(),
        password: accPassword,
      });
      pushToast({
        tone: "success",
        title: "Akun Portal Pemasok dibuat",
        message: `${accEmail.trim()} kini dapat masuk ke Portal Pemasok.`,
      });
      setAccountSupplier(null);
      await loadSuppliers();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal membuat akun pemasok",
        message: apiErr?.userMessage ?? "Pastikan email belum digunakan dan kata sandi kuat.",
      });
    } finally {
      setIsLinkingAccount(false);
    }
  };

  const columns: DataTableColumn<SupplierItem>[] = [
    {
      key: "name",
      header: "Mitra Pemasok",
      render: (row) => (
        <div>
          <p className="font-semibold text-text-primary">{row.name}</p>
          <p className="mt-0.5 text-xs text-text-muted">
            <span className="font-mono">{row.supplier_code}</span>
            {row.contact_person ? ` · ${row.contact_person}` : ""}
            {row.phone ? ` · ${row.phone}` : ""}
          </p>
        </div>
      ),
    },
    {
      key: "qr",
      header: "Identitas QR",
      render: (row) => (
        <StatusBadge
          tone={row.qr_is_active ? "success" : "neutral"}
          label={row.qr_is_active ? "QR Aktif" : "Belum Terbit"}
        />
      ),
    },
    {
      key: "portal",
      header: "Akun Portal",
      render: (row) => (
        <Badge tone={row.user_id ? "info" : "neutral"}>
          {row.user_id ? "Terhubung" : "Belum Ada Akun"}
        </Badge>
      ),
    },
    {
      key: "status",
      header: "Kemitraan",
      render: (row) => (
        <StatusBadge
          tone={
            row.cooperation_status === "active"
              ? "success"
              : row.cooperation_status === "suspended"
                ? "warning"
                : "neutral"
          }
          label={
            row.cooperation_status === "active"
              ? "Aktif"
              : row.cooperation_status === "suspended"
                ? "Ditangguhkan"
                : "Nonaktif"
          }
        />
      ),
    },
    {
      key: "actions",
      header: "Tindakan",
      align: "right",
      render: (row) => (
        <div className="flex flex-wrap justify-end gap-1.5">
          {canGenerateQR ? (
            <Button
              variant="secondary"
              size="sm"
              onClick={() => void openQRModal(row)}
              leftIcon={<QrCode className="h-3.5 w-3.5" />}
            >
              QR
            </Button>
          ) : null}
          {canManage ? (
            <>
              <Button
                variant="outline"
                size="sm"
                onClick={() => void openMappingDrawer(row)}
                leftIcon={<Link2 className="h-3.5 w-3.5" />}
              >
                Produk
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => openEdit(row)}
                leftIcon={<Edit3 className="h-3.5 w-3.5" />}
              >
                Ubah
              </Button>
            </>
          ) : null}
          {canManageUsers && !row.user_id ? (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setAccountSupplier(row);
                setAccEmail(row.email ?? "");
                setAccFullName(row.contact_person ?? row.name);
                setAccPassword("");
              }}
              leftIcon={<UserPlus className="h-3.5 w-3.5" />}
            >
              Akun
            </Button>
          ) : null}
        </div>
      ),
    },
  ];

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="Mitra Pemasok"
        description="Kelola pemasok UMKM, pemetaan produk pasokan, identitas QR unik pemasok, serta akses Portal Pemasok."
        breadcrumbs={[{ label: "Kulakan" }, { label: "Mitra Pemasok" }]}
        actions={
          canManage ? (
            <Button
              variant="primary"
              size="sm"
              onClick={openCreate}
              leftIcon={<Plus className="h-4 w-4" />}
            >
              Tambah Pemasok
            </Button>
          ) : undefined
        }
      />

      <FilterBar>
        <SearchInput
          value={search}
          onChange={(v) => {
            setSearch(v);
            setOffset(0);
          }}
          placeholder="Cari nama atau kode pemasok..."
          className="w-full sm:min-w-[16rem] sm:flex-1"
        />
        <Select
          aria-label="Filter status kemitraan"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value as "" | CooperationStatus);
            setOffset(0);
          }}
          options={[
            { value: "", label: "Semua Status" },
            { value: "active", label: "Aktif" },
            { value: "suspended", label: "Ditangguhkan" },
            { value: "inactive", label: "Nonaktif" },
          ]}
          containerClassName="w-full sm:w-56 shrink-0"
        />
      </FilterBar>

      {error ? (
        <ErrorState
          title={error.userTitle}
          description={error.userMessage}
          nextStep={error.nextStep}
          onRetry={() => void loadSuppliers()}
        />
      ) : (
        <>
          <DataTable
            columns={columns}
            data={suppliers}
            rowKey={(s) => s.id}
            caption="Daftar mitra pemasok toko"
            isLoading={isLoading}
            emptyState={
              <EmptyState
                title="Belum ada mitra pemasok"
                description="Daftarkan pemasok UMKM untuk mulai menerbitkan QR identitas dan mencatat konsinyasi."
              />
            }
          />
          {total > 15 ? (
            <TablePagination
              total={total}
              offset={offset}
              limit={15}
              onOffsetChange={setOffset}
            />
          ) : null}
        </>
      )}

      {/* Supplier Create/Edit Modal */}
      <Modal
        open={formOpen}
        onClose={() => setFormOpen(false)}
        title={editing ? "Ubah Mitra Pemasok" : "Daftar Mitra Pemasok Baru"}
        footer={
          <>
            <Button variant="outline" onClick={() => setFormOpen(false)}>
              Batal
            </Button>
            <Button
              variant="primary"
              isLoading={isSaving}
              disabled={!code.trim() || !name.trim()}
              onClick={() => void handleSaveSupplier()}
            >
              Simpan
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3.5">
          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
            <Input
              label="Kode Pemasok"
              required
              placeholder="SUP-001"
              value={code}
              onChange={(e) => setCode(e.target.value)}
            />
            <Select
              label="Status Kemitraan"
              value={coopStatus}
              onChange={(e) => setCoopStatus(e.target.value as CooperationStatus)}
              options={[
                { value: "active", label: "Aktif" },
                { value: "suspended", label: "Ditangguhkan" },
                { value: "inactive", label: "Nonaktif" },
              ]}
            />
          </div>
          <Input
            label="Nama Usaha / Pemasok"
            required
            placeholder="Contoh: Bakpia Pathok 25"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
            <Input
              label="Narahubung"
              placeholder="Nama penanggung jawab"
              value={contactPerson}
              onChange={(e) => setContactPerson(e.target.value)}
            />
            <Input
              label="Nomor Telepon"
              placeholder="0812xxxxxxxx"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
            />
          </div>
          <Input
            label="Email (Opsional)"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          <Textarea
            label="Alamat Usaha (Opsional)"
            value={address}
            onChange={(e) => setAddress(e.target.value)}
          />
        </div>
      </Modal>

      {/* Supplier QR Identity Modal (FR-014 — strictly distinct from Payment QRIS!) */}
      <Modal
        open={Boolean(qrSupplier)}
        onClose={() => setQrSupplier(null)}
        title={`Identitas QR Pemasok — ${qrSupplier?.name ?? ""}`}
        description="QR ini digunakan khusus untuk identifikasi pemasok saat serah terima konsinyasi (BUKAN QRIS pembayaran)."
        size="md"
      >
        <div className="flex flex-col items-center gap-4">
          <Alert
            tone="info"
            message="Identitas QR Kulakan hanya berisi kode acak non-rahasia (KULAKAN:SUPPLIER:V1:...) tanpa kredensial atau data pembayaran."
            className="w-full"
          />

          {qrData ? (
            <>
              <div className="rounded-3xl border border-border bg-white p-5 shadow-xs">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={qrData.png_data_uri}
                  alt={`QR Identitas ${qrData.supplier_name}`}
                  className="h-52 w-52 object-contain"
                />
              </div>
              <div className="w-full rounded-2xl bg-surface-subtle p-3 text-center">
                <p className="text-xs font-semibold text-text-primary">
                  {qrData.supplier_name} ({qrData.supplier_code})
                </p>
                <p className="mt-1 break-all font-mono text-[11px] text-text-muted">
                  {qrData.payload}
                </p>
              </div>
              <div className="flex flex-wrap justify-center gap-2">
                <a
                  href={qrData.png_data_uri}
                  download={`kulakan-qr-${qrData.supplier_code}.png`}
                >
                  <Button variant="primary" size="sm" leftIcon={<Download className="h-4 w-4" />}>
                    Unduh PNG
                  </Button>
                </a>
                <Button
                  variant="outline"
                  size="sm"
                  isLoading={isQrLoading}
                  onClick={() => void handleGenerateQR(true)}
                  leftIcon={<RefreshCw className="h-4 w-4" />}
                >
                  Terbitkan Ulang
                </Button>
                {canRevokeQR ? (
                  <Button
                    variant="danger"
                    size="sm"
                    onClick={() => setConfirmRevokeQrOpen(true)}
                    leftIcon={<ShieldOff className="h-4 w-4" />}
                  >
                    Cabut QR
                  </Button>
                ) : null}
              </div>
            </>
          ) : (
            <EmptyState
              icon={<QrCode className="h-6 w-6" />}
              title="Belum ada QR aktif"
              description="Terbitkan kode QR unik untuk mempercepat identifikasi pemasok ini saat barang masuk."
              action={
                <Button
                  variant="primary"
                  isLoading={isQrLoading}
                  onClick={() => void handleGenerateQR(false)}
                >
                  Terbitkan QR Pemasok
                </Button>
              }
            />
          )}
        </div>
      </Modal>

      <ConfirmationDialog
        open={confirmRevokeQrOpen}
        onClose={() => setConfirmRevokeQrOpen(false)}
        onConfirm={handleRevokeQR}
        title="Cabut Identitas QR Pemasok?"
        description="QR yang sedang dicetak pemasok ini akan segera tidak berlaku hingga diterbitkan ulang."
        confirmLabel="Ya, Cabut QR"
        tone="danger"
        isLoading={isQrLoading}
      />

      {/* Supplier-Product Mapping Drawer */}
      <Drawer
        open={Boolean(mapSupplier)}
        onClose={() => setMapSupplier(null)}
        title={`Produk Pasokan: ${mapSupplier?.name ?? ""}`}
        side="right"
      >
        <div className="mb-4 flex flex-col gap-2">
          <Select
            label="Tambahkan Produk Katalog"
            value={selectedProdId}
            onChange={(e) => setSelectedProdId(e.target.value)}
            placeholder="Pilih produk aktif..."
            options={catalogProducts.map((p) => ({
              value: p.id,
              label: `${p.name} (${p.unit})`,
            }))}
          />
          <Button
            variant="primary"
            size="sm"
            disabled={!selectedProdId}
            isLoading={isMappingBusy}
            onClick={() => void handleAddProductMapping()}
          >
            Tautkan Produk
          </Button>
        </div>

        {mappedProducts.length === 0 ? (
          <EmptyState
            title="Belum ada produk ditautkan"
            description="Tautkan produk agar dapat dipilih saat menerima konsinyasi dari pemasok ini."
          />
        ) : (
          <ul className="flex flex-col gap-2">
            {mappedProducts.map((mp) => (
              <li
                key={mp.id}
                className="flex items-center justify-between gap-2 rounded-2xl border border-border bg-surface-subtle px-3.5 py-2.5"
              >
                <div>
                  <p className="text-sm font-medium">{mp.product_name}</p>
                  <p className="text-xs text-text-muted">
                    {mp.product_category} &middot; {mp.product_unit}
                  </p>
                </div>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => void handleRemoveProductMapping(mp)}
                  className="text-danger hover:bg-danger-soft"
                >
                  <Trash2 className="h-4 w-4" />
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Drawer>

      {/* Link Supplier Account Modal */}
      <Modal
        open={Boolean(accountSupplier)}
        onClose={() => setAccountSupplier(null)}
        title={`Buat Akun Portal — ${accountSupplier?.name ?? ""}`}
        description="Akun ini hanya dapat melihat data penerimaan dan bagi hasil milik pemasok ini sendiri."
        size="sm"
        footer={
          <>
            <Button variant="outline" onClick={() => setAccountSupplier(null)}>
              Batal
            </Button>
            <Button
              variant="primary"
              isLoading={isLinkingAccount}
              disabled={!accEmail.trim() || !accFullName.trim() || accPassword.length < 8}
              onClick={() => void handleLinkAccount()}
            >
              Buat &amp; Tautkan Akun
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3.5">
          <Input
            label="Nama Lengkap"
            required
            value={accFullName}
            onChange={(e) => setAccFullName(e.target.value)}
          />
          <Input
            label="Email Login Pemasok"
            type="email"
            required
            value={accEmail}
            onChange={(e) => setAccEmail(e.target.value)}
          />
          <PasswordInput
            label="Kata Sandi Awal"
            required
            value={accPassword}
            onChange={(e) => setAccPassword(e.target.value)}
            helperText="Minimal 8 karakter dengan kombinasi huruf besar, kecil, angka, dan simbol."
          />
        </div>
      </Modal>
    </div>
  );
}
