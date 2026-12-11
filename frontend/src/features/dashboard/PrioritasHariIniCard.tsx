"use client";

import * as React from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowUpRight,
  CheckCircle2,
  Clock,
  Copy,
  ShoppingCart,
  TrendingUp,
} from "lucide-react";
import { procurementService } from "@/services";
import type { DailyPrioritiesResponse, DailySummaryTemplateResponse } from "@/types/procurement";
import { formatCurrencyIDR } from "@/lib/utils/format";
import { JejakNotaButton } from "@/components/shared";
import { Badge, Button, Card, CardContent, CardTitle, Skeleton } from "@/components/ui";
import { useToast } from "@/components/feedback";

type PriorityBucket = "pakai" | "beli" | "harga";

export function PrioritasHariIniCard() {
  const { pushToast } = useToast();
  const [data, setData] = React.useState<DailyPrioritiesResponse | null>(null);
  const [summary, setSummary] = React.useState<DailySummaryTemplateResponse | null>(null);
  const [showSummary, setShowSummary] = React.useState(false);
  const [isLoadingSummary, setIsLoadingSummary] = React.useState(false);
  const [loading, setLoading] = React.useState(true);
  const [mobileBucket, setMobileBucket] = React.useState<PriorityBucket>("pakai");

  React.useEffect(() => {
    let active = true;
    procurementService
      .getDailyPriorities()
      .then((res) => {
        if (active) {
          setData(res);
          if (res.pakai_dulu.length > 0) setMobileBucket("pakai");
          else if (res.beli_dulu.length > 0) setMobileBucket("beli");
          else if (res.harga_naik.length > 0) setMobileBucket("harga");
        }
      })
      .catch(() => {
        // Non-blocking dashboard widget
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleLoadSummary = async () => {
    if (showSummary) {
      setShowSummary(false);
      return;
    }
    setIsLoadingSummary(true);
    try {
      const tpl = await procurementService.getDailySummary();
      setSummary(tpl);
      setShowSummary(true);
    } catch {
      pushToast({ tone: "danger", title: "Gagal memuat ringkasan harian" });
    } finally {
      setIsLoadingSummary(false);
    }
  };

  if (loading) {
    return <Skeleton className="h-44 w-full rounded-3xl" />;
  }
  if (!data) {
    return null;
  }

  const totalActionable =
    data.pakai_dulu.length + data.beli_dulu.length + data.harga_naik.length;

  return (
    <Card padding="md" className="animate-card-enter overflow-hidden">
      <div className="flex flex-col gap-3 border-b border-border-subtle pb-4 md:flex-row md:items-center md:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <CardTitle className="text-base font-bold text-text-primary">
              Prioritas Hari Ini
            </CardTitle>
            {totalActionable > 0 ? (
              <span className="inline-flex items-center gap-1.5 rounded-full border-2 border-warning-border bg-warning-soft px-2.5 py-0.5 text-[11px] font-semibold text-warning animate-badge-pop">
                <span
                  aria-hidden="true"
                  className="h-1.5 w-1.5 rounded-full bg-warning animate-pulse-dot"
                />
                {totalActionable} perlu perhatian
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full border-2 border-success-border bg-success-soft px-2.5 py-0.5 text-[11px] font-semibold text-success">
                <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                Terkendali
              </span>
            )}
          </div>
          <p className="mt-1 text-xs text-text-secondary">
            Target belanja besok:{" "}
            <strong className="font-semibold text-text-primary tabular-nums">
              {data.target_date}
            </strong>
          </p>
        </div>

        <div className="grid w-full grid-cols-2 gap-2 sm:flex sm:w-auto sm:shrink-0 sm:items-center">
          <Button
            size="sm"
            variant="outline"
            fullWidth
            className="sm:w-auto"
            isLoading={isLoadingSummary}
            leftIcon={<Copy className="h-3.5 w-3.5" />}
            onClick={() => void handleLoadSummary()}
          >
            <span className="sm:hidden">{showSummary ? "Tutup" : "Ringkasan"}</span>
            <span className="hidden sm:inline">
              {showSummary ? "Tutup Ringkasan" : "Ringkasan Harian"}
            </span>
          </Button>
          <Link href="/inventory?tab=procurement" className="w-full sm:w-auto">
            <Button
              size="sm"
              variant="primary"
              fullWidth
              className="sm:w-auto"
              rightIcon={<ArrowUpRight className="h-3.5 w-3.5" />}
            >
              <span className="sm:hidden">Belanja Besok</span>
              <span className="hidden sm:inline">Buka Belanja Besok</span>
            </Button>
          </Link>
        </div>
      </div>

      <CardContent className="mt-4 space-y-4">
        <div className="kulakan-accordion-panel" data-open={Boolean(showSummary && summary)}>
          <div className="kulakan-accordion-inner">
            {showSummary && summary ? (
              <div className="mb-1 space-y-2.5 rounded-2xl border border-border bg-surface-subtle p-4 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-text-primary">
                    Template Ringkasan Deterministik ({summary.as_of_date})
                  </span>
                  <Button
                    size="sm"
                    variant="outline"
                    leftIcon={<Copy className="h-3.5 w-3.5" />}
                    onClick={async () => {
                      await navigator.clipboard?.writeText(summary.summary_text);
                      pushToast({ tone: "success", title: "Ringkasan disalin" });
                    }}
                  >
                    Salin Teks
                  </Button>
                </div>
                <pre className="whitespace-pre-wrap rounded-xl border border-border-subtle bg-surface p-3 font-sans text-xs leading-relaxed text-text-primary">
                  {summary.summary_text}
                </pre>
              </div>
            ) : null}
          </div>
        </div>

        {/* Phone & Tablet Compact 3-Bucket Switcher (Avoids stacking 3 tall boxes) */}
        <div
          role="group"
          aria-label="Pilih kategori prioritas"
          className="grid grid-cols-3 gap-1.5 rounded-2xl border-2 border-border bg-surface-subtle p-1.5 lg:hidden"
        >
          {(
            [
              {
                key: "pakai" as const,
                label: "Pakai",
                count: data.pakai_dulu.length,
                activeCls: "border-warning-border bg-warning-soft text-warning",
              },
              {
                key: "beli" as const,
                label: "Beli",
                count: data.beli_dulu.length,
                activeCls: "border-primary-outline bg-primary text-primary-foreground",
              },
              {
                key: "harga" as const,
                label: "Harga",
                count: data.harga_naik.length,
                activeCls: "border-danger-border bg-danger-soft text-danger",
              },
            ] as const
          ).map((item) => {
            const active = mobileBucket === item.key;
            return (
              <button
                key={item.key}
                type="button"
                aria-pressed={active}
                onClick={() => setMobileBucket(item.key)}
                className={`inline-flex min-h-9 items-center justify-center gap-1.5 rounded-xl border-2 px-2 text-xs font-bold transition-all cursor-pointer ${
                  active
                    ? `${item.activeCls} shadow-xs`
                    : "border-transparent bg-surface text-text-secondary hover:border-border"
                }`}
              >
                <span>{item.label}</span>
                <span className="inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-surface/90 px-1.5 text-[10px] font-bold text-text-primary tabular-nums">
                  {item.count}
                </span>
              </button>
            );
          })}
        </div>

        <div className="grid grid-cols-1 gap-3.5 lg:grid-cols-3">
          {/* 1. PAKAI DULU */}
          <div
            className={`${
              mobileBucket === "pakai" ? "flex" : "hidden lg:flex"
            } animate-card-enter stagger-1 flex-col gap-2.5 rounded-2xl border-2 border-border bg-surface-subtle/70 p-4 transition-colors hover:border-warning-border`}
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-warning-border/70 bg-warning-soft text-warning">
                  <Clock className="h-4 w-4" aria-hidden="true" />
                </span>
                <p className="text-sm font-bold text-text-primary">Pakai Dulu</p>
              </div>
              <span
                className={`inline-flex h-6 min-w-6 items-center justify-center rounded-full px-2 text-xs font-bold tabular-nums ${
                  data.pakai_dulu.length > 0
                    ? "bg-warning-soft text-warning border border-warning-border"
                    : "bg-surface text-text-muted border border-border-subtle"
                }`}
              >
                {data.pakai_dulu.length}
              </span>
            </div>

            {data.pakai_dulu.length === 0 ? (
              <p className="text-xs leading-relaxed text-text-secondary">
                Tidak ada batch mendekati batas simpan.
              </p>
            ) : (
              <div className="space-y-2">
                {data.pakai_dulu.slice(0, 4).map((item) => (
                  <div
                    key={item.batch_id}
                    className="space-y-1.5 rounded-xl border border-border bg-surface p-3 text-xs shadow-[var(--shadow-xs)] transition-colors hover:border-warning-border"
                  >
                    <div className="flex items-center justify-between gap-1.5">
                      <span className="truncate font-semibold text-text-primary">
                        {item.product_name}
                      </span>
                      <Badge
                        tone={
                          !item.is_usable_normally
                            ? "danger"
                            : item.expiry_status_label === "estimated_near"
                              ? "warning"
                              : "info"
                        }
                      >
                        {!item.is_usable_normally
                          ? item.expiry_status_label === "expired"
                            ? "Kedaluwarsa"
                            : "Perlu Cek ED"
                          : item.expiry_status_label === "estimated_near"
                            ? "Perkiraan ED"
                            : "FEFO"}
                      </Badge>
                    </div>
                    <p className="text-text-secondary">{item.reason}</p>
                    <div className="flex items-center justify-between pt-0.5">
                      <span className="font-mono text-[11px] text-text-muted tabular-nums">
                        {item.batch_code}
                        {item.estimated_value_at_risk
                          ? ` • ${formatCurrencyIDR(Number(item.estimated_value_at_risk))}`
                          : ""}
                      </span>
                      <JejakNotaButton sourceType="batch" sourceId={item.batch_id} />
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* 2. BELI DULU */}
          <div
            className={`${
              mobileBucket === "beli" ? "flex" : "hidden lg:flex"
            } animate-card-enter stagger-2 flex-col gap-2.5 rounded-2xl border-2 border-border bg-surface-subtle/70 p-4 transition-colors hover:border-primary-border`}
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-primary-border/70 bg-primary-soft text-primary">
                  <ShoppingCart className="h-4 w-4" aria-hidden="true" />
                </span>
                <p className="text-sm font-bold text-text-primary">Beli Dulu (Besok)</p>
              </div>
              <span
                className={`inline-flex h-6 min-w-6 items-center justify-center rounded-full px-2 text-xs font-bold tabular-nums ${
                  data.beli_dulu.length > 0
                    ? "bg-primary-soft text-primary border border-primary-border"
                    : "bg-surface text-text-muted border border-border-subtle"
                }`}
              >
                {data.beli_dulu.length}
              </span>
            </div>

            {data.beli_dulu.length === 0 ? (
              <p className="text-xs leading-relaxed text-text-secondary">
                Stok layak pakai besok masih mencukupi.
              </p>
            ) : (
              <div className="space-y-2">
                {data.beli_dulu.slice(0, 4).map((item) => (
                  <div
                    key={item.product_id}
                    className="space-y-1.5 rounded-xl border border-border bg-surface p-3 text-xs shadow-[var(--shadow-xs)] transition-colors hover:border-primary-border"
                  >
                    <div className="flex items-center justify-between gap-1.5">
                      <span className="truncate font-semibold text-text-primary">
                        {item.product_name}
                      </span>
                      <Badge tone={item.requires_threshold_configuration ? "warning" : "info"}>
                        {item.requires_threshold_configuration
                          ? "Atur Batas Min"
                          : `Beli ${item.recommended_purchase_quantity} ${item.purchase_unit}`}
                      </Badge>
                    </div>
                    <p className="text-text-secondary">{item.reason}</p>
                    {item.has_unverified_expiry_uncertainty ? (
                      <p className="flex items-center gap-1 text-[11px] font-medium text-warning">
                        <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden="true" />
                        Ada batch belum dicek tanggal ED.
                      </p>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* 3. HARGA NAIK */}
          <div
            className={`${
              mobileBucket === "harga" ? "flex" : "hidden lg:flex"
            } animate-card-enter stagger-3 flex-col gap-2.5 rounded-2xl border-2 border-border bg-surface-subtle/70 p-4 transition-colors hover:border-danger-border`}
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-danger-border/70 bg-danger-soft text-danger">
                  <TrendingUp className="h-4 w-4" aria-hidden="true" />
                </span>
                <p className="text-sm font-bold text-text-primary">Harga Naik</p>
              </div>
              <span
                className={`inline-flex h-6 min-w-6 items-center justify-center rounded-full px-2 text-xs font-bold tabular-nums ${
                  data.harga_naik.length > 0
                    ? "bg-danger-soft text-danger border border-danger-border"
                    : "bg-surface text-text-muted border border-border-subtle"
                }`}
              >
                {data.harga_naik.length}
              </span>
            </div>

            {data.harga_naik.length === 0 ? (
              <p className="text-xs leading-relaxed text-text-secondary">
                Belum ada kenaikan harga dari pemasok sama.
              </p>
            ) : (
              <div className="space-y-2">
                {data.harga_naik.slice(0, 4).map((a) => (
                  <div
                    key={a.id}
                    className="space-y-1.5 rounded-xl border border-border bg-surface p-3 text-xs shadow-[var(--shadow-xs)] transition-colors hover:border-danger-border"
                  >
                    <div className="flex items-center justify-between gap-1.5">
                      <span className="truncate font-semibold text-text-primary">
                        {a.product_name}
                      </span>
                      <Badge tone="danger">+{a.change_percentage}%</Badge>
                    </div>
                    <p className="text-text-secondary tabular-nums">
                      {formatCurrencyIDR(Number(a.previous_unit_price))} →{" "}
                      {formatCurrencyIDR(Number(a.current_unit_price))}/{a.normalized_unit}
                      {a.supplier_name ? ` (${a.supplier_name})` : ""}
                    </p>
                    <div className="flex justify-end pt-0.5">
                      <JejakNotaButton sourceType="price_alert" sourceId={a.id} />
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
