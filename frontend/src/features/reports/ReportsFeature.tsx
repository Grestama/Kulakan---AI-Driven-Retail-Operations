"use client";

import * as React from "react";
import {
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  ChevronDown,
  Clock,
  CreditCard,
  Download,
  FileBarChart2,
  FileSpreadsheet,
  HandCoins,
  Handshake,
  History,
  ListChecks,
  MoreHorizontal,
  Plus,
  ReceiptText,
  RefreshCw,
  RotateCcw,
  Send,
  ShoppingBag,
  Trash2,
} from "lucide-react";
import { financialService } from "@/services";
import { useAuth } from "@/features/auth/AuthProvider";
import { hasPermission } from "@/lib/permissions/rbac";
import { cn } from "@/lib/utils/cn";
import { formatCurrencyIDR, formatDateID, formatDateTimeID, formatNumber } from "@/lib/utils/format";
import { KULAKAN_CHART_COLORS as KULAKAN_COLORS } from "@/styles/tokens";
import { ApiClientError } from "@/types/api";
import type {
  ExpenseCategory,
  ExpenseItem,
  ExpensePaymentMethod,
  FinancialAnalyticsQuery,
  FinancialAnalyticsResponse,
  FinancialReportDetail,
  FinancialReportSummary,
  FinancialReportType,
  KpiDeltaItem,
  ProductSortMetric,
  ReportExportFormat,
  SettlementMethod,
  SupplierSettlementStatement,
} from "@/types/financial";
import {
  Alert,
  ConfirmationDialog,
  EmptyState,
  ErrorState,
  InlineLoader,
  Modal,
  ReportsSkeleton,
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
  DataTable,
  DropdownMenu,
  Input,
  InteractiveBarChart,
  PageHeader,
  Select,
  StatusBadge,
  Textarea,
  type DataTableColumn,
  type DropdownMenuItem,
} from "@/components/ui";
import {
  FinancialFilterToolbar,
  type FinancialFilterState,
} from "@/features/reports/FinancialFilterToolbar";
import { FinancialKpiGrid } from "@/features/reports/FinancialKpiGrid";
import {
  FinancialDrilldownDrawer,
  type DrilldownTarget,
} from "@/features/reports/FinancialDrilldownDrawer";
import {
  ConsignmentAnalyticsView,
  DetailedTransactionsView,
  OverviewAnalyticsView,
  PaymentsExpensesAnalyticsView,
  SalesProductsAnalyticsView,
} from "@/features/reports/FinancialAnalyticsSections";

type ReportsTabKey =
  | "overview"
  | "sales_products"
  | "payments_expenses"
  | "consignment"
  | "transactions"
  | "reports"
  | "expenses"
  | "settlements";

const EXPENSE_CATEGORY_LABELS: Record<ExpenseCategory, string> = {
  utilities: "Listrik / Air / Internet",
  packaging: "Kemasan & Kantong",
  supplies: "Perlengkapan Toko",
  rent: "Sewa Tempat",
  transport: "Transportasi & Kirim",
  labor: "Tenaga Kerja",
  maintenance: "Perawatan & Perbaikan",
  marketing: "Promosi & Pemasaran",
  store_purchase: "Pembelian Stok Toko",
  other: "Lain-lain",
};

const REPORT_STATUS_META = {
  draft: { label: "Draft", tone: "neutral" as const },
  pending_approval: { label: "Menunggu Persetujuan", tone: "warning" as const },
  approved: { label: "Disetujui Pemilik", tone: "success" as const },
  superseded: { label: "Digantikan Revisi", tone: "neutral" as const },
};

function getLocalTodayIso(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function getMonthStartIso(dateIso: string): string {
  return `${dateIso.slice(0, 7)}-01`;
}

function triggerBlobDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export function ReportsFeature() {
  const { user } = useAuth();
  const { pushToast } = useToast();
  const canApprove = hasPermission(user, "reports:approve");
  const canManageExpenses = hasPermission(user, "expenses:manage");

  const todayIso = React.useMemo(() => getLocalTodayIso(), []);

  // Global view & BI filter state
  const [tab, setTab] = React.useState<ReportsTabKey>("overview");
  const [filters, setFilters] = React.useState<FinancialFilterState>({
    mode: "monthly",
    anchorDate: todayIso,
    customStart: getMonthStartIso(todayIso),
    customEnd: todayIso,
    monthlyGranularity: "day",
    compare: true,
    category: "",
    productId: "",
    paymentMethod: "",
    inputSource: "",
    stockSource: "",
    supplierId: "",
    txStatus: "paid",
  });
  const [productSort, setProductSort] = React.useState<ProductSortMetric>("quantity");
  const [includeZeroSales, setIncludeZeroSales] = React.useState(true);
  const [txRefreshToken, setTxRefreshToken] = React.useState(0);

  // BI Analytics state (non-blocking so official report approval flow stays resilient)
  const [analytics, setAnalytics] = React.useState<FinancialAnalyticsResponse | null>(null);
  const [isLoadingAnalytics, setIsLoadingAnalytics] = React.useState(true);
  const [analyticsError, setAnalyticsError] = React.useState<string | null>(null);
  const [isExportingAnalytics, setIsExportingAnalytics] = React.useState(false);
  const analyticsReqIdRef = React.useRef(0);

  // Interactive Drill-Down Drawer state
  const [drilldown, setDrilldown] = React.useState<DrilldownTarget | null>(null);

  // Official Reports, Expenses & Supplier Settlements state (FR-028..FR-033)
  const [reports, setReports] = React.useState<FinancialReportSummary[]>([]);
  const [selectedReport, setSelectedReport] = React.useState<FinancialReportDetail | null>(null);
  const [expenses, setExpenses] = React.useState<ExpenseItem[]>([]);
  const [totalRecordedExpenses, setTotalRecordedExpenses] = React.useState("0.00");
  const [settlements, setSettlements] = React.useState<SupplierSettlementStatement[]>([]);
  const [isLoading, setIsLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiClientError | null>(null);

  // Prepare new report modal
  const [prepareOpen, setPrepareOpen] = React.useState(false);
  const [reportType, setReportType] = React.useState<FinancialReportType>("daily");
  const [periodStart, setPeriodStart] = React.useState(todayIso);
  const [periodEnd, setPeriodEnd] = React.useState(todayIso);
  const [isPreparing, setIsPreparing] = React.useState(false);

  // Report Approval, Refresh, Revision & Export state
  const [submitConfirmOpen, setSubmitConfirmOpen] = React.useState(false);
  const [isSubmittingReport, setIsSubmittingReport] = React.useState(false);
  const [approveModalOpen, setApproveModalOpen] = React.useState(false);
  const [approvalNote, setApprovalNote] = React.useState("");
  const [isApprovingReport, setIsApprovingReport] = React.useState(false);
  const [reviseModalOpen, setReviseModalOpen] = React.useState(false);
  const [reviseReason, setReviseReason] = React.useState("");
  const [isRevisingReport, setIsRevisingReport] = React.useState(false);
  const [isRefreshingDraft, setIsRefreshingDraft] = React.useState(false);
  const [isExporting, setIsExporting] = React.useState(false);

  // Create & Void Expense modal
  const [expenseModalOpen, setExpenseModalOpen] = React.useState(false);
  const [expDate, setExpDate] = React.useState(todayIso);
  const [expCategory, setExpCategory] = React.useState<ExpenseCategory>("packaging");
  const [expDesc, setExpDesc] = React.useState("");
  const [expAmount, setExpAmount] = React.useState("");
  const [expMethod, setExpMethod] = React.useState<ExpensePaymentMethod>("cash");
  const [expVendor, setExpVendor] = React.useState("");
  const [isSavingExpense, setIsSavingExpense] = React.useState(false);
  const [voidingExpense, setVoidingExpense] = React.useState<ExpenseItem | null>(null);
  const [voidReason, setVoidReason] = React.useState("");

  // Settle / Dispute Supplier Statement modals
  const [settlingStmt, setSettlingStmt] = React.useState<SupplierSettlementStatement | null>(null);
  const [settleMethod, setSettleMethod] = React.useState<SettlementMethod>("bank_transfer_manual");
  const [settleRef, setSettleRef] = React.useState("");
  const [settleNote, setSettleNote] = React.useState("");
  const [isSettling, setIsSettling] = React.useState(false);
  const [disputingStmt, setDisputingStmt] = React.useState<SupplierSettlementStatement | null>(null);
  const [disputeReason, setDisputeReason] = React.useState("");
  const [isDisputing, setIsDisputing] = React.useState(false);

  const buildAnalyticsQuery = React.useCallback((): FinancialAnalyticsQuery => {
    return {
      mode: filters.mode,
      anchor_date: filters.mode === "custom" ? undefined : filters.anchorDate,
      period_start: filters.mode === "custom" ? filters.customStart : undefined,
      period_end: filters.mode === "custom" ? filters.customEnd : undefined,
      monthly_granularity: filters.monthlyGranularity,
      compare: filters.compare,
      category: filters.category || undefined,
      product_id: filters.productId || undefined,
      payment_method: filters.paymentMethod || undefined,
      input_source: filters.inputSource || undefined,
      stock_source: filters.stockSource || undefined,
      supplier_id: filters.supplierId || undefined,
      tx_status: filters.txStatus || undefined,
      product_sort: productSort,
      include_zero_sales: includeZeroSales,
      top_limit: 8,
    };
  }, [filters, productSort, includeZeroSales]);

  const loadAnalytics = React.useCallback(async () => {
    const seq = ++analyticsReqIdRef.current;
    setIsLoadingAnalytics(true);
    setAnalyticsError(null);
    try {
      const res = await financialService.getAnalytics(buildAnalyticsQuery());
      if (seq === analyticsReqIdRef.current) {
        if (res && Array.isArray(res.kpis)) {
          setAnalytics(res);
        } else {
          setAnalytics(null);
        }
      }
    } catch (err) {
      if (seq === analyticsReqIdRef.current) {
        setAnalyticsError(
          err instanceof ApiClientError
            ? err.userMessage
            : "Analitik interaktif belum dapat dimuat saat ini.",
        );
      }
    } finally {
      if (seq === analyticsReqIdRef.current) {
        setIsLoadingAnalytics(false);
      }
    }
  }, [buildAnalyticsQuery]);

  const loadOperational = React.useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const [repRes, expRes, setRes] = await Promise.all([
        financialService.listReports({ limit: 30, offset: 0 }),
        financialService.listExpenses({ limit: 50, offset: 0 }),
        financialService.listSettlements({ limit: 50, offset: 0 }),
      ]);
      setReports(repRes.items);
      setExpenses(expRes.items);
      setTotalRecordedExpenses(expRes.total_recorded_amount);
      setSettlements(setRes.items);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError({
              status: 0,
              code: "UNKNOWN",
              userTitle: "Gagal memuat data keuangan",
              userMessage: "Laporan keuangan belum dapat diambil dari server.",
              nextStep: "Coba muat ulang.",
              isRetryable: true,
            }),
      );
    } finally {
      setIsLoading(false);
    }
  }, []);

  const refreshEverything = React.useCallback(async () => {
    setTxRefreshToken((t) => t + 1);
    await Promise.all([loadOperational(), loadAnalytics()]);
  }, [loadOperational, loadAnalytics]);

  React.useEffect(() => {
    void loadOperational();
  }, [loadOperational]);

  React.useEffect(() => {
    void loadAnalytics();
  }, [loadAnalytics]);

  const updateFilters = React.useCallback((patch: Partial<FinancialFilterState>) => {
    setFilters((prev) => ({ ...prev, ...patch }));
  }, []);

  const resetGlobalFilters = React.useCallback(() => {
    setFilters((prev) => ({
      ...prev,
      category: "",
      productId: "",
      paymentMethod: "",
      inputSource: "",
      stockSource: "",
      supplierId: "",
      txStatus: "paid",
    }));
  }, []);

  const handleKpiClick = React.useCallback(
    (kpi: KpiDeltaItem) => {
      if (!analytics) return;
      if (kpi.key === "operating_expenses") {
        setDrilldown({
          kind: "expenses",
          title: "Rincian Pengeluaran Operasional",
          subtitle: `Catatan pengeluaran aktif (non-void) untuk ${analytics.period.label}.`,
          periodStart: analytics.period.period_start,
          periodEnd: analytics.period.period_end,
        });
        return;
      }
      if (kpi.key === "cogs") {
        setDrilldown({
          kind: "transactions",
          title: "Transaksi Barang Milik Toko (COGS)",
          subtitle:
            "Transaksi lunas yang mengandung batch milik toko (HPP dihitung dari unit_cost FEFO).",
          stockSource: "store_owned",
          txStatus: "paid",
        });
        return;
      }
      setDrilldown({
        kind: "transactions",
        title: `Drill-Down: ${kpi.label}`,
        subtitle: `Transaksi terverifikasi yang membentuk ${kpi.label} pada ${analytics.period.label}.`,
        txStatus: "paid",
      });
    },
    [analytics],
  );

  const handleExportAnalytics = async (format: ReportExportFormat) => {
    setIsExportingAnalytics(true);
    try {
      const q = buildAnalyticsQuery();
      const { blob, filename } = await financialService.exportAnalyticsBlob(format, {
        mode: q.mode,
        anchor_date: q.anchor_date,
        period_start: q.period_start,
        period_end: q.period_end,
        monthly_granularity: q.monthly_granularity,
        compare: q.compare,
        category: q.category,
        product_id: q.product_id,
        payment_method: q.payment_method,
        input_source: q.input_source,
        stock_source: q.stock_source,
        supplier_id: q.supplier_id,
        product_sort: q.product_sort,
      });
      const fallbackName = `kulakan-analytics-${filters.mode}-${todayIso}.${format}`;
      triggerBlobDownload(blob, filename ?? fallbackName);
      pushToast({
        tone: "success",
        title: `Ekspor analitik ${format.toUpperCase()} berhasil`,
        message: "Angka ekspor cocok 100% dengan periode dan filter aktif di dashboard.",
      });
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal mengekspor analitik",
        message: apiErr?.userMessage ?? "Coba lagi beberapa saat.",
      });
    } finally {
      setIsExportingAnalytics(false);
    }
  };

  // ---- Existing FR-028..FR-033 Handlers ----

  const openReportDetail = async (reportId: string) => {
    try {
      const detail = await financialService.getReport(reportId);
      setSelectedReport(detail);
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal memuat detail laporan",
        message: apiErr?.userMessage ?? "Coba kembali.",
      });
    }
  };

  const handlePrepareReport = async () => {
    setIsPreparing(true);
    try {
      const created = await financialService.prepareReport({
        report_type: reportType,
        period_start: periodStart,
        period_end: periodEnd,
        idempotency_key: `ui-rep-${reportType}-${periodStart}-${periodEnd}-${Date.now()}`,
      });
      pushToast({
        tone: "success",
        title: "Laporan operasional disusun",
        message: `${created.report_number} siap diperiksa sebelum diajukan untuk persetujuan.`,
      });
      setPrepareOpen(false);
      setSelectedReport(created);
      await refreshEverything();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menyusun laporan",
        message: apiErr?.userMessage ?? "Periksa rentang tanggal periode.",
      });
    } finally {
      setIsPreparing(false);
    }
  };

  const handleRefreshDraft = async (reportId: string) => {
    setIsRefreshingDraft(true);
    try {
      const updated = await financialService.refreshReport(reportId);
      setSelectedReport(updated);
      pushToast({
        tone: "info",
        title: "Draft laporan dihitung ulang",
        message: "Snapshot diperbarui mengikuti transaksi dan pengeluaran terbaru.",
      });
      await refreshEverything();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menghitung ulang draft",
        message: apiErr?.userMessage ?? "Hanya laporan draft/menunggu persetujuan yang dapat dihitung ulang.",
      });
    } finally {
      setIsRefreshingDraft(false);
    }
  };

  const handleSubmitReport = async (reportId: string) => {
    setIsSubmittingReport(true);
    try {
      const updated = await financialService.submitForApproval(reportId);
      setSelectedReport(updated);
      setSubmitConfirmOpen(false);
      pushToast({
        tone: "info",
        title: "Laporan diajukan ke Pemilik Toko",
        message: "Notifikasi permintaan persetujuan telah dikirim.",
      });
      await refreshEverything();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal mengajukan laporan",
        message: apiErr?.userMessage ?? "Coba lagi.",
      });
    } finally {
      setIsSubmittingReport(false);
    }
  };

  const handleApproveReport = async () => {
    if (!selectedReport) return;
    setIsApprovingReport(true);
    try {
      const approved = await financialService.approveReport(selectedReport.id, {
        approval_note: approvalNote.trim() || undefined,
        acknowledge_unresolved_warnings: selectedReport.has_unresolved_issues,
      });
      setSelectedReport(approved);
      setApproveModalOpen(false);
      setApprovalNote("");
      pushToast({
        tone: "success",
        title: "Laporan disetujui secara resmi",
        message: "Statement bagi hasil pemasok kini berstatus Siap Diselesaikan.",
      });
      await refreshEverything();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Persetujuan ditolak",
        message: apiErr?.userMessage ?? "Hanya Pemilik Toko yang dapat menyetujui laporan.",
      });
    } finally {
      setIsApprovingReport(false);
    }
  };

  const handleReviseReport = async () => {
    if (!selectedReport || reviseReason.trim().length < 5) return;
    setIsRevisingReport(true);
    try {
      const revised = await financialService.reviseReport(selectedReport.id, reviseReason.trim());
      setSelectedReport(revised);
      setReviseModalOpen(false);
      setReviseReason("");
      pushToast({
        tone: "info",
        title: `Revisi v${revised.version} dibuat`,
        message: "Laporan sebelumnya ditandai Digantikan dan jejak audit tersimpan.",
      });
      await refreshEverything();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal membuat revisi laporan",
        message: apiErr?.userMessage ?? "Hanya Pemilik Toko yang dapat merevisi laporan disetujui.",
      });
    } finally {
      setIsRevisingReport(false);
    }
  };

  const handleExportReport = async (report: FinancialReportSummary, format: ReportExportFormat) => {
    setIsExporting(true);
    try {
      const { blob, filename } = await financialService.exportReportBlob(report.id, format);
      triggerBlobDownload(blob, filename ?? `${report.report_number}.${format}`);
      pushToast({
        tone: "success",
        title: `Ekspor ${format.toUpperCase()} berhasil`,
        message: "Angka di dokumen sama persis dengan laporan backend.",
      });
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal mengekspor laporan",
        message: apiErr?.userMessage ?? "Coba lagi.",
      });
    } finally {
      setIsExporting(false);
    }
  };

  const handleCreateExpense = async () => {
    if (!expDesc.trim() || !expAmount || Number(expAmount) <= 0) return;
    setIsSavingExpense(true);
    try {
      await financialService.createExpense({
        expense_date: expDate,
        category: expCategory,
        description: expDesc.trim(),
        amount: Number(expAmount).toFixed(2),
        payment_method: expMethod,
        vendor_name: expVendor.trim() || null,
        idempotency_key: `ui-exp-${Date.now()}`,
      });
      pushToast({ tone: "success", title: "Pengeluaran operasional dicatat" });
      setExpenseModalOpen(false);
      setExpDesc("");
      setExpAmount("");
      setExpVendor("");
      await refreshEverything();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal mencatat pengeluaran",
        message: apiErr?.userMessage ?? "Periksa isian nominal dan tanggal.",
      });
    } finally {
      setIsSavingExpense(false);
    }
  };

  const handleVoidExpense = async () => {
    if (!voidingExpense || voidReason.trim().length < 3) return;
    try {
      await financialService.voidExpense(voidingExpense.id, voidReason.trim());
      pushToast({ tone: "info", title: "Pengeluaran dibatalkan (void)" });
      setVoidingExpense(null);
      setVoidReason("");
      await refreshEverything();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal membatalkan pengeluaran",
        message: apiErr?.userMessage ?? "Coba lagi.",
      });
    }
  };

  const handleSettleStatement = async () => {
    if (!settlingStmt) return;
    setIsSettling(true);
    try {
      await financialService.markSettlementSettled(settlingStmt.id, {
        settlement_method: settleMethod,
        settlement_reference: settleRef.trim() || undefined,
        settlement_note: settleNote.trim() || undefined,
      });
      pushToast({
        tone: "success",
        title: "Pelunasan bagi hasil pemasok tercatat",
        message: `${settlingStmt.statement_number} kini berstatus Lunas.`,
      });
      setSettlingStmt(null);
      setSettleRef("");
      setSettleNote("");
      await refreshEverything();
      if (selectedReport) await openReportDetail(selectedReport.id);
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal mencatat pelunasan",
        message: apiErr?.userMessage ?? "Pastikan laporan telah disetujui Pemilik Toko.",
      });
    } finally {
      setIsSettling(false);
    }
  };

  const handleDisputeStatement = async () => {
    if (!disputingStmt || disputeReason.trim().length < 5) return;
    setIsDisputing(true);
    try {
      await financialService.markSettlementDisputed(disputingStmt.id, disputeReason.trim());
      pushToast({
        tone: "info",
        title: "Statement ditandai sengketa",
        message: `${disputingStmt.statement_number} menunggu tinjauan rekonsiliasi.`,
      });
      setDisputingStmt(null);
      setDisputeReason("");
      await refreshEverything();
      if (selectedReport) await openReportDetail(selectedReport.id);
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menandai sengketa",
        message: apiErr?.userMessage ?? "Coba lagi.",
      });
    } finally {
      setIsDisputing(false);
    }
  };

  const openPrepareWithActivePeriod = () => {
    if (analytics) {
      setPeriodStart(analytics.period.period_start);
      setPeriodEnd(analytics.period.period_end);
      setReportType(
        analytics.period.mode === "daily" ||
          analytics.period.mode === "weekly" ||
          analytics.period.mode === "monthly"
          ? analytics.period.mode
          : "custom",
      );
    }
    setPrepareOpen(true);
  };

  const reportColumns: DataTableColumn<FinancialReportSummary>[] = [
    {
      key: "number",
      header: "Laporan & Periode",
      render: (row) => (
        <div>
          <p className="font-mono text-sm font-semibold">{row.report_number}</p>
          <p className="text-xs text-text-secondary">
            {formatDateID(row.period_start)} – {formatDateID(row.period_end)} &middot; v{row.version}
          </p>
        </div>
      ),
    },
    {
      key: "net_sales",
      header: "Penjualan Bersih",
      numeric: true,
      render: (row) => <CurrencyDisplay amount={row.net_sales} />,
    },
    {
      key: "net_profit",
      header: "Est. Laba Bersih",
      numeric: true,
      render: (row) => <CurrencyDisplay amount={row.estimated_net_profit} />,
    },
    {
      key: "status",
      header: "Status",
      render: (row) => {
        const st = REPORT_STATUS_META[row.status];
        return <StatusBadge tone={st.tone} label={st.label} />;
      },
    },
    {
      key: "actions",
      header: "Tindakan",
      align: "right",
      render: (row) => (
        <div className="flex justify-end gap-1.5">
          <Button variant="outline" size="sm" onClick={() => void openReportDetail(row.id)}>
            Detail
          </Button>
          <Button
            variant="ghost"
            size="sm"
            disabled={isExporting}
            onClick={() => void handleExportReport(row, "csv")}
          >
            CSV
          </Button>
          <Button
            variant="ghost"
            size="sm"
            disabled={isExporting}
            onClick={() => void handleExportReport(row, "pdf")}
          >
            PDF
          </Button>
        </div>
      ),
    },
  ];

  const expenseColumns: DataTableColumn<ExpenseItem>[] = [
    {
      key: "desc",
      header: "Pengeluaran",
      render: (row) => (
        <div>
          <p className="font-semibold text-text-primary">{row.description}</p>
          <p className="text-xs text-text-muted">
            {EXPENSE_CATEGORY_LABELS[row.category]} &middot; {formatDateID(row.expense_date)}
            {row.vendor_name ? ` · ${row.vendor_name}` : ""}
          </p>
        </div>
      ),
    },
    {
      key: "amount",
      header: "Nominal",
      numeric: true,
      render: (row) => <CurrencyDisplay amount={row.amount} />,
    },
    {
      key: "status",
      header: "Status",
      render: (row) => (
        <StatusBadge
          tone={row.status === "recorded" ? "success" : "neutral"}
          label={row.status === "recorded" ? "Tercatat" : "Dibatalkan"}
        />
      ),
    },
    {
      key: "actions",
      header: "Tindakan",
      align: "right",
      render: (row) =>
        canManageExpenses && row.status === "recorded" ? (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              setVoidingExpense(row);
              setVoidReason("");
            }}
            className="text-danger hover:bg-danger-soft"
            leftIcon={<Trash2 className="h-3.5 w-3.5" />}
          >
            Void
          </Button>
        ) : (
          <span className="text-xs text-text-muted">-</span>
        ),
    },
  ];

  const settlementColumns: DataTableColumn<SupplierSettlementStatement>[] = [
    {
      key: "supplier",
      header: "Pemasok & Statement",
      render: (row) => (
        <div>
          <p className="font-semibold text-text-primary">
            {row.supplier_name ?? row.supplier_id}
          </p>
          <p className="font-mono text-xs text-text-muted">
            {row.statement_number} &middot; {formatDateID(row.period_start)} –{" "}
            {formatDateID(row.period_end)}
          </p>
        </div>
      ),
    },
    {
      key: "sales",
      header: "Penjualan Konsinyasi",
      numeric: true,
      render: (row) => (
        <div>
          <CurrencyDisplay amount={row.net_consignment_sales} />
          <p className="text-[11px] text-text-muted">
            {formatNumber(row.consignment_units_sold)} unit terjual
          </p>
        </div>
      ),
    },
    {
      key: "entitlement",
      header: "Hak Pemasok / Komisi Toko",
      numeric: true,
      render: (row) => (
        <div>
          <CurrencyDisplay amount={row.supplier_entitlement_amount} className="text-primary" />
          <p className="text-[11px] text-text-muted">
            Komisi: <CurrencyDisplay amount={row.store_commission_amount} className="font-normal" />
          </p>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (row) => (
        <StatusBadge
          tone={
            row.status === "settled"
              ? "success"
              : row.status === "ready_for_settlement"
                ? "info"
                : row.status === "disputed"
                  ? "danger"
                  : "neutral"
          }
          label={
            row.status === "settled"
              ? "Lunas"
              : row.status === "ready_for_settlement"
                ? "Siap Bayar"
                : row.status === "disputed"
                  ? "Sengketa"
                  : "Draft"
          }
        />
      ),
    },
    {
      key: "actions",
      header: "Tindakan",
      align: "right",
      render: (row) =>
        canApprove && row.status === "ready_for_settlement" ? (
          <div className="flex justify-end gap-1.5">
            <Button
              variant="ghost"
              size="sm"
              className="text-danger hover:bg-danger-soft"
              onClick={() => {
                setDisputingStmt(row);
                setDisputeReason("");
              }}
            >
              Sengketa
            </Button>
            <Button
              variant="primary"
              size="sm"
              onClick={() => setSettlingStmt(row)}
              leftIcon={<HandCoins className="h-3.5 w-3.5" />}
            >
              Catat Bayar
            </Button>
          </div>
        ) : (
          <span className="text-xs text-text-muted">-</span>
        ),
    },
  ];

  const showOfficialReportsBlock = tab === "overview" || tab === "reports";

  const selectedReportPanel =
    selectedReport && showOfficialReportsBlock ? (
      <Card padding="lg" className="border-primary-border">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="font-mono text-lg font-bold">{selectedReport.report_number}</h2>
              <StatusBadge
                tone={REPORT_STATUS_META[selectedReport.status].tone}
                label={REPORT_STATUS_META[selectedReport.status].label}
              />
              <Badge tone="neutral">Versi {selectedReport.version}</Badge>
            </div>
            <p className="mt-1 text-xs text-text-secondary">
              Periode {formatDateID(selectedReport.period_start)} s.d.{" "}
              {formatDateID(selectedReport.period_end)} &middot;{" "}
              {formatNumber(selectedReport.verified_transaction_count)} transaksi terverifikasi
              {selectedReport.approved_at
                ? ` · Disetujui ${formatDateTimeID(selectedReport.approved_at)}`
                : ""}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={isExporting}
              onClick={() => void handleExportReport(selectedReport, "csv")}
              leftIcon={<Download className="h-4 w-4" />}
            >
              CSV
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={isExporting}
              onClick={() => void handleExportReport(selectedReport, "pdf")}
              leftIcon={<Download className="h-4 w-4" />}
            >
              PDF
            </Button>
            {selectedReport.status === "draft" || selectedReport.status === "pending_approval" ? (
              <Button
                variant="outline"
                size="sm"
                isLoading={isRefreshingDraft}
                onClick={() => void handleRefreshDraft(selectedReport.id)}
                leftIcon={<RotateCcw className="h-3.5 w-3.5" />}
              >
                Hitung Ulang
              </Button>
            ) : null}
            {selectedReport.status === "draft" ? (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setSubmitConfirmOpen(true)}
                leftIcon={<Send className="h-4 w-4" />}
              >
                Ajukan Persetujuan
              </Button>
            ) : null}
            {canApprove &&
            (selectedReport.status === "draft" ||
              selectedReport.status === "pending_approval") ? (
              <Button
                variant="primary"
                size="sm"
                onClick={() => setApproveModalOpen(true)}
                leftIcon={<CheckCircle2 className="h-4 w-4" />}
              >
                Setujui Laporan
              </Button>
            ) : null}
            {canApprove && selectedReport.status === "approved" ? (
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setReviseReason("");
                  setReviseModalOpen(true);
                }}
                leftIcon={<History className="h-3.5 w-3.5" />}
              >
                Revisi Laporan
              </Button>
            ) : null}
            <Button variant="ghost" size="sm" onClick={() => setSelectedReport(null)}>
              Tutup
            </Button>
          </div>
        </div>

        {selectedReport.data_quality_warnings.length > 0 ? (
          <Alert
            tone="warning"
            title="Peringatan Kualitas Data"
            message={selectedReport.data_quality_warnings.map((w) => w.message).join(" • ")}
            className="mt-4"
          />
        ) : null}

        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="kulakan-card-interactive rounded-2xl border border-primary-border bg-primary-soft p-3.5">
            <p className="text-xs text-on-primary-container">Penjualan Bersih</p>
            <p className="mt-1 text-lg font-bold text-primary">
              <CurrencyDisplay amount={selectedReport.net_sales} />
            </p>
            <p className="text-[11px] text-text-secondary">
              Bruto:{" "}
              <CurrencyDisplay amount={selectedReport.gross_sales} className="font-normal" />
            </p>
          </div>
          <div className="kulakan-card-interactive rounded-2xl border border-border bg-surface-subtle p-3.5">
            <p className="text-xs text-text-muted">HPP / COGS &amp; Laba Kotor</p>
            <p className="mt-1 text-lg font-bold text-text-primary">
              <CurrencyDisplay amount={selectedReport.gross_profit} />
            </p>
            <p className="text-[11px] text-text-secondary">
              COGS Milik Toko:{" "}
              <CurrencyDisplay amount={selectedReport.store_owned_cogs} className="font-normal" />
            </p>
          </div>
          <div className="kulakan-card-interactive kulakan-card-pop-coral rounded-2xl border border-secondary-border bg-secondary-soft p-3.5">
            <p className="text-xs text-on-secondary-container">Hak Bagi Hasil Pemasok</p>
            <p className="mt-1 text-lg font-bold text-text-primary">
              <CurrencyDisplay amount={selectedReport.supplier_entitlement_total} />
            </p>
            <p className="text-[11px] text-text-secondary">
              Komisi Toko:{" "}
              <CurrencyDisplay
                amount={selectedReport.store_consignment_commission}
                className="font-normal"
              />
            </p>
          </div>
          <div className="kulakan-card-interactive rounded-2xl border border-success-border bg-success-soft p-3.5">
            <p className="text-xs text-success">Estimasi Laba Bersih</p>
            <p className="mt-1 text-lg font-bold text-success">
              <CurrencyDisplay amount={selectedReport.estimated_net_profit} />
            </p>
            <p className="text-[11px] text-text-secondary">
              Biaya Ops:{" "}
              <CurrencyDisplay
                amount={selectedReport.total_operating_expenses}
                className="font-normal"
              />
            </p>
          </div>
        </div>

        <div className="mt-4 rounded-2xl border border-border bg-surface-subtle/50 p-4">
          <p className="mb-3 text-xs font-semibold uppercase tracking-wide text-text-muted">
            Visualisasi Komposisi Laporan (Data Resmi Backend)
          </p>
          <InteractiveBarChart
            items={[
              {
                id: "net_sales",
                label: "Penjualan Bersih",
                value: Number(selectedReport.net_sales) || 0,
                displayValue: formatCurrencyIDR(selectedReport.net_sales),
                color: KULAKAN_COLORS.primary,
              },
              {
                id: "gross_profit",
                label: "Laba Kotor",
                value: Number(selectedReport.gross_profit) || 0,
                displayValue: formatCurrencyIDR(selectedReport.gross_profit),
                color: KULAKAN_COLORS.primaryLight,
              },
              {
                id: "cogs",
                label: "HPP / COGS Milik Toko",
                value: Number(selectedReport.store_owned_cogs) || 0,
                displayValue: formatCurrencyIDR(selectedReport.store_owned_cogs),
                color: KULAKAN_COLORS.textSecondary,
              },
              {
                id: "entitlement",
                label: "Hak Bagi Hasil Pemasok",
                value: Number(selectedReport.supplier_entitlement_total) || 0,
                displayValue: formatCurrencyIDR(selectedReport.supplier_entitlement_total),
                color: KULAKAN_COLORS.secondary,
              },
              {
                id: "expenses",
                label: "Biaya Operasional",
                value: Number(selectedReport.total_operating_expenses) || 0,
                displayValue: formatCurrencyIDR(selectedReport.total_operating_expenses),
                color: KULAKAN_COLORS.warning,
              },
              {
                id: "net_profit",
                label: "Estimasi Laba Bersih",
                value: Number(selectedReport.estimated_net_profit) || 0,
                displayValue: formatCurrencyIDR(selectedReport.estimated_net_profit),
                color:
                  (Number(selectedReport.estimated_net_profit) || 0) < 0
                    ? KULAKAN_COLORS.danger
                    : KULAKAN_COLORS.success,
              },
            ]}
          />
        </div>

        {selectedReport.revisions.length > 0 ? (
          <div className="mt-4 rounded-2xl border border-border-subtle bg-surface-subtle/35 p-3.5">
            <p className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-text-muted">
              Jejak Audit &amp; Persetujuan ({selectedReport.revisions.length})
            </p>
            <div className="flex flex-col gap-1.5 text-xs">
              {selectedReport.revisions.slice(0, 5).map((rev) => (
                <div
                  key={rev.id}
                  className="flex flex-wrap items-center justify-between gap-2 text-text-secondary"
                >
                  <span>
                    <strong className="font-mono text-text-primary">{rev.action}</strong>
                    {rev.reason ? ` — ${rev.reason}` : ""}
                  </span>
                  <span className="text-[11px] tabular-nums text-text-muted">
                    {formatDateTimeID(rev.created_at)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        ) : null}

        <Alert
          tone="info"
          title="Catatan Pelaporan Operasional"
          message={selectedReport.operational_disclaimer}
          className="mt-4"
        />
      </Card>
    ) : null;

  const navTabs: Array<{
    key: ReportsTabKey;
    label: string;
    icon: React.ComponentType<{ className?: string }>;
  }> = [
    { key: "overview", label: "Ringkasan BI", icon: BarChart3 },
    { key: "sales_products", label: "Penjualan & Produk", icon: ShoppingBag },
    { key: "payments_expenses", label: "Pembayaran & Beban", icon: CreditCard },
    { key: "consignment", label: "Konsinyasi", icon: Handshake },
    { key: "transactions", label: "Rincian Transaksi", icon: ListChecks },
    { key: "reports", label: `Laporan Resmi (${reports.length})`, icon: FileBarChart2 },
    { key: "expenses", label: `Pengeluaran (${expenses.length})`, icon: ReceiptText },
    { key: "settlements", label: `Bagi Hasil (${settlements.length})`, icon: HandCoins },
  ];

  const isAnalyticsTab =
    tab === "overview" ||
    tab === "sales_products" ||
    tab === "payments_expenses" ||
    tab === "consignment";

  return (
    <div className="flex flex-col gap-5">
      {/* Header with Filtered Analytics Export + Operational Actions */}
      <PageHeader
        title="Laporan Keuangan & Analitik"
        description="Ringkasan omzet, pengeluaran, estimasi laba, konsinyasi, dan ekspor periode."
        breadcrumbs={[{ label: "Kulakan" }, { label: "Laporan Keuangan" }]}
        actions={
          <>
            {/* Compact Phone Action Bar */}
            <div className="flex w-full items-center gap-2 md:hidden">
              <Button
                variant="primary"
                size="sm"
                fullWidth
                className="flex-1"
                onClick={openPrepareWithActivePeriod}
                leftIcon={<FileBarChart2 className="h-4 w-4" />}
              >
                Susun Laporan
              </Button>
              <DropdownMenu
                triggerLabel="Menu ekspor dan aksi laporan"
                align="right"
                items={[
                  ...(canManageExpenses
                    ? [
                        {
                          id: "rep-expense",
                          label: "Catat Pengeluaran",
                          icon: <Plus className="h-4 w-4 text-primary" />,
                          onSelect: () => setExpenseModalOpen(true),
                        },
                      ]
                    : []),
                  {
                    id: "rep-csv",
                    label: "Ekspor Analitik CSV",
                    icon: <FileSpreadsheet className="h-4 w-4 text-text-secondary" />,
                    disabled: isExportingAnalytics,
                    onSelect: () => {
                      void handleExportAnalytics("csv");
                    },
                  },
                  {
                    id: "rep-pdf",
                    label: "Ekspor Analitik PDF",
                    icon: <Download className="h-4 w-4 text-text-secondary" />,
                    disabled: isExportingAnalytics,
                    onSelect: () => {
                      void handleExportAnalytics("pdf");
                    },
                  },
                ]}
                trigger={
                  <span className="inline-flex h-10 items-center gap-1 rounded-full border-2 border-border bg-surface px-3.5 text-xs font-bold text-text-primary shadow-xs">
                    <MoreHorizontal className="h-4 w-4" aria-hidden="true" />
                    <span>Ekspor</span>
                  </span>
                }
              />
            </div>

            {/* Desktop Full Action Row */}
            <div className="hidden flex-wrap items-center gap-2 md:flex">
              <Button
                variant="outline"
                size="sm"
                disabled={isExportingAnalytics}
                onClick={() => void handleExportAnalytics("csv")}
                leftIcon={<FileSpreadsheet className="h-4 w-4" />}
              >
                Ekspor Analitik CSV
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={isExportingAnalytics}
                onClick={() => void handleExportAnalytics("pdf")}
                leftIcon={<Download className="h-4 w-4" />}
              >
                Ekspor Analitik PDF
              </Button>
              {canManageExpenses ? (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setExpenseModalOpen(true)}
                  leftIcon={<Plus className="h-4 w-4" />}
                >
                  Catat Pengeluaran
                </Button>
              ) : null}
              <Button
                variant="primary"
                size="sm"
                onClick={openPrepareWithActivePeriod}
                leftIcon={<FileBarChart2 className="h-4 w-4" />}
              >
                Susun Laporan Periode
              </Button>
            </div>
          </>
        }
      />

      {/* Global Synchronized Period Selector, Comparison & BI Filter Toolbar */}
      <FinancialFilterToolbar
        filters={filters}
        onChange={updateFilters}
        onResetFilters={resetGlobalFilters}
        options={analytics?.filter_options}
        periodInfo={analytics?.period}
        isLoading={isLoadingAnalytics}
      />

      {/* Synchronized Status Strip + Warnings */}
      {analytics && analytics.warnings.length > 0 ? (
        <Alert
          tone="warning"
          title={`Catatan Kualitas Data (${analytics.warnings.length})`}
          message={analytics.warnings.map((w) => w.message).join(" • ")}
        />
      ) : null}

      {/* 8 Global Financial KPI Cards (always synced to active period & filters) */}
      <FinancialKpiGrid
        analytics={analytics}
        isLoading={isLoadingAnalytics}
        onSelectKpi={handleKpiClick}
      />

      {/* Non-blocking Analytics Error Notice (never hides official reports/approval table) */}
      {analyticsError && !analytics && !isLoadingAnalytics ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-warning-border bg-warning-soft/50 px-4 py-2.5 text-xs text-text-secondary">
          <span className="inline-flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0 text-warning" />
            <span>{analyticsError}</span>
          </span>
          <Button variant="outline" size="sm" onClick={() => void loadAnalytics()}>
            Muat Ulang Analitik
          </Button>
        </div>
      ) : null}

      {/* View Switcher & Refresh Metadata (Dropdown Picker on Phone, Pills on Desktop) */}
      <div className="flex flex-col gap-2.5 md:flex-row md:flex-wrap md:items-center md:justify-between">
        {/* Phone Compact Dropdown Selector */}
        <div className="flex items-center gap-2 md:hidden">
          {(() => {
            const activeNav = navTabs.find((t) => t.key === tab) ?? navTabs[0];
            const ActiveIcon = activeNav?.icon ?? BarChart3;
            const mobileReportTabItems: DropdownMenuItem[] = navTabs.map(
              ({ key, label, icon: Icon }) => ({
                id: `rep-tab-${key}`,
                label,
                icon: <Icon className="h-4 w-4 text-text-secondary" />,
                active: tab === key,
                onSelect: () => setTab(key),
              }),
            );
            return (
              <DropdownMenu
                fullWidth
                align="left"
                triggerLabel="Pilih tampilan laporan"
                items={mobileReportTabItems}
                header={
                  <p className="text-[11px] font-bold uppercase tracking-wider text-text-muted">
                    Bagian Laporan
                  </p>
                }
                trigger={
                  <span className="flex min-h-10 w-full items-center justify-between gap-2 rounded-full border-2 border-primary-outline bg-primary px-4 text-xs font-bold text-primary-foreground shadow-xs">
                    <span className="inline-flex min-w-0 items-center gap-2">
                      <ActiveIcon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                      <span className="truncate">{activeNav?.label}</span>
                    </span>
                    <ChevronDown className="h-4 w-4 shrink-0" aria-hidden="true" />
                  </span>
                }
              />
            );
          })()}
          <Button
            variant="outline"
            size="sm"
            aria-label="Segarkan laporan"
            isLoading={isLoading || isLoadingAnalytics}
            onClick={() => void refreshEverything()}
            className="w-10 shrink-0 px-0"
            leftIcon={
              !(isLoading || isLoadingAnalytics) ? <RefreshCw className="h-4 w-4" /> : undefined
            }
          />
        </div>

        {/* Desktop Pill Tabs */}
        <div
          role="tablist"
          aria-label="Navigasi tampilan laporan keuangan"
          className="hidden flex-wrap gap-1.5 md:flex"
        >
          {navTabs.map(({ key, label, icon: Icon }) => {
            const active = tab === key;
            return (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setTab(key)}
                className={cn(
                  "inline-flex min-h-9 items-center gap-1.5 rounded-full border-2 px-3.5 text-xs font-semibold transition-all cursor-pointer",
                  active
                    ? "border-primary-outline bg-primary text-primary-foreground shadow-xs"
                    : "border-border bg-surface text-text-secondary hover:border-primary hover:bg-primary-soft hover:text-primary",
                )}
              >
                <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span>{label}</span>
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {analytics ? (
            <span className="inline-flex items-center gap-1 text-[11px] tabular-nums text-text-muted">
              <Clock className="h-3 w-3" />
              Diperbarui {formatDateTimeID(analytics.generated_at)}
            </span>
          ) : null}
          {isExporting || isExportingAnalytics ? (
            <InlineLoader label="Menyiapkan berkas..." />
          ) : null}
          {(isLoading || isLoadingAnalytics) && (analytics || reports.length > 0) ? (
            <InlineLoader label="Menyegarkan..." />
          ) : null}
          <Button
            variant="ghost"
            size="sm"
            className="hidden md:inline-flex"
            isLoading={isLoading || isLoadingAnalytics}
            onClick={() => void refreshEverything()}
            leftIcon={<RefreshCw className="h-3.5 w-3.5" />}
          >
            Muat Ulang
          </Button>
        </div>
      </div>

      {/* Selected Official Report Detail Panel */}
      {selectedReportPanel}

      {/* BI Analytics Views */}
      {isAnalyticsTab && isLoadingAnalytics && !analytics ? (
        <ReportsSkeleton includeHeader={false} />
      ) : null}

      {tab === "overview" && analytics ? (
        <OverviewAnalyticsView
          analytics={analytics}
          onDrilldown={setDrilldown}
          onJumpTab={(nextTab) => setTab(nextTab)}
        />
      ) : null}

      {tab === "sales_products" && analytics ? (
        <SalesProductsAnalyticsView
          analytics={analytics}
          productSort={productSort}
          onChangeProductSort={setProductSort}
          includeZeroSales={includeZeroSales}
          onToggleIncludeZeroSales={setIncludeZeroSales}
          onDrilldown={setDrilldown}
        />
      ) : null}

      {tab === "payments_expenses" && analytics ? (
        <PaymentsExpensesAnalyticsView analytics={analytics} onDrilldown={setDrilldown} />
      ) : null}

      {tab === "consignment" && analytics ? (
        <ConsignmentAnalyticsView analytics={analytics} onDrilldown={setDrilldown} />
      ) : null}

      {tab === "transactions" ? (
        <DetailedTransactionsView filters={filters} refreshToken={txRefreshToken} />
      ) : null}

      {/* Operational Errors */}
      {error ? (
        <ErrorState
          title={error.userTitle}
          description={error.userMessage}
          onRetry={() => void loadOperational()}
        />
      ) : null}

      {/* Official Stored Reports & Approval Workflow (shown at bottom of Ringkasan BI & on Laporan Resmi tab) */}
      {showOfficialReportsBlock &&
      !(isLoading && !error && reports.length === 0 && expenses.length === 0 && settlements.length === 0) ? (
        <div className="flex flex-col gap-4">
          {tab === "reports" && reports.length >= 2 ? (
            <Card interactive>
              <CardHeader>
                <CardTitle>Perbandingan Omzet Laporan Tersimpan</CardTitle>
                <CardDescription>
                  Menampilkan hingga 6 laporan periode terakhir yang telah disusun backend.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <InteractiveBarChart
                  items={reports.slice(0, 6).map((r) => ({
                    id: r.id,
                    label: `${r.report_number} (${formatDateID(r.period_start)})`,
                    value: Number(r.net_sales) || 0,
                    displayValue: formatCurrencyIDR(r.net_sales),
                    subLabel: `Laba est. ${formatCurrencyIDR(r.estimated_net_profit)}`,
                    color:
                      r.status === "approved"
                        ? KULAKAN_COLORS.primary
                        : r.status === "pending_approval"
                          ? KULAKAN_COLORS.secondary
                          : KULAKAN_COLORS.primaryLight,
                  }))}
                />
              </CardContent>
            </Card>
          ) : null}

          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <CardTitle>Rekapitulasi &amp; Persetujuan Laporan</CardTitle>
                  <CardDescription>
                    Laporan periode tersimpan untuk verifikasi, persetujuan, dan ekspor.
                  </CardDescription>
                </div>
                <Badge tone="neutral">{formatNumber(reports.length)} laporan</Badge>
              </div>
            </CardHeader>
            <CardContent>
              <DataTable
                columns={reportColumns}
                data={reports}
                rowKey={(r) => r.id}
                caption="Daftar laporan keuangan operasional"
                isLoading={isLoading}
                emptyState={
                  <EmptyState
                    title="Belum ada laporan keuangan resmi"
                    description="Klik 'Susun Laporan Periode' untuk mengunci snapshot penjualan, estimasi laba, dan hak bagi hasil pemasok."
                  />
                }
              />
            </CardContent>
          </Card>
        </div>
      ) : null}

      {/* Expenses Operational Management Tab */}
      {tab === "expenses" &&
      !(isLoading && !error && reports.length === 0 && expenses.length === 0 && settlements.length === 0) ? (
        <div className="flex flex-col gap-4">
          <Card variant="tonal-yellow" padding="sm">
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold text-on-secondary-container">
                Total Pengeluaran Tercatat (Aktif)
              </span>
              <span className="text-lg font-bold">
                <CurrencyDisplay amount={totalRecordedExpenses} />
              </span>
            </div>
          </Card>
          <DataTable
            columns={expenseColumns}
            data={expenses}
            rowKey={(e) => e.id}
            caption="Daftar pengeluaran operasional toko"
            isLoading={isLoading}
            emptyState={
              <EmptyState
                title="Belum ada pengeluaran tercatat"
                description="Catat pengeluaran operasional seperti kemasan, listrik, atau transportasi."
              />
            }
          />
        </div>
      ) : null}

      {/* Supplier Settlements Management Tab */}
      {tab === "settlements" &&
      !(isLoading && !error && reports.length === 0 && expenses.length === 0 && settlements.length === 0) ? (
        <DataTable
          columns={settlementColumns}
          data={settlements}
          rowKey={(s) => s.id}
          caption="Daftar rekonsiliasi & settlement bagi hasil pemasok"
          isLoading={isLoading}
          emptyState={
            <EmptyState
              title="Belum ada statement bagi hasil"
              description="Statement pemasok dibuat otomatis saat laporan periode disusun dari penjualan konsinyasi."
            />
          }
        />
      ) : null}

      {/* Subtle BI Operational Scope Footer */}
      {analytics ? (
        <p className="text-center text-[11px] text-text-muted">
          Zona waktu operasional: <strong>{analytics.timezone}</strong> &middot; Hanya transaksi
          berstatus lunas &amp; terverifikasi yang dihitung sebagai pendapatan. Estimasi laba bersih
          digunakan untuk analisis operasional manajemen.
        </p>
      ) : null}

      {/* Interactive Drill-Down Slide-Over Drawer */}
      <FinancialDrilldownDrawer
        target={drilldown}
        baseFilters={filters}
        onClose={() => setDrilldown(null)}
        onApplyGlobalFilter={(patch) => {
          updateFilters(patch);
          pushToast({
            tone: "info",
            title: "Filter global diperbarui",
            message: "Seluruh KPI dan grafik telah disinkronkan.",
          });
        }}
      />

      {/* Prepare Report Modal */}
      <Modal
        open={prepareOpen}
        onClose={() => setPrepareOpen(false)}
        title="Susun Laporan Keuangan Periode"
        size="sm"
        footer={
          <>
            <Button variant="outline" onClick={() => setPrepareOpen(false)}>
              Batal
            </Button>
            <Button
              variant="primary"
              isLoading={isPreparing}
              onClick={() => void handlePrepareReport()}
            >
              Susun Laporan
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3.5">
          <Select
            label="Jenis Laporan"
            value={reportType}
            onChange={(e) => setReportType(e.target.value as FinancialReportType)}
            options={[
              { value: "daily", label: "Harian" },
              { value: "weekly", label: "Mingguan" },
              { value: "monthly", label: "Bulanan" },
              { value: "custom", label: "Periode Kustom" },
            ]}
          />
          <Input
            label="Tanggal Mulai"
            type="date"
            required
            value={periodStart}
            onChange={(e) => setPeriodStart(e.target.value)}
          />
          <Input
            label="Tanggal Selesai"
            type="date"
            required
            value={periodEnd}
            onChange={(e) => setPeriodEnd(e.target.value)}
          />
        </div>
      </Modal>

      {/* Owner Report Approval Modal (FR-032) */}
      <Modal
        open={approveModalOpen}
        onClose={() => setApproveModalOpen(false)}
        title="Persetujuan Laporan oleh Pemilik Toko"
        description={`Setujui ${selectedReport?.report_number ?? ""}? Setelah disetujui, angka laporan dikunci dan statement pemasok siap diselesaikan.`}
        size="sm"
        footer={
          <>
            <Button variant="outline" onClick={() => setApproveModalOpen(false)}>
              Batal
            </Button>
            <Button
              variant="primary"
              isLoading={isApprovingReport}
              onClick={() => void handleApproveReport()}
            >
              Ya, Setujui Laporan
            </Button>
          </>
        }
      >
        <Textarea
          label="Catatan Persetujuan (Opsional)"
          placeholder="Contoh: Sudah diperiksa dengan mutasi QRIS & kas fisik"
          value={approvalNote}
          onChange={(e) => setApprovalNote(e.target.value)}
        />
      </Modal>

      {/* Owner Post-Approval Revision Modal (FR-032) */}
      <Modal
        open={reviseModalOpen}
        onClose={() => setReviseModalOpen(false)}
        title="Buat Revisi Laporan Disetujui"
        description={`Laporan ${selectedReport?.report_number ?? ""} v${selectedReport?.version ?? 1} akan ditandai Digantikan dan versi baru akan dihitung ulang secara auditable.`}
        size="sm"
        footer={
          <>
            <Button variant="outline" onClick={() => setReviseModalOpen(false)}>
              Batal
            </Button>
            <Button
              variant="primary"
              isLoading={isRevisingReport}
              disabled={reviseReason.trim().length < 5}
              onClick={() => void handleReviseReport()}
            >
              Buat Revisi Baru
            </Button>
          </>
        }
      >
        <Textarea
          label="Alasan Revisi (Wajib untuk Audit, min. 5 karakter)"
          required
          placeholder="Contoh: Penambahan nota listrik yang terlambat tercatat"
          value={reviseReason}
          onChange={(e) => setReviseReason(e.target.value)}
        />
      </Modal>

      {/* Create Expense Modal */}
      <Modal
        open={expenseModalOpen}
        onClose={() => setExpenseModalOpen(false)}
        title="Catat Pengeluaran Operasional"
        footer={
          <>
            <Button variant="outline" onClick={() => setExpenseModalOpen(false)}>
              Batal
            </Button>
            <Button
              variant="primary"
              isLoading={isSavingExpense}
              disabled={!expDesc.trim() || !expAmount || Number(expAmount) <= 0}
              onClick={() => void handleCreateExpense()}
            >
              Simpan Pengeluaran
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3.5">
          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
            <Input
              label="Tanggal"
              type="date"
              required
              value={expDate}
              onChange={(e) => setExpDate(e.target.value)}
            />
            <Select
              label="Kategori"
              value={expCategory}
              onChange={(e) => setExpCategory(e.target.value as ExpenseCategory)}
              options={Object.entries(EXPENSE_CATEGORY_LABELS).map(([value, label]) => ({
                value,
                label,
              }))}
            />
          </div>
          <Input
            label="Deskripsi Pengeluaran"
            required
            placeholder="Contoh: Pembelian kardus kemasan oleh-oleh"
            value={expDesc}
            onChange={(e) => setExpDesc(e.target.value)}
          />
          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
            <Input
              label="Nominal (Rp)"
              type="number"
              min="1"
              required
              value={expAmount}
              onChange={(e) => setExpAmount(e.target.value)}
            />
            <Select
              label="Metode Pembayaran"
              value={expMethod}
              onChange={(e) => setExpMethod(e.target.value as ExpensePaymentMethod)}
              options={[
                { value: "cash", label: "Tunai" },
                { value: "bank_transfer", label: "Transfer Bank" },
                { value: "qris", label: "QRIS" },
                { value: "e_wallet", label: "E-Wallet" },
                { value: "other", label: "Lainnya" },
              ]}
            />
          </div>
          <Input
            label="Vendor / Toko (Opsional)"
            value={expVendor}
            onChange={(e) => setExpVendor(e.target.value)}
          />
        </div>
      </Modal>

      {/* Void Expense Modal */}
      <Modal
        open={Boolean(voidingExpense)}
        onClose={() => setVoidingExpense(null)}
        title="Batalkan (Void) Catatan Pengeluaran?"
        description={`Pengeluaran "${voidingExpense?.description ?? ""}" akan ditandai void agar tidak masuk perhitungan laba bersih.`}
        size="sm"
        footer={
          <>
            <Button variant="outline" onClick={() => setVoidingExpense(null)}>
              Batal
            </Button>
            <Button
              variant="danger"
              disabled={voidReason.trim().length < 3}
              onClick={() => void handleVoidExpense()}
            >
              Ya, Void Pengeluaran
            </Button>
          </>
        }
      >
        <Input
          label="Alasan Pembatalan (Audit)"
          required
          placeholder="Contoh: Nominal salah ketik / tercatat ganda"
          value={voidReason}
          onChange={(e) => setVoidReason(e.target.value)}
        />
      </Modal>

      {/* Settle Supplier Statement Modal */}
      <Modal
        open={Boolean(settlingStmt)}
        onClose={() => setSettlingStmt(null)}
        title={`Catat Pembayaran Bagi Hasil — ${settlingStmt?.supplier_name ?? ""}`}
        description={`Nominal hak pemasok: Rp ${Number(settlingStmt?.supplier_entitlement_amount ?? 0).toLocaleString("id-ID")}`}
        size="sm"
        footer={
          <>
            <Button variant="outline" onClick={() => setSettlingStmt(null)}>
              Batal
            </Button>
            <Button
              variant="primary"
              isLoading={isSettling}
              onClick={() => void handleSettleStatement()}
            >
              Simpan Pelunasan
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3.5">
          <Select
            label="Metode Penyerahan Dana"
            value={settleMethod}
            onChange={(e) => setSettleMethod(e.target.value as SettlementMethod)}
            options={[
              { value: "bank_transfer_manual", label: "Transfer Bank Manual" },
              { value: "cash", label: "Tunai di Toko" },
              { value: "other", label: "Lainnya" },
            ]}
          />
          <Input
            label="Nomor Referensi / Bukti Transfer"
            placeholder="Opsional"
            value={settleRef}
            onChange={(e) => setSettleRef(e.target.value)}
          />
          <Textarea
            label="Catatan Pelunasan (Opsional)"
            value={settleNote}
            onChange={(e) => setSettleNote(e.target.value)}
          />
        </div>
      </Modal>

      {/* Dispute Supplier Statement Modal */}
      <Modal
        open={Boolean(disputingStmt)}
        onClose={() => setDisputingStmt(null)}
        title={`Tandai Sengketa — ${disputingStmt?.supplier_name ?? ""}`}
        description={`Catat alasan sengketa rekonsiliasi untuk ${disputingStmt?.statement_number ?? ""}.`}
        size="sm"
        footer={
          <>
            <Button variant="outline" onClick={() => setDisputingStmt(null)}>
              Batal
            </Button>
            <Button
              variant="danger"
              isLoading={isDisputing}
              disabled={disputeReason.trim().length < 5}
              onClick={() => void handleDisputeStatement()}
            >
              Simpan Status Sengketa
            </Button>
          </>
        }
      >
        <Textarea
          label="Alasan Sengketa (min. 5 karakter)"
          required
          placeholder="Contoh: Selisih 2 kotak retur menurut catatan pemasok"
          value={disputeReason}
          onChange={(e) => setDisputeReason(e.target.value)}
        />
      </Modal>

      <ConfirmationDialog
        open={submitConfirmOpen}
        onClose={() => setSubmitConfirmOpen(false)}
        onConfirm={() => {
          if (selectedReport) {
            void handleSubmitReport(selectedReport.id);
          }
        }}
        title="Ajukan Laporan untuk Persetujuan?"
        description={`Laporan ${selectedReport?.report_number ?? ""} akan dikirim ke Pemilik Toko untuk diperiksa dan disetujui.`}
        confirmLabel="Ya, Ajukan"
        isLoading={isSubmittingReport}
      />
    </div>
  );
}
