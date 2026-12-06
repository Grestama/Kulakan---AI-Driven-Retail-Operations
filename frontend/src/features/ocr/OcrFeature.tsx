"use client";

import * as React from "react";
import {
  AlertTriangle,
  Camera,
  CheckCircle2,
  Eye,
  FileSearch,
  FileText,
  History,
  Receipt,
  RefreshCw,
  Upload,
  XCircle,
} from "lucide-react";
import { financialService, ocrService } from "@/services";
import { useAuth } from "@/features/auth/AuthProvider";
import { hasPermission } from "@/lib/permissions/rbac";
import { formatDateTimeID } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type { ExpenseCategory, ExpensePaymentMethod } from "@/types/financial";
import type {
  OCRDocumentItem,
  OCRDocumentStatus,
  OCRDocumentType,
  OCRExtractionRawResponse,
  OCRProcessingHistoryResponse,
  OCRStructuredExtractionResponse,
} from "@/types/ocr";
import {
  Alert,
  ConfirmationDialog,
  EmptyState,
  ErrorState,
  InlineLoader,
  Modal,
  OperationStatusBanner,
  ScenarioAlert,
  useToast,
} from "@/components/feedback";
import { CurrencyDisplay } from "@/components/shared";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Checkbox,
  DataTable,
  Input,
  PageHeader,
  Select,
  Skeleton,
  StatusBadge,
  Textarea,
  type DataTableColumn,
} from "@/components/ui";

const DOC_TYPE_LABELS: Record<OCRDocumentType, string> = {
  purchase_receipt: "Nota Pembelian Stok",
  supplier_document: "Dokumen Pemasok",
  consignment_handover: "Berita Acara Konsinyasi",
  expense_receipt: "Nota Pengeluaran Operasional",
  unknown: "Deteksi Otomatis",
};

const STATUS_LABELS: Record<OCRDocumentStatus, { label: string; tone: "success" | "warning" | "danger" | "info" | "neutral" }> = {
  uploaded: { label: "Terunggah", tone: "info" },
  validating: { label: "Memvalidasi", tone: "info" },
  processing: { label: "Membaca Nota", tone: "info" },
  extracted: { label: "Terekstrak", tone: "info" },
  needs_review: { label: "Perlu Verifikasi", tone: "warning" },
  approved: { label: "Disetujui", tone: "success" },
  rejected: { label: "Ditolak", tone: "danger" },
  failed: { label: "Gagal Baca", tone: "danger" },
};

const EXPENSE_CATEGORY_OPTIONS: { value: ExpenseCategory; label: string }[] = [
  { value: "packaging", label: "Kemasan & Kantong" },
  { value: "utilities", label: "Listrik / Air / Internet" },
  { value: "supplies", label: "Perlengkapan Toko" },
  { value: "transport", label: "Transportasi & Kirim" },
  { value: "rent", label: "Sewa Tempat" },
  { value: "labor", label: "Tenaga Kerja" },
  { value: "maintenance", label: "Perawatan & Perbaikan" },
  { value: "marketing", label: "Promosi & Pemasaran" },
  { value: "store_purchase", label: "Pembelian Stok Toko" },
  { value: "other", label: "Lain-lain" },
];

const EXPENSE_PAYMENT_OPTIONS: { value: ExpensePaymentMethod; label: string }[] = [
  { value: "cash", label: "Tunai (Kas Toko)" },
  { value: "bank_transfer", label: "Transfer Bank" },
  { value: "qris", label: "QRIS" },
  { value: "e_wallet", label: "E-Wallet" },
  { value: "other", label: "Lainnya" },
];

function getDownstreamBadge(row: OCRDocumentItem): {
  label: string;
  tone: "success" | "info" | "danger" | "neutral";
} {
  if (row.downstream_reference_type === "expense") {
    return { label: "Tercatat di Pengeluaran", tone: "success" };
  }
  if (row.downstream_posting_status === "posted_to_inventory") {
    return { label: "Tercatat di Inventori", tone: "success" };
  }
  if (row.downstream_posting_status === "posted_to_consignment") {
    return { label: "Tercatat di Konsinyasi", tone: "success" };
  }
  if (row.downstream_posting_status === "ready_for_expense_phase11") {
    return { label: "Siap Dicatat ke Pengeluaran", tone: "info" };
  }
  if (row.downstream_posting_status === "posting_failed") {
    return { label: "Gagal Posting", tone: "danger" };
  }
  if (row.downstream_posting_status === "pending_downstream_action") {
    return { label: "Menunggu Tindak Lanjut", tone: "neutral" };
  }
  return { label: "Belum Diposting", tone: "neutral" };
}

const ALLOWED_MIMES = new Set(["image/jpeg", "image/jpg", "image/png", "image/webp"]);

function formatConfidencePercent(raw: string | number | null | undefined): number | null {
  if (raw === null || raw === undefined) return null;
  const num = typeof raw === "number" ? raw : Number(raw);
  if (!Number.isFinite(num) || num < 0) return null;
  const pct = num <= 1 ? num * 100 : num;
  return Math.max(0, Math.min(100, Math.round(pct)));
}

export function OcrFeature() {
  const { user } = useAuth();
  const { pushToast } = useToast();
  const canManageExpenses = hasPermission(user, "expenses:manage");

  const [documents, setDocuments] = React.useState<OCRDocumentItem[]>([]);
  const [statusFilter, setStatusFilter] = React.useState<"" | OCRDocumentStatus>("");
  const [isLoading, setIsLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiClientError | null>(null);

  // Upload state
  const [selectedFile, setSelectedFile] = React.useState<File | null>(null);
  const [localPreviewUrl, setLocalPreviewUrl] = React.useState<string | null>(null);
  const [uploadDocType, setUploadDocType] = React.useState<OCRDocumentType>("expense_receipt");
  const [uploadNotes, setUploadNotes] = React.useState("");
  const [uploadError, setUploadError] = React.useState<"blurry" | "failed" | string | null>(null);
  const [isUploading, setIsUploading] = React.useState(false);

  // Side-by-side Verification Workspace state (DESIGN.md §7.2)
  const [activeExtraction, setActiveExtraction] =
    React.useState<OCRStructuredExtractionResponse | null>(null);
  const [serverImageUrl, setServerImageUrl] = React.useState<string | null>(null);
  const [isOpeningDoc, setIsOpeningDoc] = React.useState(false);

  // Editable correction fields
  const [editDocType, setEditDocType] = React.useState<OCRDocumentType>("expense_receipt");
  const [editDocNumber, setEditDocNumber] = React.useState("");
  const [editTxDate, setEditTxDate] = React.useState("");
  const [editSupplierName, setEditSupplierName] = React.useState("");
  const [editGrandTotal, setEditGrandTotal] = React.useState("");
  const [postToDownstream, setPostToDownstream] = React.useState(false);
  const [confirmDuplicateOverride, setConfirmDuplicateOverride] = React.useState(false);
  const [approvalNote, setApprovalNote] = React.useState("");
  const [isSavingFields, setIsSavingFields] = React.useState(false);
  const [confirmApproveOpen, setConfirmApproveOpen] = React.useState(false);
  const [isApproving, setIsApproving] = React.useState(false);

  // Reject dialog
  const [rejectOpen, setRejectOpen] = React.useState(false);
  const [rejectReason, setRejectReason] = React.useState("");
  const [isRejecting, setIsRejecting] = React.useState(false);

  // Raw OCR output & revision history inspector (Phase 17 wiring to existing backend endpoints)
  const [auditOpen, setAuditOpen] = React.useState(false);
  const [isLoadingAudit, setIsLoadingAudit] = React.useState(false);
  const [rawExtraction, setRawExtraction] = React.useState<OCRExtractionRawResponse | null>(null);
  const [processingHistory, setProcessingHistory] =
    React.useState<OCRProcessingHistoryResponse | null>(null);
  const [auditError, setAuditError] = React.useState<string | null>(null);
  const [reviewingMatchId, setReviewingMatchId] = React.useState<string | null>(null);

  // Cashbook handoff state for approved expense_receipt documents (PRD §20.1 #5)
  const [expenseCategory, setExpenseCategory] = React.useState<ExpenseCategory>("packaging");
  const [expensePaymentMethod, setExpensePaymentMethod] =
    React.useState<ExpensePaymentMethod>("cash");
  const [expenseDescOverride, setExpenseDescOverride] = React.useState("");
  const [isPostingExpense, setIsPostingExpense] = React.useState(false);

  const handleOpenAuditModal = async (documentId: string) => {
    setAuditOpen(true);
    setIsLoadingAudit(true);
    setAuditError(null);
    setRawExtraction(null);
    setProcessingHistory(null);
    try {
      const [rawRes, histRes] = await Promise.all([
        ocrService.getRawExtraction(documentId).catch(() => null),
        ocrService.getProcessingHistory(documentId),
      ]);
      setRawExtraction(rawRes);
      setProcessingHistory(histRes);
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      setAuditError(apiErr?.userMessage ?? "Gagal memuat teks mentah dan riwayat revisi OCR.");
    } finally {
      setIsLoadingAudit(false);
    }
  };

  const handleReviewDuplicate = async (
    matchId: string,
    decision: "confirmed_duplicate" | "confirmed_distinct",
  ) => {
    if (!activeExtraction) return;
    setReviewingMatchId(matchId);
    try {
      await ocrService.reviewDuplicateMatch(activeExtraction.document.id, matchId, {
        decision,
      });
      const refreshed = await ocrService.getExtraction(activeExtraction.document.id);
      setActiveExtraction(refreshed);
      pushToast({
        tone: decision === "confirmed_distinct" ? "success" : "warning",
        title:
          decision === "confirmed_distinct"
            ? "Ditandai sebagai nota berbeda"
            : "Dikonfirmasi sebagai nota duplikat",
        message: "Keputusan peninjauan duplikat telah disimpan ke riwayat audit.",
      });
      await loadDocuments();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menyimpan tinjauan duplikat",
        message: apiErr?.userMessage ?? "Coba kembali beberapa saat lagi.",
      });
    } finally {
      setReviewingMatchId(null);
    }
  };

  const loadDocuments = React.useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const res = await ocrService.listDocuments({
        processing_status: statusFilter || undefined,
        limit: 30,
        offset: 0,
      });
      setDocuments(res.items);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError({
              status: 0,
              code: "UNKNOWN",
              userTitle: "Gagal memuat daftar nota OCR",
              userMessage: "Daftar dokumen belum dapat diambil dari server.",
              nextStep: "Coba muat ulang kembali.",
              isRetryable: true,
            }),
      );
    } finally {
      setIsLoading(false);
    }
  }, [statusFilter]);

  React.useEffect(() => {
    void loadDocuments();
  }, [loadDocuments]);

  React.useEffect(() => {
    return () => {
      if (localPreviewUrl) URL.revokeObjectURL(localPreviewUrl);
    };
  }, [localPreviewUrl]);

  React.useEffect(() => {
    return () => {
      if (serverImageUrl) URL.revokeObjectURL(serverImageUrl);
    };
  }, [serverImageUrl]);

  const handleSelectFile = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    setUploadError(null);
    if (!file) return;
    if (!ALLOWED_MIMES.has(file.type.toLowerCase())) {
      setUploadError("Format file tidak didukung. Gunakan foto nota JPEG, PNG, atau WEBP.");
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      setUploadError("Ukuran file melebihi 10 MB. Kompres atau foto ulang dengan resolusi sedang.");
      return;
    }
    if (localPreviewUrl) URL.revokeObjectURL(localPreviewUrl);
    setSelectedFile(file);
    setLocalPreviewUrl(URL.createObjectURL(file));
  };

  const openVerificationWorkspace = React.useCallback(async (doc: OCRDocumentItem) => {
    setIsOpeningDoc(true);
    try {
      let ext: OCRStructuredExtractionResponse;
      if (doc.processing_status === "uploaded" || doc.processing_status === "failed") {
        ext = await ocrService.processDocument(doc.id, false);
      } else {
        ext = await ocrService.getExtraction(doc.id);
      }
      setActiveExtraction(ext);
      setEditDocType(ext.document.document_type);
      setEditDocNumber(ext.effective_document_number ?? "");
      setEditTxDate(ext.effective_transaction_date ?? "");
      setEditSupplierName(ext.effective_supplier_name ?? "");
      setEditGrandTotal(ext.effective_grand_total ?? "");
      setPostToDownstream(false);
      setConfirmDuplicateOverride(false);
      setApprovalNote("");

      // Fetch authenticated original receipt image securely via Bearer token
      try {
        const blob = await ocrService.getDocumentFileBlob(doc.id);
        const nextUrl =
          typeof URL.createObjectURL === "function" ? URL.createObjectURL(blob) : null;
        setServerImageUrl((prev) => {
          if (prev && typeof URL.revokeObjectURL === "function") URL.revokeObjectURL(prev);
          return nextUrl;
        });
      } catch {
        setServerImageUrl(null);
      }
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal memuat hasil OCR",
        message: apiErr?.userMessage ?? "Coba proses ulang dokumen ini.",
      });
    } finally {
      setIsOpeningDoc(false);
    }
  }, [pushToast]);

  const handleUploadAndProcess = async () => {
    if (!selectedFile) return;
    setIsUploading(true);
    setUploadError(null);
    try {
      const uploaded = await ocrService.uploadDocument(selectedFile, {
        documentType: uploadDocType,
        notes: uploadNotes.trim() || undefined,
        idempotencyKey: `ui-ocr-${Date.now()}`,
      });
      pushToast({
        tone: "info",
        title: "Nota terunggah, menjalankan OCR...",
        message: uploaded.original_filename,
      });
      setSelectedFile(null);
      if (localPreviewUrl) {
        URL.revokeObjectURL(localPreviewUrl);
        setLocalPreviewUrl(null);
      }
      setUploadNotes("");

      try {
        const processed = await ocrService.processDocument(uploaded.id, false);
        setActiveExtraction(processed);
        await openVerificationWorkspace(processed.document);
        pushToast({
          tone: "success",
          title: "Ekstraksi selesai — wajib verifikasi manusia",
          message: "Periksa hasil bacaan berdampingan dengan foto asli sebelum menyetujui.",
        });
      } catch {
        setUploadError("failed");
      }
      await loadDocuments();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      if (apiErr?.code?.toLowerCase().includes("quality") || apiErr?.userMessage.toLowerCase().includes("buram")) {
        setUploadError("blurry");
      } else {
        setUploadError(apiErr?.userMessage ?? "failed");
      }
    } finally {
      setIsUploading(false);
    }
  };

  const handleSaveCorrections = async () => {
    if (!activeExtraction) return;
    setIsSavingFields(true);
    try {
      const updated = await ocrService.updateFields(activeExtraction.document.id, {
        document_type: editDocType,
        document_number: editDocNumber.trim() || null,
        transaction_date: editTxDate.trim() || null,
        supplier_name: editSupplierName.trim() || null,
        grand_total: editGrandTotal.trim() ? Number(editGrandTotal).toFixed(2) : null,
        reason: "Koreksi verifikasi manusia pada antarmuka Periksa Nota",
      });
      setActiveExtraction(updated);
      pushToast({
        tone: "success",
        title: "Koreksi tersimpan",
        message: "Data hasil OCR mentah tetap terjaga sebagai jejak audit; lanjutkan persetujuan bila sudah sesuai.",
      });
      await loadDocuments();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menyimpan koreksi",
        message: apiErr?.userMessage ?? "Periksa format tanggal dan nominal.",
      });
    } finally {
      setIsSavingFields(false);
    }
  };

  const handleApproveDocument = async () => {
    if (!activeExtraction) return;
    setIsApproving(true);
    try {
      const approved = await ocrService.approveDocument(activeExtraction.document.id, {
        document_type: editDocType,
        post_to_downstream: postToDownstream,
        confirm_duplicate_override: confirmDuplicateOverride,
        approval_note: approvalNote.trim() || null,
      });
      pushToast({
        tone: "success",
        title: "Dokumen nota disetujui",
        message:
          approved.document.document_type === "expense_receipt"
            ? "Nota pengeluaran terverifikasi. Anda kini dapat mencatatnya ke Laporan Pengeluaran."
            : postToDownstream
              ? "Nota terverifikasi dan status posting downstream telah diperbarui."
              : "Nota terverifikasi dan siap ditindaklanjuti ke laporan pengeluaran/stok.",
      });
      setConfirmApproveOpen(false);
      setActiveExtraction(approved);
      await loadDocuments();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Persetujuan gagal",
        message: apiErr?.userMessage ?? "Periksa peringatan duplikasi atau data wajib.",
      });
      setConfirmApproveOpen(false);
    } finally {
      setIsApproving(false);
    }
  };

  const handlePostApprovedExpense = async () => {
    if (!activeExtraction) return;
    setIsPostingExpense(true);
    try {
      const createdExpense = await financialService.createExpenseFromOcr(
        activeExtraction.document.id,
        {
          category: expenseCategory,
          payment_method: expensePaymentMethod,
          description: expenseDescOverride.trim() || undefined,
          idempotency_key: `ui-ocr-exp-${activeExtraction.document.id}`,
        },
      );
      pushToast({
        tone: "success",
        title: "Tercatat di Pengeluaran Operasional",
        message: `${createdExpense.expense_number} berhasil masuk ke kas operasional.`,
      });
      setExpenseDescOverride("");
      const refreshed = await ocrService.getExtraction(activeExtraction.document.id);
      setActiveExtraction(refreshed);
      await loadDocuments();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal mencatat pengeluaran dari OCR",
        message: apiErr?.userMessage ?? "Pastikan nota pengeluaran sudah disetujui dan belum pernah dicatat.",
      });
    } finally {
      setIsPostingExpense(false);
    }
  };

  const handleRejectDocument = async () => {
    if (!activeExtraction || rejectReason.trim().length < 3) return;
    setIsRejecting(true);
    try {
      await ocrService.rejectDocument(activeExtraction.document.id, rejectReason.trim());
      pushToast({ tone: "info", title: "Dokumen nota ditolak" });
      setRejectOpen(false);
      setRejectReason("");
      setActiveExtraction(null);
      await loadDocuments();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menolak dokumen",
        message: apiErr?.userMessage ?? "Coba lagi.",
      });
    } finally {
      setIsRejecting(false);
    }
  };

  const docColumns: DataTableColumn<OCRDocumentItem>[] = [
    {
      key: "file",
      header: "Dokumen Nota",
      render: (row) => (
        <div>
          <p className="font-semibold text-text-primary">{row.original_filename}</p>
          <p className="text-xs text-text-muted">
            {DOC_TYPE_LABELS[row.document_type]} &middot; {formatDateTimeID(row.created_at)}
          </p>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status Verifikasi",
      render: (row) => {
        const st = STATUS_LABELS[row.processing_status] ?? {
          label: row.processing_status,
          tone: "neutral" as const,
        };
        return (
          <div className="flex flex-wrap gap-1.5">
            <StatusBadge tone={st.tone} label={st.label} />
            {row.duplicate_status === "suspected" ? (
              <Badge tone="danger">Potensi Duplikat</Badge>
            ) : null}
          </div>
        );
      },
    },
    {
      key: "downstream",
      header: "Status Pencatatan",
      render: (row) => {
        const badge = getDownstreamBadge(row);
        return <Badge tone={badge.tone}>{badge.label}</Badge>;
      },
    },
    {
      key: "actions",
      header: "Tindakan",
      align: "right",
      render: (row) => {
        const needsReview =
          row.processing_status === "needs_review" || row.processing_status === "extracted";
        return (
          <Button
            variant={needsReview ? "primary" : "outline"}
            size="sm"
            isLoading={isOpeningDoc}
            onClick={() => void openVerificationWorkspace(row)}
            leftIcon={<Eye className="h-3.5 w-3.5" />}
          >
            {needsReview ? "Periksa Nota" : "Lihat"}
          </Button>
        );
      },
    },
  ];

  const isReviewable =
    activeExtraction?.document.processing_status === "needs_review" ||
    activeExtraction?.document.processing_status === "extracted";
  const canPostToCashbook =
    Boolean(activeExtraction) &&
    canManageExpenses &&
    activeExtraction?.document.processing_status === "approved" &&
    activeExtraction?.document.document_type === "expense_receipt" &&
    activeExtraction?.document.downstream_reference_type !== "expense";
  const hasDuplicateWarning =
    activeExtraction &&
    (activeExtraction.document.duplicate_status === "suspected" ||
      activeExtraction.duplicate_matches.length > 0);

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Scan Nota (Vision OCR)"
        description="Unggah foto nota fisik, periksa hasil bacaan berdampingan dengan foto asli, koreksi isian ragu, lalu setujui secara eksplisit."
        breadcrumbs={[{ label: "Kulakan" }, { label: "Scan Nota" }]}
      />

      {/* Upload Section (FR-019) */}
      <Card variant="tonal-blue">
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12 lg:items-stretch">
          <div className="flex flex-col justify-between gap-3.5 lg:col-span-7">
            <div>
              <h2 className="text-base font-bold text-text-primary">Unggah atau Foto Nota Fisik</h2>
              <p className="text-xs text-text-secondary">
                Mendukung JPEG, PNG, dan WEBP (maks 10 MB). Dokumen tidak pernah masuk ke keuangan
                resmi sebelum disetujui manusia.
              </p>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Select
                label="Jenis Dokumen"
                value={uploadDocType}
                onChange={(e) => setUploadDocType(e.target.value as OCRDocumentType)}
                options={Object.entries(DOC_TYPE_LABELS).map(([value, label]) => ({
                  value,
                  label,
                }))}
              />
              <Input
                label="Catatan Singkat (Opsional)"
                placeholder="Contoh: Nota pembelian kemasan"
                value={uploadNotes}
                onChange={(e) => setUploadNotes(e.target.value)}
              />
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <label className="inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-full border border-border-strong bg-surface px-4 text-sm font-semibold text-text-primary hover:bg-surface-subtle">
                <Upload className="h-4 w-4 text-primary" />
                <span>Pilih File Foto</span>
                <input
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  className="hidden"
                  onChange={handleSelectFile}
                />
              </label>

              <label className="inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-full bg-secondary px-4 text-sm font-semibold text-secondary-foreground hover:bg-secondary-hover">
                <Camera className="h-4 w-4" />
                <span>Ambil dari Kamera</span>
                <input
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  capture="environment"
                  className="hidden"
                  onChange={handleSelectFile}
                />
              </label>

              {selectedFile ? (
                <Button
                  variant="primary"
                  isLoading={isUploading}
                  loadingText="Mengunggah & membaca nota..."
                  onClick={() => void handleUploadAndProcess()}
                >
                  Proses OCR Sekarang
                </Button>
              ) : null}
            </div>

            {isUploading ? (
              <OperationStatusBanner
                tone="info"
                label="Mengunggah & memproses dokumen nota..."
                description="Foto nota asli sedang dikirim dan dibaca oleh server OCR. Mohon tunggu hingga panel verifikasi terbuka."
              />
            ) : null}

            {uploadError === "blurry" ? (
              <ScenarioAlert scenario="blurry_receipt_image" />
            ) : uploadError === "failed" ? (
              <ScenarioAlert scenario="ocr_failed" />
            ) : uploadError ? (
              <Alert tone="danger" message={uploadError} />
            ) : null}
          </div>

          <div className="flex items-center justify-center rounded-2xl border border-dashed border-primary-border bg-surface p-4 lg:col-span-5">
            {localPreviewUrl ? (
              <div className="text-center">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={localPreviewUrl}
                  alt="Pratinjau foto nota"
                  className="mx-auto max-h-48 rounded-xl object-contain"
                />
                <p className="mt-2 text-xs text-text-secondary">{selectedFile?.name}</p>
              </div>
            ) : (
              <div className="text-center text-xs text-text-muted">
                <FileSearch className="mx-auto mb-2 h-8 w-8 text-primary/60" />
                <p>Pratinjau foto nota akan muncul di sini sebelum dikirim.</p>
              </div>
            )}
          </div>
        </div>
      </Card>

      {/* Side-by-Side Periksa Nota Verification Workspace (DESIGN.md §7.2 & FR-022) */}
      {activeExtraction ? (
        <Card padding="lg" className="border-primary-border">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-border pb-4">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-lg font-bold">
                  Periksa Nota — {activeExtraction.document.original_filename}
                </h2>
                <StatusBadge
                  tone={STATUS_LABELS[activeExtraction.document.processing_status].tone}
                  label={STATUS_LABELS[activeExtraction.document.processing_status].label}
                />
              </div>
              <p className="text-xs text-text-secondary">
                AI mengusulkan hasil bacaan; Anda memeriksa dan menyetujui data final.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() => void handleOpenAuditModal(activeExtraction.document.id)}
                leftIcon={<History className="h-4 w-4" />}
              >
                Teks Mentah &amp; Riwayat
              </Button>
              <Button variant="ghost" size="sm" onClick={() => setActiveExtraction(null)}>
                Tutup Panel
              </Button>
            </div>
          </div>

          {hasDuplicateWarning ? (
            <div className="mb-4 flex flex-col gap-2.5">
              <Alert
                tone="danger"
                title="Peringatan Potensi Nota Duplikat (FR-023)"
                message={`Terdeteksi ${activeExtraction.duplicate_matches.length} dokumen serupa (${activeExtraction.duplicate_matches.map((m) => m.matched_original_filename ?? m.matched_document_id).join(", ")}). Periksa apakah nota ini sudah pernah diunggah sebelumnya.`}
              />
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {activeExtraction.duplicate_matches.map((match) => {
                  const simPct = formatConfidencePercent(match.similarity_score);
                  return (
                    <div
                      key={match.id}
                      className="flex flex-col justify-between gap-2 rounded-2xl border border-danger-border/70 bg-danger-soft/40 p-3 text-xs"
                    >
                      <div>
                        <div className="flex flex-wrap items-center justify-between gap-1.5">
                          <span className="truncate font-semibold text-text-primary">
                            {match.matched_original_filename ?? match.matched_document_id}
                          </span>
                          <Badge
                            tone={
                              match.review_status === "confirmed_distinct"
                                ? "success"
                                : match.review_status === "confirmed_duplicate"
                                  ? "danger"
                                  : "warning"
                            }
                          >
                            {match.review_status === "confirmed_distinct"
                              ? "Berbeda"
                              : match.review_status === "confirmed_duplicate"
                                ? "Duplikat"
                                : simPct !== null
                                  ? `Mirip ${simPct}%`
                                  : "Perlu Tinjau"}
                          </Badge>
                        </div>
                        {match.match_reasons.length > 0 ? (
                          <p className="mt-1 text-[11px] text-text-secondary">
                            Alasan: {match.match_reasons.join(", ")}
                          </p>
                        ) : null}
                      </div>
                      {match.review_status === "suspected" && isReviewable ? (
                        <div className="flex flex-wrap gap-1.5 pt-1">
                          <Button
                            variant="outline"
                            size="sm"
                            isLoading={reviewingMatchId === match.id}
                            onClick={() => void handleReviewDuplicate(match.id, "confirmed_distinct")}
                          >
                            Tandai Beda
                          </Button>
                          <Button
                            variant="danger"
                            size="sm"
                            isLoading={reviewingMatchId === match.id}
                            onClick={() => void handleReviewDuplicate(match.id, "confirmed_duplicate")}
                          >
                            Konfirmasi Duplikat
                          </Button>
                        </div>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            </div>
          ) : null}

          {!activeExtraction.arithmetic_valid && activeExtraction.arithmetic_warnings.length > 0 ? (
            <Alert
              tone="warning"
              title="Selisih Total Item vs Total Nota"
              message={activeExtraction.arithmetic_warnings.join(" • ")}
              className="mb-4"
            />
          ) : null}

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12 lg:items-stretch">
            {/* Left: Original Receipt Photo */}
            <div className="flex flex-col lg:col-span-5">
              <div className="flex flex-1 flex-col rounded-2xl border border-border bg-surface-subtle p-3">
                <p className="mb-2 text-xs font-semibold text-text-secondary">
                  Foto Asli Nota (Tersimpan Privat)
                </p>
                {serverImageUrl ? (
                  <div className="flex flex-1 items-center justify-center rounded-xl bg-white p-2">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={serverImageUrl}
                      alt="Foto asli nota"
                      className="mx-auto max-h-[30rem] w-full rounded-lg object-contain"
                    />
                  </div>
                ) : (
                  <EmptyState
                    title="Gambar pratinjau tidak tersedia"
                    description="File gambar tidak dapat dimuat pada sesi ini."
                    className="flex-1"
                  />
                )}
              </div>
            </div>

            {/* Right: Editable Structured Extraction Fields */}
            <div className="flex flex-col gap-4 lg:col-span-7">
              <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
                <Select
                  label="Jenis Dokumen"
                  disabled={!isReviewable}
                  value={editDocType}
                  onChange={(e) => setEditDocType(e.target.value as OCRDocumentType)}
                  options={Object.entries(DOC_TYPE_LABELS).map(([value, label]) => ({
                    value,
                    label,
                  }))}
                />
                <Input
                  label="Nomor Nota"
                  disabled={!isReviewable}
                  value={editDocNumber}
                  onChange={(e) => setEditDocNumber(e.target.value)}
                  helperText={
                    activeExtraction.extracted_document_number
                      ? `Hasil OCR mentah: ${activeExtraction.extracted_document_number}`
                      : "Tidak terbaca otomatis"
                  }
                />
                <Input
                  label="Tanggal Transaksi"
                  type="date"
                  disabled={!isReviewable}
                  value={editTxDate}
                  onChange={(e) => setEditTxDate(e.target.value)}
                />
                <Input
                  label="Nama Pemasok / Vendor"
                  disabled={!isReviewable}
                  value={editSupplierName}
                  onChange={(e) => setEditSupplierName(e.target.value)}
                  helperText={
                    activeExtraction.extracted_supplier_name
                      ? `Hasil OCR mentah: ${activeExtraction.extracted_supplier_name}`
                      : undefined
                  }
                />
                <Input
                  label="Total Nota (Rp)"
                  type="number"
                  disabled={!isReviewable}
                  value={editGrandTotal}
                  onChange={(e) => setEditGrandTotal(e.target.value)}
                  containerClassName="sm:col-span-2"
                  helperText={
                    activeExtraction.computed_active_items_sum
                      ? `Jumlah rincian item: Rp ${Number(activeExtraction.computed_active_items_sum).toLocaleString("id-ID")}`
                      : undefined
                  }
                />
              </div>

              {/* Overall & per-field OCR confidence indicators (shown only when backend returns real non-null scores) */}
              {(() => {
                const overallPct = formatConfidencePercent(activeExtraction.overall_ocr_confidence);
                const scoredFields = activeExtraction.fields
                  .map((f) => ({
                    field: f,
                    pct: formatConfidencePercent(f.ocr_confidence ?? f.extraction_confidence),
                  }))
                  .filter((item): item is { field: (typeof activeExtraction.fields)[number]; pct: number } => item.pct !== null);

                if (overallPct === null && scoredFields.length === 0) return null;

                return (
                  <div className="rounded-2xl border border-border bg-surface-subtle/70 p-3.5">
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <span className="font-semibold text-text-primary">
                        Indikator Keyakinan Bacaan OCR
                      </span>
                      {overallPct !== null ? (
                        <Badge
                          tone={
                            overallPct >= 80 ? "success" : overallPct >= 60 ? "warning" : "danger"
                          }
                        >
                          Skor keseluruhan: {overallPct}%
                        </Badge>
                      ) : null}
                    </div>
                    {scoredFields.length > 0 ? (
                      <div className="mt-2.5 grid grid-cols-1 gap-2 sm:grid-cols-2">
                        {scoredFields.map(({ field, pct }) => (
                          <div key={field.id} className="text-[11px]">
                            <div className="mb-1 flex items-center justify-between gap-2">
                              <span className="truncate font-medium text-text-secondary">
                                {field.field_name}
                              </span>
                              <span className="font-semibold tabular-nums text-text-primary">
                                {pct}%
                              </span>
                            </div>
                            <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface-hover">
                              <div
                                className={`animate-bar-grow h-full rounded-full ${
                                  pct >= 80
                                    ? "bg-success"
                                    : pct >= 60
                                      ? "bg-warning"
                                      : "bg-danger"
                                }`}
                                style={{ width: `${pct}%` }}
                              />
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : null}
                  </div>
                );
              })()}

              {/* Fields flagged as needing check ("Cek" per DESIGN.md §7.2) */}
              {activeExtraction.fields.some(
                (f) =>
                  f.validation_status === "low_confidence" ||
                  f.validation_status === "unreadable" ||
                  f.validation_status === "ambiguous",
              ) ? (
                <div className="rounded-2xl border border-warning-border bg-warning-soft p-3.5">
                  <p className="flex items-center gap-1.5 text-xs font-bold text-warning">
                    <AlertTriangle className="h-4 w-4" />
                    Isian Perlu Dicek Manual:
                  </p>
                  <ul className="mt-1.5 flex flex-col gap-1 text-xs text-text-primary">
                    {activeExtraction.fields
                      .filter(
                        (f) =>
                          f.validation_status === "low_confidence" ||
                          f.validation_status === "unreadable" ||
                          f.validation_status === "ambiguous",
                      )
                      .map((f) => (
                        <li key={f.id}>
                          <strong>{f.field_name}</strong>: &ldquo;{f.effective_value ?? "-"}&rdquo;{" "}
                          <Badge tone="warning">Cek</Badge>
                        </li>
                      ))}
                  </ul>
                </div>
              ) : null}

              {/* Extracted Line Items */}
              {activeExtraction.line_items.length > 0 ? (
                <div>
                  <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-text-muted">
                    Rincian Item Terbaca ({activeExtraction.line_items.length})
                  </p>
                  <ul className="divide-y divide-border rounded-2xl border border-border">
                    {activeExtraction.line_items.map((line) => (
                      <li
                        key={line.id}
                        className={`flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-sm ${
                          line.validation_status === "low_confidence" || !line.arithmetic_consistent
                            ? "bg-warning-soft/50"
                            : "bg-surface"
                        }`}
                      >
                        <div>
                          <p className="font-medium">
                            {line.effective_product_name ?? line.raw_line_text ?? "Item tidak terbaca"}
                          </p>
                          <p className="text-xs text-text-muted">
                            Qty: {line.effective_quantity ?? "?"} &middot; Harga satuan:{" "}
                            <CurrencyDisplay amount={line.effective_unit_price} />
                          </p>
                        </div>
                        <div className="flex items-center gap-2">
                          {line.validation_status === "low_confidence" || !line.arithmetic_consistent ? (
                            <Badge tone="warning">Cek</Badge>
                          ) : null}
                          <CurrencyDisplay amount={line.effective_line_total} />
                        </div>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {isReviewable ? (
                <div className="flex flex-col gap-3 rounded-2xl bg-surface-subtle p-4">
                  <Checkbox
                    label="Posting ke modul tujuan setelah disetujui (bila siap)"
                    description="Nota pembelian → batch inventori; nota pengeluaran → siap dicatat di Laporan Keuangan."
                    checked={postToDownstream}
                    onChange={(e) => setPostToDownstream(e.target.checked)}
                  />
                  {hasDuplicateWarning ? (
                    <Checkbox
                      label="Saya sudah memeriksa dan mengonfirmasi nota ini bukan duplikat"
                      checked={confirmDuplicateOverride}
                      onChange={(e) => setConfirmDuplicateOverride(e.target.checked)}
                    />
                  ) : null}
                  <Input
                    label="Catatan Persetujuan (Opsional)"
                    value={approvalNote}
                    onChange={(e) => setApprovalNote(e.target.value)}
                  />
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <Button
                      variant="outline"
                      isLoading={isSavingFields}
                      onClick={() => void handleSaveCorrections()}
                    >
                      Simpan Koreksi
                    </Button>
                    <Button
                      variant="primary"
                      onClick={() => setConfirmApproveOpen(true)}
                      leftIcon={<CheckCircle2 className="h-4 w-4" />}
                    >
                      Setujui Hasil Verifikasi
                    </Button>
                    <Button
                      variant="ghost"
                      onClick={() => setRejectOpen(true)}
                      className="ml-auto text-danger hover:bg-danger-soft"
                      leftIcon={<XCircle className="h-4 w-4" />}
                    >
                      Tolak Nota
                    </Button>
                  </div>
                </div>
              ) : canPostToCashbook ? (
                <div className="flex flex-col gap-3 rounded-2xl border border-primary-border bg-primary-soft/60 p-4">
                  <div>
                    <p className="text-sm font-bold text-text-primary">
                      Catat Nota Terverifikasi ke Buku Pengeluaran (Cashbook)
                    </p>
                    <p className="text-xs text-text-secondary">
                      Dokumen pengeluaran ini sudah disetujui manusia. Pilih kategori dan metode
                      pembayaran untuk mencatatnya sebagai pengeluaran operasional resmi.
                    </p>
                  </div>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <Select
                      label="Kategori Pengeluaran"
                      value={expenseCategory}
                      onChange={(e) => setExpenseCategory(e.target.value as ExpenseCategory)}
                      options={EXPENSE_CATEGORY_OPTIONS}
                    />
                    <Select
                      label="Metode Pembayaran"
                      value={expensePaymentMethod}
                      onChange={(e) =>
                        setExpensePaymentMethod(e.target.value as ExpensePaymentMethod)
                      }
                      options={EXPENSE_PAYMENT_OPTIONS}
                    />
                  </div>
                  <Input
                    label="Deskripsi Tambahan (Opsional)"
                    placeholder="Contoh: Pembelian kemasan bakpia dari nota OCR"
                    value={expenseDescOverride}
                    onChange={(e) => setExpenseDescOverride(e.target.value)}
                  />
                  <div>
                    <Button
                      variant="primary"
                      isLoading={isPostingExpense}
                      loadingText="Mencatat pengeluaran..."
                      onClick={() => void handlePostApprovedExpense()}
                      leftIcon={<Receipt className="h-4 w-4" />}
                    >
                      Catat ke Pengeluaran
                    </Button>
                  </div>
                </div>
              ) : activeExtraction.document.downstream_reference_type === "expense" ? (
                <Alert
                  tone="success"
                  title="Sudah Tercatat di Pengeluaran Operasional"
                  message="Nota pengeluaran terverifikasi ini telah masuk ke catatan keuangan resmi dan tidak dapat dicatat ganda."
                />
              ) : null}
            </div>
          </div>
        </Card>
      ) : null}

      {/* Document Queue */}
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle>Riwayat &amp; Antrean Dokumen Nota</CardTitle>
              <CardDescription>
                Dokumen berstatus &ldquo;Perlu Verifikasi&rdquo; membutuhkan pemeriksaan sebelum
                disetujui.
              </CardDescription>
            </div>
            <div className="flex items-center gap-2">
              <Select
                aria-label="Filter status dokumen OCR"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value as "" | OCRDocumentStatus)}
                options={[
                  { value: "", label: "Semua Status" },
                  { value: "extracted", label: "Terekstrak" },
                  { value: "needs_review", label: "Perlu Verifikasi" },
                  { value: "approved", label: "Disetujui" },
                  { value: "rejected", label: "Ditolak" },
                  { value: "failed", label: "Gagal Baca" },
                ]}
                containerClassName="w-44"
              />
              <Button
                variant="ghost"
                size="sm"
                onClick={() => void loadDocuments()}
                leftIcon={<RefreshCw className="h-4 w-4" />}
              >
                Muat Ulang
              </Button>
            </div>
          </div>
        </CardHeader>
        <CardContent>
          {error ? (
            <ErrorState
              title={error.userTitle}
              description={error.userMessage}
              onRetry={() => void loadDocuments()}
            />
          ) : (
            <DataTable
              columns={docColumns}
              data={documents}
              rowKey={(d) => d.id}
              caption="Daftar dokumen nota OCR"
              isLoading={isLoading}
              emptyState={
                <EmptyState
                  title="Belum ada dokumen nota"
                  description="Unggah foto nota pertama di panel atas untuk memulai ekstraksi OCR."
                />
              }
            />
          )}
        </CardContent>
      </Card>

      <ConfirmationDialog
        open={confirmApproveOpen}
        onClose={() => setConfirmApproveOpen(false)}
        onConfirm={handleApproveDocument}
        title="Setujui Hasil Verifikasi Nota?"
        description="Pastikan seluruh angka, tanggal, dan pemasok telah sesuai dengan foto asli nota sebelum menyetujui."
        confirmLabel="Ya, Setujui"
        isLoading={isApproving}
      />

      <Modal
        open={rejectOpen}
        onClose={() => setRejectOpen(false)}
        title="Tolak Dokumen Nota"
        size="sm"
        footer={
          <>
            <Button variant="outline" onClick={() => setRejectOpen(false)}>
              Batal
            </Button>
            <Button
              variant="danger"
              isLoading={isRejecting}
              disabled={rejectReason.trim().length < 3}
              onClick={() => void handleRejectDocument()}
            >
              Tolak Dokumen
            </Button>
          </>
        }
      >
        <Textarea
          label="Alasan Penolakan"
          required
          placeholder="Contoh: Nota duplikat atau gambar terpotong"
          value={rejectReason}
          onChange={(e) => setRejectReason(e.target.value)}
        />
      </Modal>

      <Modal
        open={auditOpen}
        onClose={() => setAuditOpen(false)}
        title="Teks Mentah OCR & Riwayat Revisi"
        description={activeExtraction?.document.original_filename}
        size="lg"
        footer={
          <Button variant="outline" onClick={() => setAuditOpen(false)}>
            Tutup
          </Button>
        }
      >
        {isLoadingAudit ? (
          <div className="flex flex-col items-center gap-4 py-6">
            <InlineLoader label="Memuat teks mentah & riwayat audit..." />
            <div className="w-full space-y-2.5">
              <Skeleton className="h-28 w-full rounded-2xl" />
              <Skeleton className="h-14 w-full rounded-2xl" />
              <Skeleton className="h-14 w-full rounded-2xl" />
            </div>
          </div>
        ) : auditError ? (
          <Alert tone="danger" title="Gagal memuat riwayat OCR" message={auditError} />
        ) : (
          <div className="flex flex-col gap-5">
            <div>
              <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-text-muted">
                <FileText className="h-3.5 w-3.5" aria-hidden="true" />
                Teks Mentah Hasil Pembacaan
                {rawExtraction?.ocr_provider ? (
                  <Badge tone="neutral">{rawExtraction.ocr_provider}</Badge>
                ) : null}
              </p>
              {rawExtraction?.raw_extracted_text ? (
                <pre className="max-h-56 overflow-auto whitespace-pre-wrap rounded-2xl border border-border bg-surface-subtle p-3.5 font-mono text-xs leading-relaxed text-text-primary">
                  {rawExtraction.raw_extracted_text}
                </pre>
              ) : (
                <p className="rounded-2xl border border-dashed border-border bg-surface-subtle/60 px-4 py-3 text-xs text-text-muted">
                  Teks mentah belum tersedia untuk dokumen ini.
                </p>
              )}
            </div>

            <div>
              <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-text-muted">
                <History className="h-3.5 w-3.5" aria-hidden="true" />
                Riwayat Revisi &amp; Perubahan Status (
                {processingHistory?.revisions.length ?? 0})
              </p>
              {!processingHistory || processingHistory.revisions.length === 0 ? (
                <p className="rounded-2xl border border-dashed border-border bg-surface-subtle/60 px-4 py-3 text-xs text-text-muted">
                  Belum ada catatan revisi untuk dokumen ini.
                </p>
              ) : (
                <ul className="flex max-h-60 flex-col gap-2 overflow-auto pr-1">
                  {processingHistory.revisions.map((rev) => (
                    <li
                      key={rev.id}
                      className="rounded-2xl border border-border bg-surface p-3 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold text-text-primary">
                          {rev.action.replace(/_/g, " ")}
                        </span>
                        <span className="tabular-nums text-[11px] text-text-muted">
                          {formatDateTimeID(rev.created_at)}
                        </span>
                      </div>
                      {rev.previous_status || rev.new_status ? (
                        <p className="mt-1 text-text-secondary">
                          Status: <span className="font-mono">{rev.previous_status ?? "-"}</span>{" "}
                          &rarr; <span className="font-mono font-semibold">{rev.new_status ?? "-"}</span>
                        </p>
                      ) : null}
                      {rev.reason ? (
                        <p className="mt-1 text-text-secondary">Catatan: {rev.reason}</p>
                      ) : null}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
