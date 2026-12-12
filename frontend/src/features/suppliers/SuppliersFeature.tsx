"use client";

import * as React from "react";
import {
  CheckCircle2,
  ClipboardCopy,
  Download,
  Edit3,
  ExternalLink,
  KeyRound,
  Link2,
  MessageCircle,
  MessageSquare,
  Plus,
  QrCode,
  RefreshCw,
  ShieldOff,
  SlidersHorizontal,
  Trash2,
  UserPlus,
} from "lucide-react";
import { productService, supplierService, whatsappOpsService } from "@/services";
import { useAuth } from "@/features/auth/AuthProvider";
import { hasPermission } from "@/lib/permissions/rbac";
import { formatDateTimeID } from "@/lib/utils/format";
import {
  buildWhatsAppWebUrl,
  formatTodayShortID,
  normalizeWhatsAppPhone,
  renderWhatsAppTemplate,
} from "@/lib/utils/whatsapp";
import { ApiClientError } from "@/types/api";
import type { ProductItem } from "@/types/product";
import type { ActivationInvitationItem } from "@/types/shipment";
import type {
  CooperationStatus,
  StorePartnerTokenResponse,
  SupplierItem,
  SupplierProductItem,
  SupplierQRResponse,
} from "@/types/supplier";
import type { SupplierWhatsAppTemplatesResponse } from "@/types/whatsappOps";
import { SupplierWhatsAppSendModal } from "@/features/suppliers/SupplierWhatsAppSendModal";
import { SupplierWhatsAppTemplatesEditor } from "@/features/suppliers/SupplierWhatsAppTemplatesEditor";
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
  const [whatsappPhone, setWhatsappPhone] = React.useState("");
  const [whatsappPhoneConfirm, setWhatsappPhoneConfirm] = React.useState("");
  const [email, setEmail] = React.useState("");
  const [address, setAddress] = React.useState("");
  const [coopStatus, setCoopStatus] = React.useState<CooperationStatus>("active");
  const [isSaving, setIsSaving] = React.useState(false);

  // Store-customizable WhatsApp Web chat templates
  const [waTemplates, setWaTemplates] = React.useState<SupplierWhatsAppTemplatesResponse | null>(
    null,
  );
  const [waTemplatesOpen, setWaTemplatesOpen] = React.useState(false);

  // Store 6-character UMKM Partner Token (optional supplier self-join)
  const [partnerToken, setPartnerToken] = React.useState<StorePartnerTokenResponse | null>(null);
  const [isRefreshingToken, setIsRefreshingToken] = React.useState(false);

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

  // Phase 15 Activation Invitation Modal
  const [inviteSupplier, setInviteSupplier] = React.useState<SupplierItem | null>(null);
  const [invitations, setInvitations] = React.useState<ActivationInvitationItem[]>([]);
  const [latestCreatedInvite, setLatestCreatedInvite] =
    React.useState<ActivationInvitationItem | null>(null);
  const [inviteEmail, setInviteEmail] = React.useState("");
  const [inviteHours, setInviteHours] = React.useState("72");
  const [isInviteBusy, setIsInviteBusy] = React.useState(false);

  // WhatsApp Web Confirmation & Quick Send Modal
  const [waSupplier, setWaSupplier] = React.useState<SupplierItem | null>(null);

  React.useEffect(() => {
    let mounted = true;
    whatsappOpsService
      .getSupplierTemplates()
      .then((res) => {
        if (mounted) setWaTemplates(res);
      })
      .catch(() => {
        // Optional progressive enhancement; fallback template used in modal
      });
    if (typeof supplierService.getStorePartnerToken === "function") {
      supplierService
        .getStorePartnerToken()
        .then((res) => {
          if (mounted) setPartnerToken(res);
        })
        .catch(() => {});
    }
    return () => {
      mounted = false;
    };
  }, []);

  const handleRefreshPartnerToken = async () => {
    setIsRefreshingToken(true);
    try {
      const updated = await supplierService.refreshStorePartnerToken();
      setPartnerToken(updated);
      pushToast({
        tone: "success",
        title: `Token baru: ${updated.partner_token}`,
        message: "Token lama tidak lagi berlaku.",
      });
    } catch {
      pushToast({ tone: "danger", title: "Gagal memperbarui token mitra" });
    } finally {
      setIsRefreshingToken(false);
    }
  };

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
    setWhatsappPhone("");
    setWhatsappPhoneConfirm("");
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
    const existingWa = s.whatsapp_phone_e164 ?? s.phone ?? "";
    setWhatsappPhone(existingWa);
    setWhatsappPhoneConfirm(s.whatsapp_phone_verified && s.whatsapp_phone_e164 ? existingWa : "");
    setEmail(s.email ?? "");
    setAddress(s.address ?? "");
    setCoopStatus(s.cooperation_status);
    setFormOpen(true);
  };

  const normalizedFormWa = React.useMemo(
    () => normalizeWhatsAppPhone(whatsappPhone),
    [whatsappPhone],
  );
  const normalizedFormWaConfirm = React.useMemo(
    () => normalizeWhatsAppPhone(whatsappPhoneConfirm),
    [whatsappPhoneConfirm],
  );
  const hasTypedWa = Boolean(whatsappPhone.trim());
  const waFormMatches = Boolean(
    normalizedFormWa &&
      normalizedFormWaConfirm &&
      normalizedFormWa.e164 === normalizedFormWaConfirm.e164,
  );
  const canSubmitSupplierForm = Boolean(
    code.trim() && name.trim() && (!hasTypedWa || waFormMatches),
  );

  const testFormWaUrl = React.useMemo(() => {
    if (!normalizedFormWa) return null;
    const confirmTpl =
      waTemplates?.items.find((i) => i.key === "wa_web_supplier_confirm")?.body ??
      "Halo {nama_pemasok}, ini {nama_toko}. Nomor WhatsApp ini terdaftar untuk koordinasi pasokan ({kode_pemasok}). Mohon konfirmasi jika sudah sesuai.";
    const msg = renderWhatsAppTemplate(confirmTpl, {
      "{nama_pemasok}": name.trim() || "Mitra Pemasok",
      "{kode_pemasok}": code.trim().toUpperCase() || "-",
      "{nama_toko}": waTemplates?.store_name ?? "Toko Kami",
      "{tanggal}": formatTodayShortID(),
      "{detail}": "-",
      "{link}": "-",
    });
    return buildWhatsAppWebUrl(normalizedFormWa.e164, msg);
  }, [normalizedFormWa, waTemplates, name, code]);

  const handleSaveSupplier = async () => {
    if (!canSubmitSupplierForm) return;
    setIsSaving(true);
    try {
      const payload = {
        supplier_code: code.trim(),
        name: name.trim(),
        contact_person: contactPerson.trim() || null,
        phone: phone.trim() || normalizedFormWa?.e164 || null,
        whatsapp_phone: normalizedFormWa?.e164 ?? null,
        confirm_whatsapp_phone: waFormMatches,
        email: email.trim() || null,
        address: address.trim() || null,
        cooperation_status: coopStatus,
      };
      if (editing) {
        await supplierService.updateSupplier(editing.id, payload);
        pushToast({
          tone: "success",
          title: waFormMatches
            ? "Data pemasok & nomor WhatsApp terkonfirmasi"
            : "Data pemasok diperbarui",
        });
      } else {
        await supplierService.createSupplier(payload);
        pushToast({
          tone: "success",
          title: waFormMatches
            ? "Pemasok terdaftar & WhatsApp siap terhubung"
            : "Mitra pemasok terdaftar",
        });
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

  const openActivationModal = async (supplier: SupplierItem) => {
    setInviteSupplier(supplier);
    setLatestCreatedInvite(null);
    setInviteEmail(supplier.email ?? "");
    setInviteHours("72");
    setIsInviteBusy(true);
    try {
      const res = await supplierService.listActivationInvitations(supplier.id);
      setInvitations(res.items);
    } catch {
      setInvitations([]);
    } finally {
      setIsInviteBusy(false);
    }
  };

  const handleCreateActivationInvite = async () => {
    if (!inviteSupplier) return;
    setIsInviteBusy(true);
    try {
      const created = await supplierService.createActivationInvitation(inviteSupplier.id, {
        invited_email: inviteEmail.trim() || null,
        invited_whatsapp_phone: inviteSupplier.whatsapp_phone_e164 || null,
        expires_in_hours: Math.max(1, parseInt(inviteHours, 10) || 72),
      });
      setLatestCreatedInvite(created);
      const listRes = await supplierService.listActivationInvitations(inviteSupplier.id);
      setInvitations(listRes.items);
      pushToast({
        tone: "success",
        title: "QR Aktivasi Undangan Dibuat",
        message: "Bagikan QR atau tautan sekali pakai ini ke mitra untuk aktivasi Google.",
      });
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal Membuat Undangan Aktivasi",
        message: apiErr?.userMessage ?? "Pastikan mitra belum terhubung akun dan berstatus aktif.",
      });
    } finally {
      setIsInviteBusy(false);
    }
  };

  const handleRevokeInvite = async (invitationId: string) => {
    if (!inviteSupplier) return;
    setIsInviteBusy(true);
    try {
      await supplierService.revokeActivationInvitation(inviteSupplier.id, invitationId);
      const listRes = await supplierService.listActivationInvitations(inviteSupplier.id);
      setInvitations(listRes.items);
      if (latestCreatedInvite?.id === invitationId) {
        setLatestCreatedInvite(null);
      }
      pushToast({ tone: "info", title: "Undangan Aktivasi Dicabut" });
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal Mencabut Undangan",
        message: apiErr?.userMessage ?? "Coba kembali.",
      });
    } finally {
      setIsInviteBusy(false);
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
      header: "Akun & WhatsApp",
      render: (row) => (
        <div className="flex flex-col items-start gap-1">
          <Badge tone={row.user_id ? "info" : "neutral"}>
            {row.user_id ? "Akun Terhubung" : "Belum Aktivasi"}
          </Badge>
          {row.whatsapp_phone_e164 ? (
            <span className="font-mono text-[11px] text-text-muted">
              {row.whatsapp_phone_e164} ·{" "}
              <strong className={row.whatsapp_phone_verified ? "text-success" : "text-warning"}>
                {row.whatsapp_phone_verified ? "WA Verified" : "Belum Verifikasi"}
              </strong>
            </span>
          ) : (
            <span className="text-[11px] text-text-muted">WA belum diset</span>
          )}
        </div>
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
              {canManageUsers && !row.user_id ? (
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => void openActivationModal(row)}
                  leftIcon={<KeyRound className="h-3.5 w-3.5" />}
                >
                  Undangan
                </Button>
              ) : null}
              <Button
                variant={row.whatsapp_phone_verified ? "secondary" : "ghost"}
                size="sm"
                onClick={() => setWaSupplier(row)}
                leftIcon={
                  row.whatsapp_phone_verified ? (
                    <MessageCircle className="h-3.5 w-3.5 text-success" />
                  ) : (
                    <MessageSquare className="h-3.5 w-3.5" />
                  )
                }
              >
                WA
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
        description="Data pemasok, daftar barang pasokan, QR identitas, dan undangan portal."
        breadcrumbs={[{ label: "Kulakan" }, { label: "Mitra Pemasok" }]}
        actions={
          canManage ? (
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() => setWaTemplatesOpen(true)}
                leftIcon={<SlidersHorizontal className="h-4 w-4" />}
              >
                Format Chat WA
              </Button>
              <Button
                variant="primary"
                size="sm"
                onClick={openCreate}
                leftIcon={<Plus className="h-4 w-4" />}
              >
                Tambah Pemasok
              </Button>
            </div>
          ) : undefined
        }
      />

      {partnerToken ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-border bg-surface px-4 py-3 shadow-xs">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-text-secondary">
              <KeyRound className="h-4 w-4 text-primary" />
              Token Mitra UMKM
            </span>
            <span className="rounded-xl border border-primary-border bg-primary-soft px-3 py-1 font-mono text-sm font-extrabold tracking-[0.22em] text-primary">
              {partnerToken.partner_token}
            </span>
            <Badge tone="neutral" size="sm">
              Opsional Supplier
            </Badge>
          </div>
          <div className="flex items-center gap-1.5">
            <Button
              type="button"
              variant="outline"
              size="sm"
              leftIcon={<ClipboardCopy className="h-3.5 w-3.5" />}
              onClick={() => {
                void navigator.clipboard?.writeText(partnerToken.partner_token);
                pushToast({ tone: "success", title: "Token disalin" });
              }}
            >
              Salin
            </Button>
            {canManage ? (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                isLoading={isRefreshingToken}
                leftIcon={<RefreshCw className="h-3.5 w-3.5" />}
                onClick={() => void handleRefreshPartnerToken()}
              >
                Refresh
              </Button>
            ) : null}
          </div>
        </div>
      ) : null}

      <FilterBar
        collapsibleOnMobile
        mobileLabel="Cari &amp; Saring Pemasok"
        stickyLabel="Cari &amp; Filter Pemasok"
        activeCount={(search ? 1 : 0) + (statusFilter ? 1 : 0)}
      >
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
              disabled={!canSubmitSupplierForm}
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
              label="Email (Opsional)"
              type="email"
              placeholder="mitra@email.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>

          <div className="flex flex-col gap-2.5 rounded-2xl border border-border bg-surface-subtle p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-semibold text-text-primary">
                Nomor &amp; Konfirmasi WhatsApp
              </span>
              {testFormWaUrl && waFormMatches ? (
                <a
                  href={testFormWaUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 rounded-full bg-success-soft px-2.5 py-0.5 text-[11px] font-semibold text-success hover:underline"
                >
                  Tes WhatsApp Web
                  <ExternalLink className="h-3 w-3" />
                </a>
              ) : null}
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Input
                label="Nomor WhatsApp"
                placeholder="0812xxxxxxxx / +628..."
                value={whatsappPhone}
                onChange={(e) => setWhatsappPhone(e.target.value)}
              />
              <Input
                label="Konfirmasi Ulang Nomor"
                placeholder="Ketik ulang nomor"
                value={whatsappPhoneConfirm}
                onChange={(e) => setWhatsappPhoneConfirm(e.target.value)}
              />
            </div>
            {hasTypedWa ? (
              <div className="text-xs">
                {!normalizedFormWa ? (
                  <span className="text-danger">Format tidak valid (gunakan 08... atau +628...)</span>
                ) : !whatsappPhoneConfirm.trim() ? (
                  <span className="text-text-muted">
                    Ketik ulang nomor untuk menghubungkan{" "}
                    <span className="font-mono">{normalizedFormWa.e164}</span>
                  </span>
                ) : waFormMatches ? (
                  <span className="inline-flex items-center gap-1 font-medium text-success">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Nomor cocok &amp; siap terhubung ·{" "}
                    <span className="font-mono">{normalizedFormWa.e164}</span>
                  </span>
                ) : (
                  <span className="text-danger">Nomor konfirmasi belum sama</span>
                )}
              </div>
            ) : null}
          </div>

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
                  leftIcon={<Link2 className="h-4 w-4" />}
                  onClick={() => {
                    const url = `${window.location.origin}/supplier-portal/qr?code=${encodeURIComponent(qrData.payload)}`;
                    void navigator.clipboard
                      .writeText(url)
                      .then(() => {
                        pushToast({
                          tone: "success",
                          title: "Tautan Portal QR disalin",
                          message:
                            "Pemasok tetap perlu login untuk memverifikasi kepemilikan QR sebelum melihat data.",
                        });
                      })
                      .catch(() => {
                        pushToast({
                          tone: "warning",
                          title: "Gagal menyalin otomatis",
                          message: "Salin kode KULAKAN:SUPPLIER:V1:... di atas secara manual.",
                        });
                      });
                  }}
                >
                  Salin Tautan Portal QR
                </Button>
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

      {/* Phase 15: Supplier Activation Invitation Modal */}
      <Modal
        open={Boolean(inviteSupplier)}
        onClose={() => setInviteSupplier(null)}
        title={`QR & Tautan Aktivasi — ${inviteSupplier?.name ?? ""}`}
        description="QR Aktivasi (KULAKAN:ACTIVATE:V1:...) berlaku satu kali, memiliki batas waktu, dan dapat dicabut. Berbeda dari QR Identitas Pemasok."
        size="lg"
      >
        <div className="flex flex-col gap-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <Input
              label="Batasi Email Google (Disarankan)"
              type="email"
              placeholder="mitra@gmail.com"
              value={inviteEmail}
              onChange={(e) => setInviteEmail(e.target.value)}
              containerClassName="sm:col-span-2"
            />
            <Input
              label="Masa Berlaku (Jam)"
              type="number"
              min={1}
              max={720}
              value={inviteHours}
              onChange={(e) => setInviteHours(e.target.value)}
            />
          </div>

          <Button
            type="button"
            variant="primary"
            isLoading={isInviteBusy}
            leftIcon={<KeyRound className="h-4 w-4" />}
            onClick={() => void handleCreateActivationInvite()}
          >
            Terbitkan QR &amp; Tautan Aktivasi Baru
          </Button>

          {latestCreatedInvite?.activation_payload ? (
            <div className="flex flex-col items-center gap-3 rounded-2xl border border-primary-border bg-primary-soft/30 p-4 text-xs">
              <p className="font-semibold text-text-primary">
                Undangan Sekali Pakai Terbit (Salin sekarang — tidak ditampilkan lagi setelah modal ditutup)
              </p>
              {latestCreatedInvite.svg_image ? (
                <div
                  className="rounded-xl border border-border bg-white p-2.5"
                  dangerouslySetInnerHTML={{ __html: latestCreatedInvite.svg_image }}
                />
              ) : null}
              <p className="w-full break-all rounded-lg border border-border bg-surface px-2.5 py-1.5 font-mono text-[10px]">
                {latestCreatedInvite.activation_url ?? latestCreatedInvite.activation_payload}
              </p>
              <div className="flex flex-wrap justify-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  leftIcon={<ClipboardCopy className="h-3.5 w-3.5" />}
                  onClick={() => {
                    const target =
                      latestCreatedInvite.activation_url ??
                      latestCreatedInvite.activation_payload ??
                      "";
                    void navigator.clipboard?.writeText(target);
                    pushToast({ tone: "success", title: "Tautan aktivasi disalin" });
                  }}
                >
                  Salin Tautan
                </Button>
                {(() => {
                  const targetLink =
                    latestCreatedInvite.activation_url ??
                    latestCreatedInvite.activation_payload ??
                    "";
                  const tplBody =
                    waTemplates?.items.find((i) => i.key === "wa_web_supplier_activation")?.body ??
                    "Halo {nama_pemasok}, silakan aktifkan Portal Pemasok {nama_toko} melalui tautan berikut: {link} (Kode: {kode_pemasok}).";
                  const rendered = renderWhatsAppTemplate(tplBody, {
                    "{nama_pemasok}": inviteSupplier?.name ?? "-",
                    "{kode_pemasok}": inviteSupplier?.supplier_code ?? "-",
                    "{nama_toko}": waTemplates?.store_name ?? "Toko Kami",
                    "{tanggal}": formatTodayShortID(),
                    "{detail}": "-",
                    "{link}": targetLink,
                  });
                  const waInviteUrl = buildWhatsAppWebUrl(
                    inviteSupplier?.whatsapp_phone_e164 ?? inviteSupplier?.phone,
                    rendered,
                  );
                  return waInviteUrl ? (
                    <a href={waInviteUrl} target="_blank" rel="noopener noreferrer">
                      <Button
                        type="button"
                        variant="primary"
                        size="sm"
                        leftIcon={<MessageCircle className="h-3.5 w-3.5" />}
                        rightIcon={<ExternalLink className="h-3.5 w-3.5" />}
                      >
                        Kirim via WhatsApp
                      </Button>
                    </a>
                  ) : null;
                })()}
              </div>
            </div>
          ) : null}

          <div className="flex flex-col gap-2">
            <p className="text-xs font-semibold text-text-primary">
              Riwayat Undangan ({invitations.length})
            </p>
            {invitations.length === 0 ? (
              <p className="text-xs text-text-muted">Belum ada undangan aktivasi yang dibuat.</p>
            ) : (
              invitations.map((inv) => (
                <div
                  key={inv.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-surface-subtle px-3 py-2 text-xs"
                >
                  <div>
                    <span className="font-mono font-semibold text-text-primary">
                      {inv.token_preview}
                    </span>
                    <span className="ml-2 text-text-muted">
                      ({inv.status}) · Berlaku s/d {formatDateTimeID(inv.expires_at)}
                    </span>
                    {inv.invited_email ? (
                      <p className="text-[11px] text-text-muted">Email: {inv.invited_email}</p>
                    ) : null}
                  </div>
                  {inv.status === "pending" ? (
                    <Button
                      type="button"
                      variant="danger"
                      size="sm"
                      disabled={isInviteBusy}
                      onClick={() => void handleRevokeInvite(inv.id)}
                    >
                      Cabut
                    </Button>
                  ) : null}
                </div>
              ))
            )}
          </div>
        </div>
      </Modal>

      {/* Direct WhatsApp Web Confirmation & Phone Verification Modal */}
      <SupplierWhatsAppSendModal
        supplier={waSupplier}
        templates={waTemplates}
        canManagePhone={canManage}
        onClose={() => setWaSupplier(null)}
        onPhoneConfirmed={() => void loadSuppliers()}
      />

      {/* Store-Customizable WhatsApp Chat Format Modal */}
      <Modal
        open={waTemplatesOpen}
        onClose={() => setWaTemplatesOpen(false)}
        title="Format Chat WhatsApp Pemasok"
        size="lg"
      >
        <SupplierWhatsAppTemplatesEditor
          initialData={waTemplates}
          readOnly={!canManage}
          onUpdated={(updated) => setWaTemplates(updated)}
        />
      </Modal>
    </div>
  );
}
