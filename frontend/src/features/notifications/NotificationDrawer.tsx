"use client";

import * as React from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowUpRight,
  Check,
  CheckCheck,
  CheckCircle2,
  Clock,
  CreditCard,
  FileCheck2,
  Package,
  RefreshCw,
} from "lucide-react";
import { useAuth } from "@/features/auth/AuthProvider";
import { hasPermission } from "@/lib/permissions/rbac";
import { notificationService } from "@/services/notification.service";
import { cn } from "@/lib/utils/cn";
import { formatDateTimeID } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type { NotificationItem, NotificationType } from "@/types/notification";
import { Drawer, EmptyState, ErrorState, Modal, useToast } from "@/components/feedback";
import { Button, Input, Skeleton } from "@/components/ui";

type FilterValue = "all" | "unread" | NotificationType;

interface FilterTabConfig {
  key: FilterValue;
  label: string;
  activeClass: string;
}

const FILTER_TABS: readonly FilterTabConfig[] = [
  {
    key: "all",
    label: "Semua",
    activeClass: "border-primary-outline bg-primary text-primary-foreground",
  },
  {
    key: "unread",
    label: "Belum Dibaca",
    activeClass:
      "border-secondary-outline bg-secondary text-secondary-foreground",
  },
  {
    key: "expiry_warning",
    label: "Kedaluwarsa",
    activeClass: "border-warning-border bg-warning-soft text-warning",
  },
  {
    key: "low_stock",
    label: "Stok Kritis",
    activeClass: "border-danger-border bg-danger-soft text-danger",
  },
  {
    key: "reconciliation_review",
    label: "Rekonsiliasi",
    activeClass: "border-info-border bg-info-soft text-info",
  },
];

interface VisualStyleConfig {
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  medallionClass: string;
  chipClass: string;
  unreadSurfaceClass: string;
  unreadBorderClass: string;
}

const TYPE_STYLES: Record<NotificationType, VisualStyleConfig> = {
  expiry_warning: {
    label: "Kedaluwarsa",
    icon: Clock,
    medallionClass: "border-warning-border bg-warning-soft text-warning",
    chipClass: "border-warning-border/70 bg-warning-soft text-warning",
    unreadSurfaceClass: "bg-warning-soft/35",
    unreadBorderClass: "border-warning-border",
  },
  low_stock: {
    label: "Stok Kritis",
    icon: Package,
    medallionClass: "border-danger-border bg-danger-soft text-danger",
    chipClass: "border-danger-border/70 bg-danger-soft text-danger",
    unreadSurfaceClass: "bg-danger-soft/35",
    unreadBorderClass: "border-danger-border",
  },
  reconciliation_review: {
    label: "Rekonsiliasi",
    icon: AlertTriangle,
    medallionClass:
      "border-secondary-border bg-secondary-soft text-on-secondary-container",
    chipClass:
      "border-secondary-border bg-secondary-soft text-on-secondary-container",
    unreadSurfaceClass: "bg-secondary-soft/45",
    unreadBorderClass: "border-secondary-border",
  },
  report_approval_required: {
    label: "Persetujuan",
    icon: FileCheck2,
    medallionClass: "border-info-border bg-info-soft text-info",
    chipClass: "border-info-border/70 bg-info-soft text-info",
    unreadSurfaceClass: "bg-info-soft/40",
    unreadBorderClass: "border-info-border",
  },
  transaction_status: {
    label: "Transaksi",
    icon: CreditCard,
    medallionClass: "border-success-border bg-success-soft text-success",
    chipClass: "border-success-border/70 bg-success-soft text-success",
    unreadSurfaceClass: "bg-success-soft/35",
    unreadBorderClass: "border-success-border",
  },
};

function getNotificationVisual(item: NotificationItem): VisualStyleConfig {
  const base = TYPE_STYLES[item.notification_type] ?? TYPE_STYLES.transaction_status;
  if (item.severity === "critical") {
    return {
      ...base,
      medallionClass: "border-danger-border bg-danger-soft text-danger",
      chipClass: "border-danger-border/70 bg-danger-soft text-danger",
      unreadSurfaceClass: "bg-danger-soft/40",
      unreadBorderClass: "border-danger-border",
    };
  }
  return base;
}

function getActionDestination(item: NotificationItem, role?: string): { href: string; label: string } {
  if (role === "supplier") {
    return { href: "/supplier-portal", label: "Portal Pemasok" };
  }
  switch (item.notification_type) {
    case "expiry_warning":
    case "low_stock":
      return { href: "/inventory", label: "Buka Inventori" };
    case "reconciliation_review":
    case "report_approval_required":
      return { href: "/reports", label: "Buka Laporan" };
    default:
      return { href: "/pos", label: "Buka POS" };
  }
}

export interface NotificationDrawerProps {
  open: boolean;
  onClose: () => void;
  onUnreadCountChange?: (count: number) => void;
}

export function NotificationDrawer({
  open,
  onClose,
  onUnreadCountChange,
}: NotificationDrawerProps) {
  const { user } = useAuth();
  const { pushToast } = useToast();
  const canManage = hasPermission(user, "notifications:manage");

  const [filter, setFilter] = React.useState<FilterValue>("all");
  const [items, setItems] = React.useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = React.useState(0);
  const [isLoading, setIsLoading] = React.useState(false);
  const [hasLoaded, setHasLoaded] = React.useState(false);
  const [error, setError] = React.useState<ApiClientError | null>(null);
  const [isMarkingAll, setIsMarkingAll] = React.useState(false);
  const [expandedIds, setExpandedIds] = React.useState<Record<string, boolean>>({});
  const [resolvingItem, setResolvingItem] = React.useState<NotificationItem | null>(null);
  const [resolveReason, setResolveReason] = React.useState("");
  const [isResolving, setIsResolving] = React.useState(false);

  const loadNotifications = React.useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const params: Parameters<typeof notificationService.listNotifications>[0] = {
        limit: 30,
        offset: 0,
      };
      if (filter === "unread") {
        params.is_read = false;
      } else if (filter !== "all") {
        params.notification_type = filter;
      }
      const response = await notificationService.listNotifications(params);
      setItems(response.items);
      setUnreadCount(response.unread_count);
      onUnreadCountChange?.(response.unread_count);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError({
              status: 0,
              code: "UNKNOWN",
              userTitle: "Gagal memuat notifikasi",
              userMessage: "Notifikasi belum dapat diambil dari server saat ini.",
              nextStep: "Coba muat ulang kembali.",
              isRetryable: true,
            }),
      );
    } finally {
      setIsLoading(false);
      setHasLoaded(true);
    }
  }, [filter, onUnreadCountChange]);

  React.useEffect(() => {
    if (open) {
      void loadNotifications();
    }
  }, [open, loadNotifications]);

  const handleMarkRead = async (item: NotificationItem) => {
    if (item.is_read) return;
    try {
      const updated = await notificationService.markAsRead(item.id);
      setItems((prev) => prev.map((row) => (row.id === item.id ? updated : row)));
      const nextCount = Math.max(0, unreadCount - 1);
      setUnreadCount(nextCount);
      onUnreadCountChange?.(nextCount);
    } catch {
      // Non-blocking
    }
  };

  const handleMarkAllRead = async () => {
    setIsMarkingAll(true);
    try {
      const res = await notificationService.markAllAsRead();
      setItems((prev) => prev.map((row) => ({ ...row, is_read: true })));
      setUnreadCount(res.unread_count);
      onUnreadCountChange?.(res.unread_count);
    } finally {
      setIsMarkingAll(false);
    }
  };

  const handleConfirmResolve = async () => {
    if (!resolvingItem || resolveReason.trim().length < 3) return;
    setIsResolving(true);
    try {
      const updated = await notificationService.resolveNotification(
        resolvingItem.id,
        resolveReason.trim(),
      );
      setItems((prev) => prev.map((row) => (row.id === updated.id ? updated : row)));
      pushToast({
        tone: "success",
        title: "Peringatan diselesaikan",
        message: "Status peringatan telah ditandai selesai.",
      });
      setResolvingItem(null);
      setResolveReason("");
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menyelesaikan peringatan",
        message: apiErr?.userMessage ?? "Coba lagi beberapa saat.",
      });
    } finally {
      setIsResolving(false);
    }
  };

  const toggleExpand = (id: string) => {
    setExpandedIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  return (
    <>
      <Drawer open={open} onClose={onClose} title="Pusat Notifikasi" side="right">
        {/* Compact 1-Row Status & Quick Actions Bar */}
        <div className="mb-3 flex items-center justify-between gap-2">
          <span
            className={cn(
              "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border-2 px-2.5 py-1 text-[11px] font-bold tabular-nums",
              unreadCount > 0
                ? "border-secondary-border bg-secondary-soft text-on-secondary-container"
                : "border-success-border bg-success-soft text-success",
            )}
          >
            <span
              aria-hidden="true"
              className={cn(
                "h-2 w-2 rounded-full",
                unreadCount > 0 ? "bg-secondary" : "bg-success",
              )}
            />
            {unreadCount > 0 ? `${unreadCount} belum dibaca` : "Semua terbaca"}
          </span>

          <div className="flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              onClick={() => void loadNotifications()}
              disabled={isLoading}
              aria-label="Muat ulang notifikasi"
              title="Muat ulang"
              className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-full border-2 border-border bg-surface text-text-secondary transition-colors hover:border-primary hover:bg-primary-soft hover:text-primary disabled:opacity-50"
            >
              <RefreshCw
                className={cn("h-3.5 w-3.5", isLoading && "animate-spin")}
                aria-hidden="true"
              />
            </button>

            {unreadCount > 0 ? (
              <button
                type="button"
                onClick={() => void handleMarkAllRead()}
                disabled={isMarkingAll}
                className="inline-flex h-8 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-full border-2 border-border bg-surface px-3 text-[11px] font-bold text-text-primary transition-colors hover:border-primary hover:bg-primary-soft hover:text-primary disabled:opacity-50"
              >
                <CheckCheck className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
                <span>{isMarkingAll ? "Menyimpan..." : "Tandai dibaca"}</span>
              </button>
            ) : null}
          </div>
        </div>

        {/* Single-Row Scrollable Color-Coded Filter Pills */}
        <div
          role="tablist"
          aria-label="Filter kategori notifikasi"
          className="mb-4 flex flex-nowrap items-center gap-1.5 overflow-x-auto pb-1.5"
        >
          {FILTER_TABS.map((tab) => {
            const active = filter === tab.key;
            return (
              <button
                key={tab.key}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setFilter(tab.key)}
                className={cn(
                  "shrink-0 cursor-pointer whitespace-nowrap rounded-full border-2 px-3 py-1 text-xs transition-[background-color,color,border-color,transform] duration-150 active:scale-[0.97]",
                  active
                    ? cn(tab.activeClass, "font-bold shadow-xs")
                    : "border-border bg-surface-subtle font-semibold text-text-secondary hover:border-primary hover:bg-primary-soft/60 hover:text-text-primary",
                )}
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        {isLoading || (open && !hasLoaded && !error) ? (
          <div className="flex flex-col gap-3">
            {Array.from({ length: 4 }).map((_, idx) => (
              <div key={idx} className="rounded-2xl border-2 border-border p-3.5">
                <div className="flex items-center gap-2.5">
                  <Skeleton className="h-8 w-8 rounded-xl" />
                  <Skeleton className="h-4 w-28" />
                </div>
                <Skeleton className="mt-2.5 h-4 w-full" />
                <Skeleton className="mt-1.5 h-3 w-3/4" />
              </div>
            ))}
          </div>
        ) : error ? (
          <ErrorState
            title={error.userTitle}
            description={error.userMessage}
            nextStep={error.nextStep}
            requestId={error.requestId}
            onRetry={() => void loadNotifications()}
          />
        ) : items.length === 0 ? (
          <EmptyState
            title="Belum ada notifikasi"
            description="Peringatan stok, kedaluwarsa, dan transaksi akan muncul di sini."
          />
        ) : (
          <ul className="flex flex-col gap-2.5" aria-label="Daftar notifikasi">
            {items.map((item, idx) => {
              const style = getNotificationVisual(item);
              const Icon = style.icon;
              const actionTarget = getActionDestination(item, user?.role);
              const isExpanded = Boolean(expandedIds[item.id]);
              const isLongMessage = item.message.trim().length > 96;

              return (
                <li
                  key={item.id}
                  style={{ animationDelay: `${Math.min(idx, 6) * 40}ms` }}
                  className={cn(
                    "kulakan-card-interactive animate-card-enter rounded-2xl border-2 p-3.5 transition-colors",
                    item.is_read
                      ? "border-border bg-surface"
                      : cn(style.unreadBorderClass, style.unreadSurfaceClass),
                  )}
                >
                  {/* Clean Header: Colored Icon + Single Label + Compact Time + Unread/Resolved Indicator */}
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-2.5">
                      <span
                        className={cn(
                          "inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border-2",
                          style.medallionClass,
                        )}
                      >
                        <Icon className="h-4 w-4" aria-hidden="true" />
                      </span>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span
                            className={cn(
                              "inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-bold leading-none",
                              style.chipClass,
                            )}
                          >
                            {style.label}
                          </span>
                          <span className="text-[11px] font-medium text-text-muted tabular-nums">
                            {formatDateTimeID(item.created_at)}
                          </span>
                        </div>
                      </div>
                    </div>

                    {item.is_resolved ? (
                      <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-success-border bg-success-soft px-2 py-0.5 text-[10px] font-bold text-success">
                        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                        Selesai
                      </span>
                    ) : !item.is_read ? (
                      <span
                        className="mt-1 h-2.5 w-2.5 shrink-0 rounded-full bg-secondary ring-2 ring-surface"
                        aria-label="Belum dibaca"
                      />
                    ) : null}
                  </div>

                  {/* Minimalist Title & Clamped Summary */}
                  <p className="mt-2.5 text-[13px] font-bold leading-snug text-text-primary">
                    {item.title}
                  </p>
                  <p
                    className={cn(
                      "mt-1 text-xs leading-relaxed text-text-secondary",
                      !isExpanded && "line-clamp-2",
                    )}
                  >
                    {item.message}
                  </p>
                  {isLongMessage ? (
                    <button
                      type="button"
                      onClick={() => toggleExpand(item.id)}
                      className="mt-0.5 cursor-pointer text-[11px] font-semibold text-primary hover:underline"
                    >
                      {isExpanded ? "Ringkas" : "Selengkapnya"}
                    </button>
                  ) : null}

                  {/* Spacious Pill Action Row */}
                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2 pt-1">
                    <Link
                      href={actionTarget.href}
                      onClick={() => {
                        void handleMarkRead(item);
                        onClose();
                      }}
                      className="inline-flex h-7 items-center gap-1 whitespace-nowrap rounded-full border border-primary-border bg-primary-soft px-2.5 text-[11px] font-bold text-primary transition-colors hover:bg-primary hover:text-primary-foreground"
                    >
                      <span>{actionTarget.label}</span>
                      <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
                    </Link>

                    <div className="flex items-center gap-1.5">
                      {!item.is_read ? (
                        <button
                          type="button"
                          onClick={() => void handleMarkRead(item)}
                          className="inline-flex h-7 cursor-pointer items-center gap-1 whitespace-nowrap rounded-full border border-border bg-surface px-2.5 text-[11px] font-semibold text-text-secondary transition-colors hover:border-primary hover:text-primary"
                        >
                          <Check className="h-3 w-3" aria-hidden="true" />
                          <span>Dibaca</span>
                        </button>
                      ) : null}

                      {canManage && !item.is_resolved ? (
                        <button
                          type="button"
                          onClick={() => {
                            setResolvingItem(item);
                            setResolveReason("");
                          }}
                          className="inline-flex h-7 cursor-pointer items-center gap-1 whitespace-nowrap rounded-full border border-success-border bg-success-soft px-2.5 text-[11px] font-bold text-success transition-colors hover:bg-success hover:text-text-inverse"
                        >
                          <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                          <span>Selesaikan</span>
                        </button>
                      ) : null}
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </Drawer>

      <Modal
        open={Boolean(resolvingItem)}
        onClose={() => setResolvingItem(null)}
        title="Selesaikan Peringatan Operasional"
        description={resolvingItem?.title}
        size="sm"
        footer={
          <>
            <Button variant="outline" onClick={() => setResolvingItem(null)}>
              Batal
            </Button>
            <Button
              variant="primary"
              isLoading={isResolving}
              disabled={resolveReason.trim().length < 3}
              onClick={() => void handleConfirmResolve()}
            >
              Simpan Penyelesaian
            </Button>
          </>
        }
      >
        <Input
          label="Alasan Penyelesaian"
          required
          placeholder="Contoh: Batch sudah diperiksa dan dipisahkan"
          value={resolveReason}
          onChange={(e) => setResolveReason(e.target.value)}
          helperText="Minimal 3 karakter, dicatat dalam riwayat audit."
        />
      </Modal>
    </>
  );
}
