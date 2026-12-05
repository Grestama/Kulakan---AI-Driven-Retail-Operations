"use client";

import * as React from "react";
import {
  CheckCircle2,
  Download,
  FileBarChart2,
  HandCoins,
  Plus,
  RefreshCw,
  Send,
  Trash2,
} from "lucide-react";
import { financialService } from "@/services";
import { useAuth } from "@/features/auth/AuthProvider";
import { hasPermission } from "@/lib/permissions/rbac";
import { formatDateID, formatDateTimeID, formatNumber } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type {
  ExpenseCategory,
  ExpenseItem,
  ExpensePaymentMethod,
  FinancialReportDetail,
  FinancialReportSummary,
  FinancialReportType,
  ReportExportFormat,
  SettlementMethod,
  SupplierSettlementStatement,
} from "@/types/financial";
import {
  Alert,
  EmptyState,
  ErrorState,
  Modal,
  useToast,
} from "@/components/feedback";
import { CurrencyDisplay } from "@/components/shared";
import {
  Badge,
  Button,
  Card,
  DataTable,
  Input,
  PageHeader,
  Select,
  StatusBadge,
  Textarea,
  type DataTableColumn,
} from "@/components/ui";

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

export function ReportsFeature() {
  const { user } = useAuth();
  const { pushToast } = useToast();
  const canApprove = hasPermission(user, "reports:approve");
  const canManageExpenses = hasPermission(user, "expenses:manage");

  const [tab, setTab] = React.useState<"reports" | "expenses" | "settlements">("reports");
  const [reports, setReports] = React.useState<FinancialReportSummary[]>([]);
  const [selectedReport, setSelectedReport] = React.useState<FinancialReportDetail | null>(null);
  const [expenses, setExpenses] = React.useState<ExpenseItem[]>([]);
  const [totalRecordedExpenses, setTotalRecordedExpenses] = React.useState("0.00");
  const [settlements, setSettlements] = React.useState<SupplierSettlementStatement[]>([]);
  const [isLoading, setIsLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiClientError | null>(null);

  // Prepare new report modal
  const todayIso = new Date().toISOString().slice(0, 10);
  const [prepareOpen, setPrepareOpen] = React.useState(false);
  const [reportType, setReportType] = React.useState<FinancialReportType>("daily");
  const [periodStart, setPeriodStart] = React.useState(todayIso);
  const [periodEnd, setPeriodEnd] = React.useState(todayIso);
  const [isPreparing, setIsPreparing] = React.useState(false);

  // Report Approval & Export state
  const [approveModalOpen, setApproveModalOpen] = React.useState(false);
  const [approvalNote, setApprovalNote] = React.useState("");
  const [isApprovingReport, setIsApprovingReport] = React.useState(false);
  const [isExporting, setIsExporting] = React.useState(false);

  // Create Expense modal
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

  // Settle Supplier Statement modal
  const [settlingStmt, setSettlingStmt] = React.useState<SupplierSettlementStatement | null>(null);
  const [settleMethod, setSettleMethod] = React.useState<SettlementMethod>("bank_transfer_manual");
  const [settleRef, setSettleRef] = React.useState("");
  const [settleNote, setSettleNote] = React.useState("");
  const [isSettling, setIsSettling] = React.useState(false);

  const loadAll = React.useCallback(async () => {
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

  React.useEffect(() => {
    void loadAll();
  }, [loadAll]);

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
      await loadAll();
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

  const handleSubmitReport = async (reportId: string) => {
    try {
      const updated = await financialService.submitForApproval(reportId);
      setSelectedReport(updated);
      pushToast({
        tone: "info",
        title: "Laporan diajukan ke Pemilik Toko",
        message: "Notifikasi permintaan persetujuan telah dikirim.",
      });
      await loadAll();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal mengajukan laporan",
        message: apiErr?.userMessage ?? "Coba lagi.",
      });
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
      await loadAll();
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

  const handleExportReport = async (report: FinancialReportSummary, format: ReportExportFormat) => {
    setIsExporting(true);
    try {
      const { blob, filename } = await financialService.exportReportBlob(report.id, format);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename ?? `${report.report_number}.${format}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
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
      await loadAll();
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
      await loadAll();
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
      await loadAll();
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
          <Button
            variant="primary"
            size="sm"
            onClick={() => setSettlingStmt(row)}
            leftIcon={<HandCoins className="h-3.5 w-3.5" />}
          >
            Catat Bayar
          </Button>
        ) : (
          <span className="text-xs text-text-muted">-</span>
        ),
    },
  ];

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="Laporan Keuangan & Bagi Hasil"
        description="Susun laporan operasional, catat pengeluaran, tinjau hak bagi hasil pemasok sesuai perjanjian, setujui laporan, dan ekspor CSV/PDF."
        breadcrumbs={[{ label: "Kulakan" }, { label: "Laporan Keuangan" }]}
        actions={
          <div className="flex flex-wrap gap-2">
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
              onClick={() => setPrepareOpen(true)}
              leftIcon={<FileBarChart2 className="h-4 w-4" />}
            >
              Susun Laporan Periode
            </Button>
          </div>
        }
      />

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div role="tablist" className="flex flex-wrap gap-1.5">
          {(
            [
              ["reports", `Laporan (${reports.length})`],
              ["expenses", `Pengeluaran (${expenses.length})`],
              ["settlements", `Bagi Hasil Pemasok (${settlements.length})`],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={tab === key}
              onClick={() => setTab(key)}
              className={`min-h-10 rounded-full px-4 text-sm font-medium transition-all cursor-pointer ${
                tab === key
                  ? "bg-primary text-primary-foreground shadow-xs"
                  : "bg-surface text-text-secondary border border-border hover:bg-primary-soft hover:text-primary"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
        <Button
          variant="ghost"
          size="sm"
          onClick={() => void loadAll()}
          leftIcon={<RefreshCw className="h-4 w-4" />}
        >
          Muat Ulang
        </Button>
      </div>

      {error ? (
        <ErrorState
          title={error.userTitle}
          description={error.userMessage}
          onRetry={() => void loadAll()}
        />
      ) : null}

      {/* Selected Report Detail View */}
      {selectedReport && tab === "reports" ? (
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
              {selectedReport.status === "draft" ? (
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => void handleSubmitReport(selectedReport.id)}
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
            <div className="rounded-2xl bg-primary-soft p-3.5">
              <p className="text-xs text-on-primary-container">Penjualan Bersih</p>
              <p className="mt-1 text-lg font-bold text-primary">
                <CurrencyDisplay amount={selectedReport.net_sales} />
              </p>
              <p className="text-[11px] text-text-secondary">
                Bruto: <CurrencyDisplay amount={selectedReport.gross_sales} className="font-normal" />
              </p>
            </div>
            <div className="rounded-2xl bg-surface-subtle p-3.5">
              <p className="text-xs text-text-muted">HPP / COGS &amp; Laba Kotor</p>
              <p className="mt-1 text-lg font-bold text-text-primary">
                <CurrencyDisplay amount={selectedReport.gross_profit} />
              </p>
              <p className="text-[11px] text-text-secondary">
                COGS Milik Toko: <CurrencyDisplay amount={selectedReport.store_owned_cogs} className="font-normal" />
              </p>
            </div>
            <div className="rounded-2xl bg-secondary-soft p-3.5">
              <p className="text-xs text-on-secondary-container">Hak Bagi Hasil Pemasok</p>
              <p className="mt-1 text-lg font-bold text-text-primary">
                <CurrencyDisplay amount={selectedReport.supplier_entitlement_total} />
              </p>
              <p className="text-[11px] text-text-secondary">
                Komisi Toko: <CurrencyDisplay amount={selectedReport.store_consignment_commission} className="font-normal" />
              </p>
            </div>
            <div className="rounded-2xl bg-success-soft p-3.5">
              <p className="text-xs text-success">Estimasi Laba Bersih</p>
              <p className="mt-1 text-lg font-bold text-success">
                <CurrencyDisplay amount={selectedReport.estimated_net_profit} />
              </p>
              <p className="text-[11px] text-text-secondary">
                Biaya Ops: <CurrencyDisplay amount={selectedReport.total_operating_expenses} className="font-normal" />
              </p>
            </div>
          </div>

          <Alert
            tone="info"
            title="Catatan Pelaporan Operasional"
            message={selectedReport.operational_disclaimer}
            className="mt-4"
          />
        </Card>
      ) : null}

      {tab === "reports" ? (
        <DataTable
          columns={reportColumns}
          data={reports}
          rowKey={(r) => r.id}
          caption="Daftar laporan keuangan operasional"
          isLoading={isLoading}
          emptyState={
            <EmptyState
              title="Belum ada laporan keuangan"
              description="Susun laporan periode pertama untuk melihat rekap penjualan, estimasi laba, dan hak bagi hasil pemasok."
            />
          }
        />
      ) : null}

      {tab === "expenses" ? (
        <>
          <Card variant="tonal-yellow" padding="sm">
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold text-on-secondary-container">
                Total Pengeluaran Tercatat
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
        </>
      ) : null}

      {tab === "settlements" ? (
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

      {/* Void reason fallback if needed -> set default reason when opening */}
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
    </div>
  );
}
