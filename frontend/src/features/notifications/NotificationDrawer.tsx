"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowUpRight, CheckCheck, CheckCircle2, RefreshCw } from "lucide-react";
import { useAuth } from "@/features/auth/AuthProvider";
import { hasPermission } from "@/lib/permissions/rbac";
import { notificationService } from "@/services/notification.service";
import { formatDateTimeID } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type { NotificationItem, NotificationType } from "@/types/notification";
import type { SemanticTone } from "@/styles/tokens";
import { Drawer, EmptyState, ErrorState, Modal, useToast } from "@/components/feedback";
import { Badge, Button, Input, Skeleton, StatusBadge } from "@/components/ui";

const SEVERITY_TONE: Record<NotificationItem["severity"], { label: string; tone: SemanticTone }> = {
  critical: { label: "Kritis", tone: "danger" },
  warning: { label: "Perlu Perhatian", tone: "warning" },
  info: { label: "Informasi", tone: "info" },
};

const TYPE_LABELS: Record<NotificationType, string> = {
  expiry_warning: "Kedaluwarsa",
  low_stock: "Stok Kritis",
  reconciliation_review: "Rekonsiliasi",
  report_approval_required: "Persetujuan Laporan",
  transaction_status: "Status Transaksi",
};

function getActionDestination(item: NotificationItem, role?: string): { href: string; label: string } {
  if (role === "supplier") {
    return { href: "/supplier-portal", label: "Buka Portal Pemasok" };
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

  const [filter, setFilter] = React.useState<"all" | "unread" | NotificationType>("all");
  const [items, setItems] = React.useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = React.useState(0);
  const [isLoading, setIsLoading] = React.useState(false);
  const [hasLoaded, setHasLoaded] = React.useState(false);
  const [error, setError] = React.useState<ApiClientError | null>(null);
  const [isMarkingAll, setIsMarkingAll] = React.useState(false);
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

  return (
    <>
      <Drawer open={open} onClose={onClose} title="Pusat Notifikasi" side="right">
        <div className="mb-3 flex flex-wrap gap-1.5">
          {(
            [
              ["all", "Semua"],
              ["unread", "Belum Dibaca"],
              ["expiry_warning", "Kedaluwarsa"],
              ["low_stock", "Stok Kritis"],
              ["reconciliation_review", "Rekonsiliasi"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setFilter(key)}
              className={`rounded-full border-2 px-3 py-1.5 text-xs font-medium transition-all duration-150 active:scale-[0.97] cursor-pointer ${
                filter === key
                  ? "border-primary-outline bg-primary text-primary-foreground font-semibold shadow-xs"
                  : "border-border bg-surface-subtle text-text-secondary hover:border-primary hover:bg-primary-soft hover:text-primary"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="mb-4 flex items-center justify-between gap-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => void loadNotifications()}
            disabled={isLoading}
            leftIcon={<RefreshCw className="h-3.5 w-3.5" />}
          >
            Muat Ulang
          </Button>
          {unreadCount > 0 ? (
            <Button
              variant="outline"
              size="sm"
              isLoading={isMarkingAll}
              onClick={() => void handleMarkAllRead()}
              leftIcon={<CheckCheck className="h-3.5 w-3.5" />}
            >
              Tandai Semua Dibaca
            </Button>
          ) : null}
        </div>

        {isLoading || (open && !hasLoaded && !error) ? (
          <div className="flex flex-col gap-3">
            {Array.from({ length: 4 }).map((_, idx) => (
              <div key={idx} className="rounded-2xl border border-border p-3.5">
                <Skeleton className="h-4 w-24" />
                <Skeleton className="mt-2 h-4 w-full" />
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
            description="Peringatan stok kritis, kedaluwarsa, dan rekonsiliasi akan muncul di sini."
          />
        ) : (
          <ul className="flex flex-col gap-2.5" aria-label="Daftar notifikasi">
            {items.map((item) => {
              const sev = SEVERITY_TONE[item.severity] ?? SEVERITY_TONE.info;
              const actionTarget = getActionDestination(item, user?.role);
              return (
                <li
                  key={item.id}
                  className={`kulakan-card-interactive rounded-2xl border p-3.5 ${
                    item.is_read
                      ? "border-border bg-surface"
                      : "border-primary-border bg-primary-soft/50"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <StatusBadge tone={sev.tone} label={sev.label} />
                      <Badge tone="neutral">
                        {TYPE_LABELS[item.notification_type] ?? item.notification_type}
                      </Badge>
                    </div>
                    {item.is_resolved ? (
                      <Badge tone="success">Selesai</Badge>
                    ) : !item.is_read ? (
                      <span className="h-2 w-2 rounded-full bg-primary" aria-label="Belum dibaca" />
                    ) : null}
                  </div>
                  <p className="mt-2 text-sm font-semibold text-text-primary">{item.title}</p>
                  <p className="mt-1 text-xs leading-relaxed text-text-secondary">{item.message}</p>
                  <p className="mt-2 text-[11px] text-text-muted tabular-nums">
                    {formatDateTimeID(item.created_at)}
                  </p>
                  <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-border/70 pt-2.5">
                    <Link
                      href={actionTarget.href}
                      onClick={() => {
                        void handleMarkRead(item);
                        onClose();
                      }}
                      className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"
                    >
                      {actionTarget.label} <ArrowUpRight className="h-3.5 w-3.5" />
                    </Link>
                    {!item.is_read ? (
                      <button
                        type="button"
                        onClick={() => void handleMarkRead(item)}
                        className="text-xs font-medium text-text-secondary hover:text-primary cursor-pointer"
                      >
                        Tandai Dibaca
                      </button>
                    ) : null}
                    {canManage && !item.is_resolved ? (
                      <button
                        type="button"
                        onClick={() => {
                          setResolvingItem(item);
                          setResolveReason("");
                        }}
                        className="ml-auto inline-flex items-center gap-1 text-xs font-medium text-success hover:underline cursor-pointer"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Selesaikan
                      </button>
                    ) : null}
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
