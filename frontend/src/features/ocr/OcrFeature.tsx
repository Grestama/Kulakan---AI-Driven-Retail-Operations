"use client";

import * as React from "react";
import Link from "next/link";
import {
  Camera,
  CheckCircle2,
  Eye,
  FileSearch,
  FileText,
  History,
  PenLine,
  Plus,
  Receipt,
  RefreshCw,
  Trash2,
  Upload,
  XCircle,
} from "lucide-react";
import {
  financialService,
  ocrService,
  productService,
  purchaseService,
  supplierService,
  systemService,
} from "@/services";
import { useAuth } from "@/features/auth/AuthProvider";
import { hasPermission } from "@/lib/permissions/rbac";
import { resolveOcrOperationalStatus } from "@/lib/config/moduleStatus";
import { formatDateTimeID } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type { ExpenseCategory, ExpensePaymentMethod } from "@/types/financial";
import type { ExpirationStatus } from "@/types/inventory";
import type {
  OCRDocumentItem,
  OCRDocumentStatus,
  OCRDocumentType,
  OCRExtractionRawResponse,
  OCRFailureCategory,
  OCRFieldCorrectionItem,
  OCRProcessingHistoryResponse,
  OCRQualityAnalyticsResponse,
  OCRStructuredExtractionResponse,
} from "@/types/ocr";
import type { ProductItem } from "@/types/product";
import type { PurchaseLotSplitInput, PurchaseRecord } from "@/types/purchase";
import type { SupplierItem } from "@/types/supplier";
import type { SystemCapabilitiesResponse } from "@/types/system";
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
import { CurrencyDisplay, FeatureStatusBadge } from "@/components/shared";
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
  Tabs,
  Textarea,
  type DataTableColumn,
} from "@/components/ui";
import { ManualPurchaseModal } from "@/features/ocr/ManualPurchaseModal";
import {
  buildEditableLinesFromExtraction,
  buildLineItemCorrectionsPayload,
  computeEditableItemsSum,
  PurchaseLineItemsEditor,
  validateEditablePurchaseLines,
  type EditablePurchaseLine,
} from "@/features/ocr/PurchaseLineItemsEditor";
import {
  FAILURE_CATEGORY_OPTIONS,
  ReviewQualitySummary,
} from "@/features/ocr/ReviewQualitySummary";

const DOC_TYPE_LABELS: Record<OCRDocumentType, string> = {
  purchase_receipt: "Nota Pembelian Stok",
  supplier_document: "Dokumen Pemasok",
  consignment_handover: "Berita Acara Konsinyasi",
  expense_receipt: "Nota Pengeluaran Operasional",
  unknown: "Deteksi Otomatis",
};

const STATUS_LABELS: Record<
  OCRDocumentStatus,
  { label: string; tone: "success" | "warning" | "danger" | "info" | "neutral" }
> = {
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
  tone: "success" | "info" | "danger" | "neutral" | "warning";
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
  if (row.downstream_reference_type === "purchase") {
    return { label: "Tersimpan Pembelian (Belum Stok)", tone: "info" };
  }
  if (row.downstream_posting_status === "ready_for_expense_phase11") {
    return { label: "Siap Dicatat ke Pengeluaran", tone: "info" };
  }
  if (row.downstream_posting_status === "posting_failed") {
    return { label: "Gagal Posting", tone: "danger" };
  }
  if (row.processing_status === "approved") {
    return { label: "Disetujui — Belum Masuk Stok", tone: "warning" };
  }
  if (row.downstream_posting_status === "pending_downstream_action") {
    return { label: "Menunggu Tindak Lanjut", tone: "neutral" };
  }
  return { label: "Belum Diposting", tone: "neutral" };
}

function formatConfidencePercent(value: number | null | undefined): number | null {
  if (value === null || value === undefined || Number.isNaN(value)) return null;
  const pct = value <= 1 ? value * 100 : value;
  return Math.max(0, Math.min(100, Math.round(pct)));
}

const ALLOWED_MIMES = new Set(["image/jpeg", "image/jpg", "image/png", "image/webp"]);

export function OcrFeature() {
  const { user } = useAuth();
  const { pushToast } = useToast();
  const canManageExpenses = hasPermission(user, "expenses:manage");
  const canCreateProduct = hasPermission(user, "products:manage");
  const canApprovePurchase = hasPermission(user, "purchases:approve");

  const mountedRef = React.useRef(true);
  const workspaceSeqRef = React.useRef(0);
  const fileInputRef = React.useRef<HTMLInputElement | null>(null);
  const cameraInputRef = React.useRef<HTMLInputElement | null>(null);

  React.useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const [activeTab, setActiveTab] = React.useState<"ocr" | "purchases" | "analytics">("ocr");
  const [mobileStep, setMobileStep] = React.useState<"photo" | "form">("form");
  const [qualityAnalytics, setQualityAnalytics] =
    React.useState<OCRQualityAnalyticsResponse | null>(null);
  const [isLoadingAnalytics, setIsLoadingAnalytics] = React.useState(false);

  const [documents, setDocuments] = React.useState<OCRDocumentItem[]>([]);
  const [statusFilter, setStatusFilter] = React.useState<"" | OCRDocumentStatus>("");
  const [isLoading, setIsLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiClientError | null>(null);

  // Catalog & Purchases supporting state (non-blocking)
  const [products, setProducts] = React.useState<ProductItem[]>([]);
  const [suppliers, setSuppliers] = React.useState<SupplierItem[]>([]);
  const [purchases, setPurchases] = React.useState<PurchaseRecord[] | null>(null);
  const [isLoadingPurchases, setIsLoadingPurchases] = React.useState(false);
  const [manualPurchaseOpen, setManualPurchaseOpen] = React.useState(false);
  const [postingPurchaseId, setPostingPurchaseId] = React.useState<string | null>(null);

  // Capture / Upload state (Nota Pintar defaults to purchase_receipt)
  const [selectedFile, setSelectedFile] = React.useState<File | null>(null);
  const [localPreviewUrl, setLocalPreviewUrl] = React.useState<string | null>(null);
  const [uploadDocType, setUploadDocType] = React.useState<OCRDocumentType>("purchase_receipt");
  const [uploadNotes, setUploadNotes] = React.useState("");
  const [uploadError, setUploadError] = React.useState<"blurry" | "failed" | string | null>(null);
  const [lastUploadedDoc, setLastUploadedDoc] = React.useState<OCRDocumentItem | null>(null);
  const [isUploading, setIsUploading] = React.useState(false);
  const [uploadStageLabel, setUploadStageLabel] = React.useState("");
  const [capabilities, setCapabilities] = React.useState<SystemCapabilitiesResponse | null>(null);

  // Side-by-side Verification Workspace state (DESIGN.md §7.2)
  const [activeExtraction, setActiveExtraction] =
    React.useState<OCRStructuredExtractionResponse | null>(null);
  const [serverImageUrl, setServerImageUrl] = React.useState<string | null>(null);
  const [isOpeningDoc, setIsOpeningDoc] = React.useState(false);
  const [isReprocessing, setIsReprocessing] = React.useState(false);

  // Editable header + line item correction fields
  const [editDocType, setEditDocType] = React.useState<OCRDocumentType>("purchase_receipt");
  const [editDocNumber, setEditDocNumber] = React.useState("");
  const [editTxDate, setEditTxDate] = React.useState("");
  const [editSupplierName, setEditSupplierName] = React.useState("");
  const [editSupplierId, setEditSupplierId] = React.useState("");
  const [editDiscount, setEditDiscount] = React.useState("");
  const [editTax, setEditTax] = React.useState("");
  const [editAdditionalFee, setEditAdditionalFee] = React.useState("");
  const [editGrandTotal, setEditGrandTotal] = React.useState("");
  const [editLines, setEditLines] = React.useState<EditablePurchaseLine[]>([]);
  const [headerDirty, setHeaderDirty] = React.useState(false);

  const [postToDownstream, setPostToDownstream] = React.useState(false);
  const [createPurchaseRecord, setCreatePurchaseRecord] = React.useState(true);
  const [confirmDuplicateOverride, setConfirmDuplicateOverride] = React.useState(false);
  const [approvalNote, setApprovalNote] = React.useState("");
  const [validationError, setValidationError] = React.useState<string | null>(null);
  const [isSavingFields, setIsSavingFields] = React.useState(false);
  const [confirmApproveOpen, setConfirmApproveOpen] = React.useState(false);
  const [isApproving, setIsApproving] = React.useState(false);

  // Reject dialog
  const [rejectOpen, setRejectOpen] = React.useState(false);
  const [rejectReason, setRejectReason] = React.useState("");
  const [rejectCategory, setRejectCategory] = React.useState<OCRFailureCategory | "">("");
  const [isRejecting, setIsRejecting] = React.useState(false);

  // Lot split modal for confirmed purchases (Phase 5)
  const [splitPurchase, setSplitPurchase] = React.useState<PurchaseRecord | null>(null);
  const [splitItemId, setSplitItemId] = React.useState("");
  const [splitLots, setSplitLots] = React.useState<PurchaseLotSplitInput[]>([]);
  const [splitPackSize, setSplitPackSize] = React.useState("");
  const [splitError, setSplitError] = React.useState<string | null>(null);

  // Raw OCR output & revision history inspector
  const [auditOpen, setAuditOpen] = React.useState(false);
  const [isLoadingAudit, setIsLoadingAudit] = React.useState(false);
  const [rawExtraction, setRawExtraction] = React.useState<OCRExtractionRawResponse | null>(null);
  const [processingHistory, setProcessingHistory] =
    React.useState<OCRProcessingHistoryResponse | null>(null);
  const [fieldCorrections, setFieldCorrections] = React.useState<OCRFieldCorrectionItem[]>([]);
  const [auditError, setAuditError] = React.useState<string | null>(null);
  const [reviewingMatchId, setReviewingMatchId] = React.useState<string | null>(null);

  // Cashbook handoff state for approved expense_receipt documents
  const [expenseCategory, setExpenseCategory] = React.useState<ExpenseCategory>("packaging");
  const [expensePaymentMethod, setExpensePaymentMethod] =
    React.useState<ExpensePaymentMethod>("cash");
  const [expenseDescOverride, setExpenseDescOverride] = React.useState("");
  const [isPostingExpense, setIsPostingExpense] = React.useState(false);

  const syncFormFromExtraction = React.useCallback((ext: OCRStructuredExtractionResponse) => {
    setEditDocType(ext.document.document_type);
    setEditDocNumber(ext.effective_document_number ?? "");
    setEditTxDate(ext.effective_transaction_date ?? "");
    setEditSupplierName(ext.effective_supplier_name ?? "");
    setEditSupplierId(ext.matched_supplier_id ?? "");
    setEditDiscount(ext.effective_discount_amount ?? "");
    setEditTax(ext.effective_tax_amount ?? "");
    setEditAdditionalFee(ext.effective_additional_fee ?? "");
    setEditGrandTotal(ext.effective_grand_total ?? "");
    setEditLines(buildEditableLinesFromExtraction(ext.line_items));
    setHeaderDirty(false);
    setValidationError(null);
    setPostToDownstream(false);
    setCreatePurchaseRecord(
      ext.document.document_type === "purchase_receipt" ||
        ext.document.document_type === "supplier_document",
    );
    setConfirmDuplicateOverride(false);
    setApprovalNote("");
  }, []);

  const loadDocuments = React.useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const res = await ocrService.listDocuments({
        processing_status: statusFilter || undefined,
        limit: 30,
        offset: 0,
      });
      if (!mountedRef.current) return;
      setDocuments(res.items);
    } catch (err) {
      if (!mountedRef.current) return;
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
      if (mountedRef.current) setIsLoading(false);
    }
  }, [statusFilter]);

  const loadPurchases = React.useCallback(async () => {
    setIsLoadingPurchases(true);
    try {
      const res = await purchaseService.listPurchases({ limit: 30, offset: 0 });
      if (mountedRef.current) setPurchases(res.items);
    } catch {
      // Non-blocking fallback so legacy mocks/offline states stay safe
    } finally {
      if (mountedRef.current) setIsLoadingPurchases(false);
    }
  }, []);

  React.useEffect(() => {
    void loadDocuments();
  }, [loadDocuments]);

  React.useEffect(() => {
    let active = true;
    systemService
      .getCapabilities()
      .then((res) => {
        if (active) setCapabilities(res);
      })
      .catch(() => {});

    productService
      .listProducts({ status: "active", limit: 200, offset: 0 })
      .then((res) => {
        if (active) setProducts(res.items);
      })
      .catch(() => {});

    supplierService
      .listSuppliers({ limit: 100, offset: 0 })
      .then((res) => {
        if (active) setSuppliers(res.items);
      })
      .catch(() => {});

    void loadPurchases();
    return () => {
      active = false;
    };
  }, [loadPurchases]);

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

  const loadQualityAnalytics = React.useCallback(async () => {
    setIsLoadingAnalytics(true);
    try {
      const summary = await ocrService.getQualitySummary();
      if (!mountedRef.current) return;
      setQualityAnalytics(summary);
    } catch {
      if (mountedRef.current) setQualityAnalytics(null);
    } finally {
      if (mountedRef.current) setIsLoadingAnalytics(false);
    }
  }, []);

  const handleOpenAuditModal = async (documentId: string) => {
    setAuditOpen(true);
    setIsLoadingAudit(true);
    setAuditError(null);
    setRawExtraction(null);
    setProcessingHistory(null);
    setFieldCorrections([]);
    try {
      const [rawRes, histRes, corrRes] = await Promise.all([
        ocrService.getRawExtraction(documentId).catch(() => null),
        ocrService.getProcessingHistory(documentId),
        ocrService.getFieldCorrections(documentId).catch(() => null),
      ]);
      if (!mountedRef.current) return;
      setRawExtraction(rawRes);
      setProcessingHistory(histRes);
      setFieldCorrections(corrRes?.corrections ?? []);
    } catch (err) {
      if (!mountedRef.current) return;
      const apiErr = err instanceof ApiClientError ? err : null;
      setAuditError(apiErr?.userMessage ?? "Gagal memuat teks mentah dan riwayat revisi OCR.");
    } finally {
      if (mountedRef.current) setIsLoadingAudit(false);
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
      if (!mountedRef.current) return;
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
      if (mountedRef.current) setReviewingMatchId(null);
    }
  };

  const handleSelectFile = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    setUploadError(null);
    setLastUploadedDoc(null);
    if (!file) return;
    if (!ALLOWED_MIMES.has(file.type.toLowerCase())) {
      setUploadError("Format file tidak didukung. Gunakan foto nota JPEG, PNG, atau WEBP.");
      e.target.value = "";
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      setUploadError(
        "Ukuran file melebihi 10 MB. Kompres atau foto ulang dengan resolusi sedang.",
      );
      e.target.value = "";
      return;
    }
    if (localPreviewUrl) URL.revokeObjectURL(localPreviewUrl);
    setSelectedFile(file);
    setLocalPreviewUrl(URL.createObjectURL(file));
    e.target.value = "";
  };

  const handleClearSelectedFile = () => {
    if (localPreviewUrl) URL.revokeObjectURL(localPreviewUrl);
    setSelectedFile(null);
    setLocalPreviewUrl(null);
    setUploadError(null);
    setLastUploadedDoc(null);
  };

  const loadOriginalImageForDoc = React.useCallback(
    async (docId: string, requestSeq: number) => {
      try {
        const blob = await ocrService.getDocumentFileBlob(docId);
        if (!mountedRef.current || workspaceSeqRef.current !== requestSeq) return;
        const nextUrl =
          typeof URL.createObjectURL === "function" ? URL.createObjectURL(blob) : null;
        setServerImageUrl((prev) => {
          if (prev && typeof URL.revokeObjectURL === "function") URL.revokeObjectURL(prev);
          return nextUrl;
        });
      } catch {
        if (!mountedRef.current || workspaceSeqRef.current !== requestSeq) return;
        setServerImageUrl(null);
      }
    },
    [],
  );

  const openVerificationWorkspace = React.useCallback(
    async (doc: OCRDocumentItem, preloaded?: OCRStructuredExtractionResponse) => {
      const requestSeq = ++workspaceSeqRef.current;
      setIsOpeningDoc(true);
      try {
        let ext: OCRStructuredExtractionResponse;
        if (preloaded) {
          ext = preloaded;
        } else if (doc.processing_status === "uploaded" || doc.processing_status === "failed") {
          ext = await ocrService.processDocument(doc.id, false);
        } else {
          ext = await ocrService.getExtraction(doc.id);
        }
        if (!mountedRef.current || workspaceSeqRef.current !== requestSeq) return;
        setActiveExtraction(ext);
        syncFormFromExtraction(ext);
        await loadOriginalImageForDoc(doc.id, requestSeq);
      } catch (err) {
        if (!mountedRef.current || workspaceSeqRef.current !== requestSeq) return;
        const apiErr = err instanceof ApiClientError ? err : null;
        setLastUploadedDoc(doc);
        pushToast({
          tone: "danger",
          title: apiErr?.userTitle ?? "Gagal memuat hasil OCR",
          message:
            apiErr?.userMessage ??
            "Coba proses ulang atau gunakan opsi Isi Manual Sambil Lihat Foto.",
        });
      } finally {
        if (mountedRef.current && workspaceSeqRef.current === requestSeq) {
          setIsOpeningDoc(false);
        }
      }
    },
    [loadOriginalImageForDoc, pushToast, syncFormFromExtraction],
  );

  const handleOpenManualDraftForDoc = async (doc: OCRDocumentItem) => {
    const requestSeq = ++workspaceSeqRef.current;
    setIsOpeningDoc(true);
    try {
      const draft = await ocrService.createManualDraft(doc.id);
      if (!mountedRef.current || workspaceSeqRef.current !== requestSeq) return;
      setActiveExtraction(draft);
      syncFormFromExtraction(draft);
      setUploadError(null);
      await loadOriginalImageForDoc(doc.id, requestSeq);
      await loadDocuments();
      pushToast({
        tone: "info",
        title: "Mode pengisian manual dibuka",
        message: "Anda dapat mengisi rincian nota berdampingan dengan foto asli.",
      });
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal membuka draf manual",
        message: apiErr?.userMessage ?? "Coba lagi atau gunakan form Pembelian Manual.",
      });
    } finally {
      if (mountedRef.current) setIsOpeningDoc(false);
    }
  };

  const handleUploadAndProcess = async (manualOnly = false) => {
    if (!selectedFile || isUploading) return;
    setIsUploading(true);
    setUploadError(null);
    setUploadStageLabel("Mengunggah foto nota secara aman...");
    const requestSeq = ++workspaceSeqRef.current;

    try {
      const safeKey = `ui-ocr-${selectedFile.name.slice(0, 32)}-${selectedFile.size}-${Date.now()}`;
      const uploaded = await ocrService.uploadDocument(selectedFile, {
        documentType: uploadDocType,
        notes: uploadNotes.trim() || undefined,
        idempotencyKey: safeKey,
      });
      if (!mountedRef.current) return;
      setLastUploadedDoc(uploaded);
      handleClearSelectedFile();
      setUploadNotes("");

      if (manualOnly) {
        setUploadStageLabel("Membuka draf pengisian manual...");
        const draft = await ocrService.createManualDraft(uploaded.id);
        if (!mountedRef.current || workspaceSeqRef.current !== requestSeq) return;
        setActiveExtraction(draft);
        syncFormFromExtraction(draft);
        await loadOriginalImageForDoc(uploaded.id, requestSeq);
        await loadDocuments();
        return;
      }

      setUploadStageLabel("Menjalankan OCR & ekstraksi informasi...");
      try {
        const processed = await ocrService.processDocument(uploaded.id, false);
        if (!mountedRef.current || workspaceSeqRef.current !== requestSeq) return;
        await openVerificationWorkspace(processed.document, processed);
        pushToast({
          tone: "success",
          title: "Ekstraksi selesai — wajib verifikasi manusia",
          message:
            "Periksa hasil bacaan berdampingan dengan foto asli sebelum menyimpan pembelian.",
        });
      } catch (procErr) {
        if (!mountedRef.current) return;
        const apiErr = procErr instanceof ApiClientError ? procErr : null;
        if (apiErr?.code?.toLowerCase().includes("quality")) {
          setUploadError("blurry");
        } else {
          setUploadError("failed");
        }
        setLastUploadedDoc(uploaded);
      }
      await loadDocuments();
    } catch (err) {
      if (!mountedRef.current) return;
      const apiErr = err instanceof ApiClientError ? err : null;
      if (
        apiErr?.code?.toLowerCase().includes("quality") ||
        apiErr?.userMessage.toLowerCase().includes("buram")
      ) {
        setUploadError("blurry");
      } else {
        setUploadError(apiErr?.userMessage ?? "failed");
      }
    } finally {
      if (mountedRef.current) {
        setIsUploading(false);
        setUploadStageLabel("");
      }
    }
  };

  const hasUnsavedEdits = headerDirty || editLines.some((l) => l.dirty);

  const handleReprocessCurrent = async () => {
    if (!activeExtraction || isReprocessing) return;
    if (
      hasUnsavedEdits &&
      typeof window !== "undefined" &&
      !window.confirm(
        "Perubahan yang belum disimpan akan diganti oleh hasil ekstraksi ulang. Lanjutkan?",
      )
    ) {
      return;
    }
    const requestSeq = ++workspaceSeqRef.current;
    setIsReprocessing(true);
    try {
      const processed = await ocrService.processDocument(activeExtraction.document.id, true);
      if (!mountedRef.current || workspaceSeqRef.current !== requestSeq) return;
      setActiveExtraction(processed);
      syncFormFromExtraction(processed);
      pushToast({
        tone: "success",
        title: "Ekstraksi ulang selesai",
        message: "Silakan periksa kembali header dan baris item sebelum konfirmasi.",
      });
      await loadDocuments();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Ekstraksi ulang gagal",
        message:
          apiErr?.userMessage ?? "Anda tetap dapat melengkapi data secara manual pada panel ini.",
      });
    } finally {
      if (mountedRef.current) setIsReprocessing(false);
    }
  };

  const validateHeaderAndLines = React.useCallback(
    (requireItemsForPurchase: boolean): string | null => {
      if (editGrandTotal.trim()) {
        const gt = Number(editGrandTotal);
        if (!Number.isFinite(gt) || gt < 0) {
          return "Total nota tidak boleh bernilai negatif.";
        }
      }
      for (const [label, raw] of [
        ["Diskon", editDiscount],
        ["Pajak / PPN", editTax],
        ["Biaya tambahan", editAdditionalFee],
      ] as const) {
        if (raw.trim()) {
          const val = Number(raw);
          if (!Number.isFinite(val) || val < 0) {
            return `${label} tidak boleh bernilai negatif.`;
          }
        }
      }
      if (
        requireItemsForPurchase &&
        (editDocType === "purchase_receipt" ||
          editDocType === "supplier_document" ||
          editDocType === "consignment_handover")
      ) {
        return validateEditablePurchaseLines(editLines, true);
      }
      return validateEditablePurchaseLines(editLines, false);
    },
    [editAdditionalFee, editDiscount, editDocType, editGrandTotal, editLines, editTax],
  );

  const buildUpdatePayload = React.useCallback(
    (lineEdits: ReturnType<typeof buildLineItemCorrectionsPayload>) => ({
      document_type: editDocType,
      document_number: editDocNumber.trim() || null,
      transaction_date: editTxDate.trim() || null,
      supplier_name: editSupplierName.trim() || null,
      matched_supplier_id: editSupplierId || undefined,
      clear_matched_supplier: !editSupplierId && Boolean(activeExtraction?.matched_supplier_id),
      discount_amount: editDiscount.trim() ? Number(editDiscount).toFixed(2) : null,
      tax_amount: editTax.trim() ? Number(editTax).toFixed(2) : null,
      additional_fee_amount: editAdditionalFee.trim()
        ? Number(editAdditionalFee).toFixed(2)
        : null,
      grand_total: editGrandTotal.trim() ? Number(editGrandTotal).toFixed(2) : null,
      line_items: lineEdits,
      reason: "Koreksi verifikasi manusia pada antarmuka Periksa Nota",
    }),
    [
      activeExtraction?.matched_supplier_id,
      editAdditionalFee,
      editDiscount,
      editDocNumber,
      editDocType,
      editGrandTotal,
      editSupplierId,
      editSupplierName,
      editTax,
      editTxDate,
    ],
  );

  const handleSaveCorrections = async () => {
    if (!activeExtraction || isSavingFields) return;
    const errMsg = validateHeaderAndLines(false);
    if (errMsg) {
      setValidationError(errMsg);
      return;
    }
    setValidationError(null);
    setIsSavingFields(true);
    try {
      const lineEdits = buildLineItemCorrectionsPayload(editLines);
      const updated = await ocrService.updateFields(
        activeExtraction.document.id,
        buildUpdatePayload(lineEdits),
      );
      if (!mountedRef.current) return;
      setActiveExtraction(updated);
      syncFormFromExtraction(updated);
      pushToast({
        tone: "success",
        title: "Koreksi tersimpan",
        message:
          "Data hasil OCR mentah tetap terjaga sebagai jejak audit; lanjutkan konfirmasi bila sudah sesuai.",
      });
      await loadDocuments();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menyimpan koreksi",
        message: apiErr?.userMessage ?? "Periksa format tanggal, jumlah, dan nominal.",
      });
    } finally {
      if (mountedRef.current) setIsSavingFields(false);
    }
  };

  const handleApproveDocument = async () => {
    if (!activeExtraction || isApproving) return;
    const errMsg = validateHeaderAndLines(true);
    if (errMsg) {
      setValidationError(errMsg);
      setConfirmApproveOpen(false);
      return;
    }
    setValidationError(null);
    setIsApproving(true);
    try {
      const lineEdits = buildLineItemCorrectionsPayload(editLines);
      if (headerDirty || lineEdits.length > 0) {
        await ocrService.updateFields(
          activeExtraction.document.id,
          buildUpdatePayload(lineEdits),
        );
      }

      const isPurchaseDoc =
        editDocType === "purchase_receipt" || editDocType === "supplier_document";
      const approved = await ocrService.approveDocument(activeExtraction.document.id, {
        document_type: editDocType,
        post_to_downstream: postToDownstream,
        create_purchase_record: isPurchaseDoc ? createPurchaseRecord : false,
        confirm_duplicate_override: confirmDuplicateOverride,
        approval_note: approvalNote.trim() || null,
      });
      if (!mountedRef.current) return;
      pushToast({
        tone: "success",
        title: "Dokumen nota disetujui",
        message:
          approved.document.document_type === "expense_receipt"
            ? "Nota pengeluaran terverifikasi. Anda kini dapat mencatatnya ke Laporan Pengeluaran."
            : postToDownstream
              ? "Pembelian dikonfirmasi dan stok batch inventori telah diperbarui."
              : createPurchaseRecord && isPurchaseDoc
                ? "Transaksi pembelian tercatat resmi (stok belum berubah sebelum diposting)."
                : "Nota terverifikasi dan siap ditindaklanjuti.",
      });
      setConfirmApproveOpen(false);
      setActiveExtraction(approved);
      syncFormFromExtraction(approved);
      await Promise.all([loadDocuments(), loadPurchases()]);
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Persetujuan gagal",
        message: apiErr?.userMessage ?? "Periksa peringatan duplikasi atau kelengkapan item.",
      });
      setConfirmApproveOpen(false);
    } finally {
      if (mountedRef.current) setIsApproving(false);
    }
  };

  const handlePostApprovedExpense = async () => {
    if (!activeExtraction || isPostingExpense) return;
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
      if (!mountedRef.current) return;
      pushToast({
        tone: "success",
        title: "Tercatat di Pengeluaran Operasional",
        message: `${createdExpense.expense_number} berhasil masuk ke kas operasional.`,
      });
      setExpenseDescOverride("");
      const refreshed = await ocrService.getExtraction(activeExtraction.document.id);
      if (!mountedRef.current) return;
      setActiveExtraction(refreshed);
      await loadDocuments();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal mencatat pengeluaran dari OCR",
        message:
          apiErr?.userMessage ??
          "Pastikan nota pengeluaran sudah disetujui dan belum pernah dicatat.",
      });
    } finally {
      if (mountedRef.current) setIsPostingExpense(false);
    }
  };

  const handleRejectDocument = async () => {
    if (!activeExtraction || rejectReason.trim().length < 3 || isRejecting) return;
    setIsRejecting(true);
    try {
      await ocrService.rejectDocument(
        activeExtraction.document.id,
        rejectReason.trim(),
        rejectCategory || null,
      );
      if (!mountedRef.current) return;
      pushToast({ tone: "info", title: "Dokumen nota ditolak" });
      setRejectOpen(false);
      setRejectReason("");
      setRejectCategory("");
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
      if (mountedRef.current) setIsRejecting(false);
    }
  };

  const handlePostPurchaseStock = async (purchaseId: string) => {
    setPostingPurchaseId(purchaseId);
    try {
      const updated = await purchaseService.postToInventory(purchaseId);
      pushToast({
        tone: "success",
        title: "Stok batch diperbarui",
        message: `${updated.purchase_number} berhasil diposting ke inventori batch.`,
      });
      await loadPurchases();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal memposting stok",
        message:
          apiErr?.userMessage ?? "Pastikan minimal satu item terhubung ke katalog produk.",
      });
    } finally {
      if (mountedRef.current) setPostingPurchaseId(null);
    }
  };

  const handleOpenSplitModal = (po: PurchaseRecord) => {
    const candidate = po.items.find(
      (i) => i.product_id !== null && i.inventory_batch_id === null,
    );
    if (!candidate) return;
    const firstHalf = Math.max(1, Math.floor(candidate.quantity / 2));
    const secondHalf = Math.max(1, candidate.quantity - firstHalf);
    setSplitPurchase(po);
    setSplitItemId(candidate.id);
    setSplitPackSize("");
    setSplitError(null);
    setSplitLots(
      candidate.quantity >= 2
        ? [
            { quantity: firstHalf, expiration_status: candidate.expiration_status, expiration_date: candidate.expiration_date },
            { quantity: secondHalf, expiration_status: "unknown_needs_inspection", expiration_date: null },
          ]
        : [{ quantity: candidate.quantity, expiration_status: candidate.expiration_status, expiration_date: candidate.expiration_date }],
    );
  };

  const handleSubmitSplitPosting = async () => {
    if (!splitPurchase || !splitItemId) return;
    const targetItem = splitPurchase.items.find((i) => i.id === splitItemId);
    if (!targetItem) return;
    const sumQty = splitLots.reduce((acc, lot) => acc + (lot.quantity || 0), 0);
    if (sumQty !== targetItem.quantity) {
      setSplitError(
        `Total kuantitas lot (${sumQty}) harus sama persis dengan kuantitas pembelian (${targetItem.quantity}).`,
      );
      return;
    }
    setSplitError(null);
    setPostingPurchaseId(splitPurchase.id);
    try {
      await purchaseService.postToInventory(splitPurchase.id, {
        item_splits: [
          {
            purchase_item_id: splitItemId,
            pack_size: splitPackSize.trim() || null,
            lots: splitLots.map((lot) => ({
              quantity: lot.quantity,
              expiration_status: lot.expiration_status,
              expiration_date: lot.expiration_status === "known" ? (lot.expiration_date || null) : null,
            })),
          },
        ],
      });
      pushToast({
        tone: "success",
        title: "Lot pembelian diposting ke stok",
        message: `${splitPurchase.purchase_number} berhasil dipisah menjadi ${splitLots.length} batch.`,
      });
      setSplitPurchase(null);
      await loadPurchases();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      setSplitError(apiErr?.userMessage ?? "Gagal memposting pemecahan lot.");
    } finally {
      if (mountedRef.current) setPostingPurchaseId(null);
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
        const resolved = resolveOcrOperationalStatus(row);
        return (
          <div className="flex flex-wrap gap-1.5" title={resolved.label}>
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
          <div className="flex flex-wrap justify-end gap-1.5">
            {row.processing_status === "failed" || row.processing_status === "uploaded" ? (
              <Button
                variant="outline"
                size="sm"
                onClick={() => void handleOpenManualDraftForDoc(row)}
                leftIcon={<PenLine className="h-3.5 w-3.5" />}
              >
                Isi Manual
              </Button>
            ) : null}
            <Button
              variant={needsReview ? "primary" : "outline"}
              size="sm"
              isLoading={isOpeningDoc}
              onClick={() => void openVerificationWorkspace(row)}
              leftIcon={<Eye className="h-3.5 w-3.5" />}
            >
              {needsReview ? "Periksa Nota" : "Lihat"}
            </Button>
          </div>
        );
      },
    },
  ];

  const isReviewable =
    activeExtraction?.document.processing_status === "needs_review" ||
    activeExtraction?.document.processing_status === "extracted";
  const isPurchaseDoc =
    editDocType === "purchase_receipt" || editDocType === "supplier_document";
  const activeEditorLines = editLines.filter((l) => !l.is_deleted);
  const allActiveItemsMapped =
    activeEditorLines.length > 0 && activeEditorLines.every((l) => Boolean(l.matched_product_id));

  const liveItemsSum = computeEditableItemsSum(editLines);
  const liveExpectedNet =
    liveItemsSum -
    Number(editDiscount || 0) +
    Number(editTax || 0) +
    Number(editAdditionalFee || 0);
  const hasLiveGrandMismatch =
    editGrandTotal.trim() !== "" &&
    activeEditorLines.length > 0 &&
    Math.abs(liveExpectedNet - Number(editGrandTotal)) > 1;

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
        title="Scan Nota (OCR)"
        description="Unggah foto nota pembelian, periksa detail item, lalu simpan ke stok."
        breadcrumbs={[{ label: "Kulakan" }, { label: "Scan Nota" }]}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {capabilities ? (
              <FeatureStatusBadge
                status={capabilities.ocr.status}
                label={`OCR: ${capabilities.ocr.label}`}
                description={capabilities.ocr.detail}
              />
            ) : null}
            <Button
              variant="outline"
              size="sm"
              onClick={() => setManualPurchaseOpen(true)}
              leftIcon={<Plus className="h-4 w-4" />}
            >
              Pembelian Manual
            </Button>
            <Link href="/inventory">
              <Button variant="outline" size="sm">
                Catat Stok Manual
              </Button>
            </Link>
          </div>
        }
      />

      {capabilities &&
      (capabilities.ocr.status === "inactive" || capabilities.ocr.status === "not_configured") ? (
        <Alert
          tone="info"
          title={`Ekstraksi OCR Otomatis ${capabilities.ocr.label}`}
          message="Gunakan foto nota untuk isi manual berdampingan atau klik Pembelian Manual."
        />
      ) : null}

      <Tabs<"ocr" | "purchases" | "analytics">
        ariaLabel="Pilih tampilan nota, riwayat pembelian, atau evaluasi kualitas OCR"
        value={activeTab}
        onChange={(nextTab) => {
          setActiveTab(nextTab);
          if (nextTab === "analytics" && qualityAnalytics === null && !isLoadingAnalytics) {
            void loadQualityAnalytics();
          }
        }}
        options={[
          { value: "ocr", label: "Scan & Verifikasi Nota", badge: documents.length },
          {
            value: "purchases",
            label: "Riwayat Pembelian",
            badge: purchases ? purchases.length : undefined,
          },
          { value: "analytics", label: "Evaluasi & Kualitas OCR" },
        ]}
      />

      {activeTab === "analytics" ? (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <CardTitle>Ringkasan Evaluasi &amp; Kualitas OCR Toko</CardTitle>
                <CardDescription>
                  Ringkasan koreksi, input manual, dan kendala pembacaan nota.
                </CardDescription>
              </div>
              <Button
                variant="ghost"
                size="sm"
                isLoading={isLoadingAnalytics}
                onClick={() => void loadQualityAnalytics()}
                leftIcon={<RefreshCw className="h-4 w-4" />}
              >
                Muat Ulang
              </Button>
            </div>
          </CardHeader>
          <CardContent>
            {isLoadingAnalytics ? (
              <InlineLoader label="Memuat metrik evaluasi OCR..." />
            ) : !qualityAnalytics ? (
              <EmptyState
                title="Ringkasan evaluasi belum tersedia"
                description="Mulai proses verifikasi nota atau muat ulang ringkasan kualitas toko."
              />
            ) : (
              <div className="flex flex-col gap-4 text-xs">
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div className="rounded-2xl border border-border bg-surface-subtle p-3">
                    <p className="text-text-muted">Total Dokumen Nota</p>
                    <p className="mt-1 text-lg font-bold text-text-primary">
                      {qualityAnalytics.total_documents}
                    </p>
                  </div>
                  <div className="rounded-2xl border border-border bg-surface-subtle p-3">
                    <p className="text-text-muted">Total Koreksi Field</p>
                    <p className="mt-1 text-lg font-bold text-text-primary">
                      {qualityAnalytics.total_field_corrections}
                    </p>
                  </div>
                  <div className="rounded-2xl border border-border bg-surface-subtle p-3">
                    <p className="text-text-muted">Rasio Input Manual</p>
                    <p className="mt-1 text-lg font-bold text-text-primary">
                      {Math.round(qualityAnalytics.manual_entry_rate * 100)}% (
                      {qualityAnalytics.manual_entry_count})
                    </p>
                  </div>
                  <div className="rounded-2xl border border-border bg-surface-subtle p-3">
                    <p className="text-text-muted">Rata-rata Waktu Verifikasi</p>
                    <p className="mt-1 text-lg font-bold text-text-primary">
                      {qualityAnalytics.average_review_seconds !== null
                        ? `${qualityAnalytics.average_review_seconds} dtk`
                        : "Belum ada data"}
                    </p>
                  </div>
                </div>

                <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                  <div className="rounded-2xl border border-border p-3.5">
                    <p className="mb-2 font-semibold text-text-primary">
                      Taksonomi Kegagalan (9 Kategori)
                    </p>
                    <ul className="space-y-1.5">
                      {qualityAnalytics.failure_taxonomy.map((item) => (
                        <li
                          key={item.category}
                          className="flex items-center justify-between border-b border-border-subtle pb-1 last:border-b-0"
                        >
                          <span className="text-text-secondary">{item.label}</span>
                          <Badge tone={item.count > 0 ? "warning" : "neutral"}>{item.count}</Badge>
                        </li>
                      ))}
                    </ul>
                  </div>
                  <div className="rounded-2xl border border-border p-3.5">
                    <p className="mb-2 font-semibold text-text-primary">
                      Field Paling Sering Dikoreksi
                    </p>
                    {qualityAnalytics.top_corrected_fields.length === 0 ? (
                      <p className="text-text-muted">Belum ada koreksi field tercatat.</p>
                    ) : (
                      <ul className="space-y-1.5">
                        {qualityAnalytics.top_corrected_fields.map((st) => (
                          <li
                            key={st.field_name}
                            className="flex items-center justify-between border-b border-border-subtle pb-1 last:border-b-0"
                          >
                            <span className="font-mono text-text-primary">{st.field_name}</span>
                            <Badge tone="info">{st.correction_count}</Badge>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>

                <Alert tone="info" message={qualityAnalytics.privacy_retraining_notice} />
              </div>
            )}
          </CardContent>
        </Card>
      ) : activeTab === "purchases" ? (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <CardTitle>Daftar Transaksi Pembelian Terkonfirmasi</CardTitle>
                <CardDescription>
                  Memisahkan status konfirmasi pembelian dan status posting ke batch inventori.
                </CardDescription>
              </div>
              <div className="flex items-center gap-2">
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => setManualPurchaseOpen(true)}
                  leftIcon={<Plus className="h-4 w-4" />}
                >
                  Catat Pembelian Manual
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  isLoading={isLoadingPurchases}
                  onClick={() => void loadPurchases()}
                  leftIcon={<RefreshCw className="h-4 w-4" />}
                >
                  Muat Ulang
                </Button>
              </div>
            </div>
          </CardHeader>
          <CardContent>
            {!purchases || purchases.length === 0 ? (
              <EmptyState
                icon={<Receipt className="h-6 w-6 text-primary" />}
                title="Belum ada transaksi pembelian tercatat"
                description="Konfirmasi hasil pemeriksaan nota atau catat pembelian manual untuk menyimpan riwayat pembelian bahan."
              />
            ) : (
              <ul className="divide-y divide-border">
                {purchases.map((po) => {
                  const mappedCount = po.items.filter((i) => i.product_id !== null).length;
                  return (
                    <li
                      key={po.id}
                      className="flex flex-col gap-3 py-3.5 sm:flex-row sm:items-center sm:justify-between"
                    >
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-xs font-bold text-primary">
                            {po.purchase_number}
                          </span>
                          <Badge tone={po.source_type === "ocr_receipt" ? "info" : "neutral"}>
                            {po.source_type === "ocr_receipt" ? "Dari Nota OCR" : "Input Manual"}
                          </Badge>
                          <StatusBadge
                            tone={
                              po.inventory_posting_status === "posted_to_inventory"
                                ? "success"
                                : po.inventory_posting_status === "partially_posted"
                                  ? "info"
                                  : po.status === "cancelled"
                                    ? "danger"
                                    : "warning"
                            }
                            label={
                              po.status === "cancelled"
                                ? "Dibatalkan"
                                : po.inventory_posting_status === "posted_to_inventory"
                                  ? "Sudah Masuk Stok"
                                  : po.inventory_posting_status === "partially_posted"
                                    ? "Masuk Sebagian"
                                    : "Terkonfirmasi — Belum Masuk Stok"
                            }
                          />
                        </div>
                        <p className="mt-1 text-sm font-semibold text-text-primary">
                          {po.supplier_name_snapshot || "Pemasok Umum"}
                          {po.invoice_number ? ` · Nota #${po.invoice_number}` : ""}
                        </p>
                        <p className="text-xs text-text-muted">
                          {po.transaction_date ?? formatDateTimeID(po.created_at)} &middot;{" "}
                          {po.items.length} item ({mappedCount} terhubung katalog)
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <div className="text-right font-bold text-text-primary">
                          <CurrencyDisplay amount={po.total_amount ?? po.subtotal_amount} />
                        </div>
                        {po.status === "confirmed" &&
                        po.inventory_posting_status !== "posted_to_inventory" &&
                        mappedCount > 0 ? (
                          canApprovePurchase ? (
                            <div className="flex flex-wrap gap-1.5">
                              <Button
                                variant="outline"
                                size="sm"
                                isLoading={postingPurchaseId === po.id}
                                onClick={() => void handlePostPurchaseStock(po.id)}
                              >
                                Posting ke Stok
                              </Button>
                              {po.items.some((i) => i.product_id !== null && i.inventory_batch_id === null && i.quantity >= 2) ? (
                                <Button
                                  variant="ghost"
                                  size="sm"
                                  onClick={() => handleOpenSplitModal(po)}
                                >
                                  Bagi Lot
                                </Button>
                              ) : null}
                            </div>
                          ) : (
                            <Badge tone="warning">Menunggu Persetujuan Pemilik</Badge>
                          )
                        ) : null}
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </CardContent>
        </Card>
      ) : (
        <>
          {/* Upload / Capture Section (Section B: Camera, Gallery, Preview, Replace, Remove) */}
          <Card variant="tonal-blue">
            <div className="grid grid-cols-1 gap-5 lg:grid-cols-12 lg:items-stretch">
              <div className="flex flex-col justify-between gap-3.5 lg:col-span-7">
                <div>
                  <h2 className="text-base font-bold text-text-primary">
                    Unggah atau Foto Nota Fisik
                  </h2>
                  <p className="text-xs text-text-secondary">
                    Mendukung kamera ponsel, galeri, dan file desktop (JPEG/PNG/WEBP, maks 10 MB).
                    Stok hanya diperbarui setelah pemeriksaan dan konfirmasi pemilik.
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
                    placeholder="Contoh: Belanja tepung & gula pagi"
                    value={uploadNotes}
                    onChange={(e) => setUploadNotes(e.target.value)}
                  />
                </div>

                <input
                  ref={fileInputRef}
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  className="hidden"
                  onChange={handleSelectFile}
                />
                <input
                  ref={cameraInputRef}
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  capture="environment"
                  className="hidden"
                  onChange={handleSelectFile}
                />

                <div className="flex flex-wrap items-center gap-2.5">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => fileInputRef.current?.click()}
                    leftIcon={<Upload className="h-4 w-4 text-primary" />}
                  >
                    {selectedFile ? "Ganti Foto" : "Pilih File Foto"}
                  </Button>

                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => cameraInputRef.current?.click()}
                    leftIcon={<Camera className="h-4 w-4" />}
                  >
                    Ambil dari Kamera
                  </Button>

                  {selectedFile ? (
                    <>
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        className="text-danger hover:bg-danger-soft"
                        onClick={handleClearSelectedFile}
                        leftIcon={<Trash2 className="h-4 w-4" />}
                      >
                        Hapus Foto
                      </Button>
                      <Button
                        variant="primary"
                        isLoading={isUploading}
                        loadingText={uploadStageLabel || "Memproses nota..."}
                        onClick={() => void handleUploadAndProcess(false)}
                      >
                        Proses OCR Sekarang
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={isUploading}
                        onClick={() => void handleUploadAndProcess(true)}
                        leftIcon={<PenLine className="h-3.5 w-3.5" />}
                      >
                        Unggah &amp; Isi Manual
                      </Button>
                    </>
                  ) : null}
                </div>

                {isUploading ? (
                  <OperationStatusBanner
                    tone="info"
                    label={uploadStageLabel || "Mengunggah & memproses dokumen nota..."}
                    description="Foto nota asli disimpan privat dan diproses server. Jangan tutup halaman sampai selesai."
                  />
                ) : null}

                {uploadError === "blurry" ? (
                  <div className="flex flex-col gap-2">
                    <ScenarioAlert scenario="blurry_receipt_image" />
                    <div className="flex flex-wrap gap-2">
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => fileInputRef.current?.click()}
                      >
                        Unggah Foto Lebih Jelas
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => setManualPurchaseOpen(true)}
                      >
                        Catat Pembelian Manual
                      </Button>
                    </div>
                  </div>
                ) : uploadError === "failed" ? (
                  <div className="flex flex-col gap-2">
                    <ScenarioAlert scenario="ocr_failed" />
                    <div className="flex flex-wrap items-center gap-2">
                      {lastUploadedDoc ? (
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => void handleOpenManualDraftForDoc(lastUploadedDoc)}
                          leftIcon={<PenLine className="h-3.5 w-3.5" />}
                        >
                          Isi Manual Sambil Lihat Foto
                        </Button>
                      ) : null}
                      {selectedFile ? (
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => void handleUploadAndProcess(false)}
                        >
                          Coba Ulangi OCR
                        </Button>
                      ) : null}
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => setManualPurchaseOpen(true)}
                      >
                        Catat Pembelian Manual
                      </Button>
                    </div>
                  </div>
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

          {/* Side-by-Side Periksa Nota Verification Workspace */}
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
                    {hasUnsavedEdits ? <Badge tone="warning">Ada Perubahan Belum Disimpan</Badge> : null}
                  </div>
                  <p className="text-xs text-text-secondary">
                    Bandingkan dengan foto nota asli, lengkapi item/satuan/tanggal kedaluwarsa, lalu
                    konfirmasi pembelian.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {isReviewable ? (
                    <Button
                      variant="outline"
                      size="sm"
                      isLoading={isReprocessing}
                      onClick={() => void handleReprocessCurrent()}
                      leftIcon={<RefreshCw className="h-3.5 w-3.5" />}
                    >
                      Ekstraksi Ulang
                    </Button>
                  ) : null}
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
                                onClick={() =>
                                  void handleReviewDuplicate(match.id, "confirmed_distinct")
                                }
                              >
                                Tandai Beda
                              </Button>
                              <Button
                                variant="danger"
                                size="sm"
                                isLoading={reviewingMatchId === match.id}
                                onClick={() =>
                                  void handleReviewDuplicate(match.id, "confirmed_duplicate")
                                }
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

              {validationError ? (
                <Alert
                  tone="danger"
                  title="Perlu Perbaikan Isian"
                  message={validationError}
                  className="mb-4"
                />
              ) : null}

              {(!activeExtraction.arithmetic_valid &&
                activeExtraction.arithmetic_warnings.length > 0) ||
              hasLiveGrandMismatch ? (
                <Alert
                  tone="warning"
                  title="Selisih Total Item vs Total Nota"
                  message={
                    hasLiveGrandMismatch
                      ? `Perhitungan item bersih (Rp ${liveExpectedNet.toLocaleString("id-ID")}) berbeda dari Total Nota (Rp ${Number(editGrandTotal).toLocaleString("id-ID")}). Periksa kembali sebelum konfirmasi.`
                      : activeExtraction.arithmetic_warnings.join(" • ")
                  }
                  className="mb-4"
                />
              ) : null}

              {/* Mobile staged view switcher (Section G: avoid excessive zoom/horizontal scroll) */}
              <div className="mb-4 flex gap-2 lg:hidden">
                <Button
                  type="button"
                  size="sm"
                  variant={mobileStep === "photo" ? "primary" : "outline"}
                  onClick={() => setMobileStep("photo")}
                >
                  1. Lihat Foto Nota
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant={mobileStep === "form" ? "primary" : "outline"}
                  onClick={() => setMobileStep("form")}
                >
                  2. Form Koreksi
                </Button>
              </div>

              <div className="grid grid-cols-1 gap-6 lg:grid-cols-12 lg:items-stretch">
                {/* Left: Original Receipt Photo */}
                <div
                  className={`flex-col lg:col-span-5 lg:flex ${
                    mobileStep === "photo" ? "flex" : "hidden"
                  }`}
                >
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
                          className="mx-auto max-h-[34rem] w-full rounded-lg object-contain"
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

                {/* Right: Editable Structured Extraction Fields + Full Line Item Editor */}
                <div
                  className={`flex-col gap-4 lg:col-span-7 lg:flex ${
                    mobileStep === "form" ? "flex" : "hidden"
                  }`}
                >
                  <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
                    <Select
                      label="Jenis Dokumen"
                      disabled={!isReviewable}
                      value={editDocType}
                      onChange={(e) => {
                        const val = e.target.value as OCRDocumentType;
                        setEditDocType(val);
                        setCreatePurchaseRecord(
                          val === "purchase_receipt" || val === "supplier_document",
                        );
                        setHeaderDirty(true);
                      }}
                      options={Object.entries(DOC_TYPE_LABELS).map(([value, label]) => ({
                        value,
                        label,
                      }))}
                    />
                    <Input
                      label="Nomor Nota"
                      disabled={!isReviewable}
                      value={editDocNumber}
                      onChange={(e) => {
                        setEditDocNumber(e.target.value);
                        setHeaderDirty(true);
                      }}
                      helperText={
                        activeExtraction.extracted_document_number
                          ? `Hasil OCR mentah: ${activeExtraction.extracted_document_number}`
                          : "Tidak tercantum pada nota"
                      }
                    />
                    <Input
                      label="Tanggal Transaksi (Bukan Tanggal Kedaluwarsa)"
                      type="date"
                      disabled={!isReviewable}
                      value={editTxDate}
                      onChange={(e) => {
                        setEditTxDate(e.target.value);
                        setHeaderDirty(true);
                      }}
                    />
                    <Select
                      label="Pemasok Katalog (Opsional)"
                      disabled={!isReviewable}
                      value={editSupplierId}
                      onChange={(e) => {
                        const sid = e.target.value;
                        setEditSupplierId(sid);
                        const sup = suppliers.find((s) => s.id === sid);
                        if (sup && !editSupplierName.trim()) {
                          setEditSupplierName(sup.name);
                        }
                        setHeaderDirty(true);
                      }}
                      options={[
                        { value: "", label: "Belum dipilih / Pemasok umum" },
                        ...suppliers.map((s) => ({ value: s.id, label: s.name })),
                      ]}
                    />
                    <Input
                      label="Nama Pemasok / Vendor"
                      disabled={!isReviewable}
                      value={editSupplierName}
                      onChange={(e) => {
                        setEditSupplierName(e.target.value);
                        setHeaderDirty(true);
                      }}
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
                      onChange={(e) => {
                        setEditGrandTotal(e.target.value);
                        setHeaderDirty(true);
                      }}
                      helperText={`Perhitungan item bersih: Rp ${liveExpectedNet.toLocaleString("id-ID")}`}
                    />
                    <Input
                      label="Diskon (Rp, Opsional)"
                      type="number"
                      min={0}
                      disabled={!isReviewable}
                      value={editDiscount}
                      onChange={(e) => {
                        setEditDiscount(e.target.value);
                        setHeaderDirty(true);
                      }}
                    />
                    <div className="grid grid-cols-2 gap-2.5">
                      <Input
                        label="Pajak / PPN (Rp)"
                        type="number"
                        min={0}
                        disabled={!isReviewable}
                        value={editTax}
                        onChange={(e) => {
                          setEditTax(e.target.value);
                          setHeaderDirty(true);
                        }}
                      />
                      <Input
                        label="Biaya Lain (Rp)"
                        type="number"
                        min={0}
                        disabled={!isReviewable}
                        value={editAdditionalFee}
                        onChange={(e) => {
                          setEditAdditionalFee(e.target.value);
                          setHeaderDirty(true);
                        }}
                      />
                    </div>
                  </div>

                  {/* Three-axis Confidence, HITL Status & Business Validation Summary (Phase 4) */}
                  <ReviewQualitySummary extraction={activeExtraction} />

                  {/* Full Line Item Review & Correction Editor (Section G) */}
                  <PurchaseLineItemsEditor
                    lines={editLines}
                    onChange={setEditLines}
                    products={products}
                    onProductCreated={(created) =>
                      setProducts((prev) =>
                        prev.some((p) => p.id === created.id) ? prev : [created, ...prev],
                      )
                    }
                    editable={Boolean(isReviewable)}
                    isPurchaseDocument={isPurchaseDoc}
                    canCreateProduct={canCreateProduct}
                    documentApproved={activeExtraction.document.processing_status === "approved"}
                  />

                  {isReviewable ? (
                    <div className="flex flex-col gap-3 rounded-2xl bg-surface-subtle p-4">
                      {isPurchaseDoc ? (
                        <Checkbox
                          label="Simpan sebagai Catatan Pembelian terkonfirmasi (Purchase Record)"
                          description="Menyimpan riwayat pembelian beserta satuan dan item meski sebagian belum dipetakan ke katalog."
                          checked={createPurchaseRecord}
                          onChange={(e) => setCreatePurchaseRecord(e.target.checked)}
                        />
                      ) : null}
                      {canApprovePurchase || !isPurchaseDoc ? (
                        <Checkbox
                          label="Posting ke modul tujuan setelah disetujui (bila siap)"
                          description={
                            isPurchaseDoc
                              ? allActiveItemsMapped
                                ? "Seluruh item sudah terhubung ke katalog — siap memperbarui batch stok inventori."
                                : "Memerlukan seluruh item aktif terhubung ke katalog produk/bahan agar dapat langsung masuk batch stok."
                              : "Nota pembelian → batch inventori; nota pengeluaran → siap dicatat di Laporan Keuangan."
                          }
                          disabled={isPurchaseDoc && !allActiveItemsMapped && !postToDownstream}
                          checked={postToDownstream}
                          onChange={(e) => setPostToDownstream(e.target.checked)}
                        />
                      ) : null}
                      {hasDuplicateWarning ? (
                        <Checkbox
                          label="Saya sudah memeriksa dan mengonfirmasi nota ini bukan duplikat"
                          checked={confirmDuplicateOverride}
                          onChange={(e) => setConfirmDuplicateOverride(e.target.checked)}
                        />
                      ) : null}
                      {!canApprovePurchase ? (
                        <Alert
                          tone="info"
                          title="Persetujuan Akhir Memerlukan Izin Pemilik Toko"
                          message="Anda dapat memeriksa, mengoreksi angka/item, dan memetakan produk lalu menyimpannya sebagai draft. Persetujuan akhir yang memposting stok memerlukan izin Pemilik Toko."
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
                        {canApprovePurchase ? (
                          <Button
                            variant="primary"
                            onClick={() => {
                              const errMsg = validateHeaderAndLines(true);
                              if (errMsg) {
                                setValidationError(errMsg);
                                return;
                              }
                              setValidationError(null);
                              setConfirmApproveOpen(true);
                            }}
                            leftIcon={<CheckCircle2 className="h-4 w-4" />}
                          >
                            Setujui Hasil Verifikasi
                          </Button>
                        ) : null}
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
                        placeholder="Contoh: Pembelian kemasan dari nota OCR"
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
                      description="Unggah foto nota pertama di panel atas untuk memulai ekstraksi OCR atau pengisian manual."
                    />
                  }
                />
              )}
            </CardContent>
          </Card>
        </>
      )}

      <ConfirmationDialog
        open={confirmApproveOpen}
        onClose={() => setConfirmApproveOpen(false)}
        onConfirm={handleApproveDocument}
        title="Setujui Hasil Verifikasi Nota?"
        description={
          postToDownstream
            ? "Nota terverifikasi akan disimpan sebagai pembelian resmi dan langsung menambah batch stok inventori."
            : "Pastikan seluruh angka, tanggal, satuan, dan pemasok telah sesuai dengan foto asli nota sebelum menyetujui."
        }
        confirmLabel="Ya, Setujui"
        isLoading={isApproving}
      />

      <ManualPurchaseModal
        open={manualPurchaseOpen}
        onClose={() => setManualPurchaseOpen(false)}
        products={products}
        suppliers={suppliers}
        canApprovePurchase={canApprovePurchase}
        onCreated={() => {
          void loadPurchases();
          setActiveTab("purchases");
        }}
      />

      <Modal
        open={Boolean(splitPurchase)}
        onClose={() => setSplitPurchase(null)}
        title="Bagi Lot Kedaluwarsa ke Inventori"
        description={splitPurchase ? `${splitPurchase.purchase_number} — pisahkan item menjadi beberapa batch berbeda` : undefined}
        footer={
          <>
            <Button variant="outline" onClick={() => setSplitPurchase(null)}>
              Batal
            </Button>
            <Button
              variant="primary"
              isLoading={Boolean(splitPurchase && postingPurchaseId === splitPurchase.id)}
              onClick={() => void handleSubmitSplitPosting()}
            >
              Simpan &amp; Posting Batch
            </Button>
          </>
        }
      >
        {splitPurchase ? (
          <div className="flex flex-col gap-3">
            {splitError ? <Alert tone="danger" message={splitError} /> : null}
            <Select
              label="Item Pembelian"
              value={splitItemId}
              onChange={(e) => {
                const nextId = e.target.value;
                setSplitItemId(nextId);
                const chosen = splitPurchase.items.find((i) => i.id === nextId);
                if (chosen) {
                  setSplitLots([
                    { quantity: chosen.quantity, expiration_status: chosen.expiration_status, expiration_date: chosen.expiration_date },
                  ]);
                }
              }}
              options={splitPurchase.items
                .filter((i) => i.product_id !== null && i.inventory_batch_id === null)
                .map((i) => ({
                  value: i.id,
                  label: `${i.normalized_item_name} (${i.quantity} ${i.unit})`,
                }))}
            />
            <Input
              label="Isi per Kemasan (Opsional)"
              type="number"
              min="1"
              placeholder="Kosongkan bila satuan sudah kompatibel"
              value={splitPackSize}
              onChange={(e) => setSplitPackSize(e.target.value)}
            />
            <div className="flex flex-col gap-2.5">
              {splitLots.map((lot, idx) => (
                <div key={idx} className="grid grid-cols-1 gap-2 rounded-2xl border border-border p-3 sm:grid-cols-3">
                  <Input
                    label={`Jumlah Lot #${idx + 1}`}
                    type="number"
                    min="1"
                    value={String(lot.quantity)}
                    onChange={(e) => {
                      const val = Math.max(1, Number.parseInt(e.target.value || "1", 10));
                      setSplitLots((prev) => prev.map((it, i) => (i === idx ? { ...it, quantity: val } : it)));
                    }}
                  />
                  <Select
                    label="Status Kedaluwarsa"
                    value={lot.expiration_status}
                    onChange={(e) => {
                      const st = e.target.value as ExpirationStatus;
                      setSplitLots((prev) =>
                        prev.map((it, i) =>
                          i === idx ? { ...it, expiration_status: st, expiration_date: st === "known" ? it.expiration_date : null } : it,
                        ),
                      );
                    }}
                    options={[
                      { value: "known", label: "Diketahui" },
                      { value: "unknown_needs_inspection", label: "Perlu Inspeksi" },
                      { value: "not_applicable", label: "Tanpa Kedaluwarsa" },
                    ]}
                  />
                  {lot.expiration_status === "known" ? (
                    <Input
                      label="Tanggal ED"
                      type="date"
                      value={lot.expiration_date ?? ""}
                      onChange={(e) =>
                        setSplitLots((prev) =>
                          prev.map((it, i) => (i === idx ? { ...it, expiration_date: e.target.value || null } : it)),
                        )
                      }
                    />
                  ) : null}
                </div>
              ))}
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() =>
                setSplitLots((prev) => [...prev, { quantity: 1, expiration_status: "unknown_needs_inspection", expiration_date: null }])
              }
            >
              + Tambah Lot
            </Button>
          </div>
        ) : null}
      </Modal>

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
        <div className="flex flex-col gap-3">
          <Select
            label="Kategori Kesalahan (Opsional)"
            value={rejectCategory}
            onChange={(e) => setRejectCategory(e.target.value as OCRFailureCategory | "")}
            options={[...FAILURE_CATEGORY_OPTIONS]}
          />
          <Textarea
            label="Alasan Penolakan"
            required
            placeholder="Contoh: Nota duplikat atau gambar terpotong"
            value={rejectReason}
            onChange={(e) => setRejectReason(e.target.value)}
          />
        </div>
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
                Riwayat Koreksi Field ({fieldCorrections.length})
              </p>
              {fieldCorrections.length === 0 ? (
                <p className="rounded-2xl border border-dashed border-border bg-surface-subtle/60 px-4 py-3 text-xs text-text-muted">
                  Belum ada koreksi field tercatat pada dokumen ini.
                </p>
              ) : (
                <div className="max-h-56 overflow-auto rounded-2xl border border-border">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-surface-subtle text-[11px] uppercase text-text-muted">
                      <tr>
                        <th className="px-3 py-2">Field</th>
                        <th className="px-3 py-2">Nilai OCR Asli</th>
                        <th className="px-3 py-2">Koreksi Pengguna</th>
                        <th className="px-3 py-2">Status &amp; Kategori</th>
                        <th className="px-3 py-2">Waktu</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {fieldCorrections.map((c) => (
                        <tr key={c.id}>
                          <td className="px-3 py-2 font-mono font-medium">{c.field_name}</td>
                          <td className="px-3 py-2 text-text-muted">
                            {c.original_ocr_value ?? "-"}
                          </td>
                          <td className="px-3 py-2 font-semibold text-text-primary">
                            {c.corrected_value ?? "-"}
                          </td>
                          <td className="px-3 py-2">
                            <span>{c.validation_status}</span>
                            {c.failure_category ? ` · ${c.failure_category}` : ""}
                          </td>
                          <td className="px-3 py-2 tabular-nums text-text-muted">
                            {formatDateTimeID(c.created_at)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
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
                          &rarr;{" "}
                          <span className="font-mono font-semibold">{rev.new_status ?? "-"}</span>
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
