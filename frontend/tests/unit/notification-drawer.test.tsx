import * as React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NotificationDrawer } from "@/features/notifications/NotificationDrawer";
import { AuthProvider } from "@/features/auth/AuthProvider";
import { ToastProvider } from "@/components/feedback/ToastProvider";
import { apiClient } from "@/lib/api/client";
import { BACKEND_ROLE_PERMISSIONS } from "@/lib/permissions/rbac";
import { clearAccessToken, setAccessToken } from "@/lib/auth/session-store";
import { authService, notificationService } from "@/services";
import type { AuthenticatedUser } from "@/types/auth";
import type { NotificationItem } from "@/types/notification";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/dashboard",
  useSearchParams: () => new URLSearchParams(),
}));

function makeOwner(): AuthenticatedUser {
  return {
    id: "u-owner",
    full_name: "Grestama",
    email: "owner@kulakan.id",
    role: "store_owner",
    store_id: "store-1",
    is_active: true,
    permissions: [...BACKEND_ROLE_PERMISSIONS.store_owner],
  };
}

const SAMPLE_NOTIFICATIONS: NotificationItem[] = [
  {
    id: "notif-1",
    store_id: "store-1",
    recipient_user_id: "u-owner",
    recipient_role: "store_owner",
    notification_type: "transaction_status",
    severity: "info",
    title: "Pembayaran QRIS KUL-DEMO-2026-027 terverifikasi otomatis",
    message: "Settlement Midtrans senilai Rp 210.000 tercatat pada shift SHF-DEMO-001.",
    related_entity_type: "transaction",
    related_entity_id: "tx-1",
    deduplication_key: "tx:tx-1",
    channel: "in_app",
    metadata: {},
    is_read: false,
    read_at: null,
    is_resolved: false,
    resolved_at: null,
    resolved_by: null,
    resolution_reason: null,
    created_at: "2026-12-12T03:29:00Z",
    updated_at: "2026-12-12T03:29:00Z",
  },
  {
    id: "notif-2",
    store_id: "store-1",
    recipient_user_id: "u-owner",
    recipient_role: "store_owner",
    notification_type: "report_approval_required",
    severity: "info",
    title: "Stock Opname OPN-DEMO-2026-002 menunggu persetujuan",
    message: "Diajukan oleh Rina Wijaya (Administrator) untuk verifikasi akhir hari.",
    related_entity_type: "stock_count",
    related_entity_id: "opn-1",
    deduplication_key: "opn:opn-1",
    channel: "in_app",
    metadata: {},
    is_read: true,
    read_at: "2026-12-12T03:25:00Z",
    is_resolved: false,
    resolved_at: null,
    resolved_by: null,
    resolution_reason: null,
    created_at: "2026-12-12T03:19:00Z",
    updated_at: "2026-12-12T03:25:00Z",
  },
];

describe("NotificationDrawer & service query mapping", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    clearAccessToken();
  });

  it("maps notification_type to backend `type` query param in notificationService", async () => {
    const getSpy = vi.spyOn(apiClient, "get").mockResolvedValue({
      items: [],
      total: 0,
      unread_count: 0,
      offset: 0,
      limit: 30,
    });

    await notificationService.listNotifications({
      notification_type: "expiry_warning",
      limit: 30,
      offset: 0,
    });

    expect(getSpy).toHaveBeenCalledWith("/notifications", {
      params: expect.objectContaining({
        type: "expiry_warning",
        limit: 30,
        offset: 0,
      }),
    });
  });

  it("renders clean single-label cards, filter strip, mark-read, and resolve actions", async () => {
    const user = userEvent.setup();
    setAccessToken("tok-owner-notif", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeOwner());
    const listSpy = vi.spyOn(notificationService, "listNotifications").mockResolvedValue({
      items: SAMPLE_NOTIFICATIONS,
      total: 2,
      unread_count: 1,
      offset: 0,
      limit: 30,
    });
    const markReadSpy = vi.spyOn(notificationService, "markAsRead").mockResolvedValue({
      ...SAMPLE_NOTIFICATIONS[0],
      is_read: true,
      read_at: "2026-12-12T04:00:00Z",
    });

    render(
      <ToastProvider>
        <AuthProvider>
          <NotificationDrawer open onClose={vi.fn()} />
        </AuthProvider>
      </ToastProvider>,
    );

    await waitFor(() => {
      expect(
        screen.getByText("Pembayaran QRIS KUL-DEMO-2026-027 terverifikasi otomatis"),
      ).toBeInTheDocument();
    });

    // Clean unread indicator & non-wrapped actions
    expect(screen.getByText("1 belum dibaca")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Tandai dibaca/i })).toBeInTheDocument();

    // Duplicate generic gray severity badge ("Informasi") removed; category pill shown once cleanly
    expect(screen.queryByText("Informasi")).not.toBeInTheDocument();
    expect(screen.getByText("Transaksi")).toBeInTheDocument();
    expect(screen.getByText("Persetujuan")).toBeInTheDocument();

    // Mark single notification read
    await user.click(screen.getByRole("button", { name: /^Dibaca$/i }));
    await waitFor(() => {
      expect(markReadSpy).toHaveBeenCalledWith("notif-1");
    });

    // Switch category filter -> passes notification_type to service
    await user.click(screen.getByRole("tab", { name: "Kedaluwarsa" }));
    await waitFor(() => {
      expect(listSpy).toHaveBeenLastCalledWith(
        expect.objectContaining({ notification_type: "expiry_warning" }),
      );
    });

    // Open resolve modal cleanly
    const resolveButtons = screen.getAllByRole("button", { name: /Selesaikan/i });
    await user.click(resolveButtons[0]);
    const dialog = screen.getByRole("dialog", { name: /Selesaikan Peringatan Operasional/i });
    expect(within(dialog).getByLabelText(/Alasan Penyelesaian/i)).toBeInTheDocument();
  });
});
