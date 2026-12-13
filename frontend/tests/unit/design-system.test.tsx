import * as React from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  Button,
  DataTable,
  Input,
  PageHeader,
  TablePagination,
} from "@/components/ui";
import { LayoutDashboard } from "lucide-react";
import {
  ConfirmationDialog,
  EmptyState,
  ErrorState,
  ScenarioAlert,
} from "@/components/feedback";
import {
  CurrencyDisplay,
  ExpiryStatusBadge,
  NotificationIndicator,
  PaymentStatusBadge,
  StockStatusBadge,
  UserRoleBadge,
} from "@/components/shared";
import { formatCurrencyIDR } from "@/lib/utils/format";

describe("Design System Reusable Components & Accessibility", () => {
  it("formats Indonesian Rupiah accurately and renders CurrencyDisplay with tabular-nums", () => {
    expect(formatCurrencyIDR("125000.00")).toBe("Rp 125.000");
    expect(formatCurrencyIDR(0)).toBe("Rp 0");

    render(<CurrencyDisplay amount="75000.00" />);
    const el = screen.getByText("Rp 75.000");
    expect(el).toHaveClass("tabular-nums");
  });

  it("renders accessible Button loading/disabled states and Input error aria bindings", () => {
    render(
      <>
        <Button isLoading loadingText="Menyimpan...">
          Simpan
        </Button>
        <Input label="Nama Produk" required error="Nama produk wajib diisi." />
      </>,
    );

    const btn = screen.getByRole("button", { name: /menyimpan/i });
    expect(btn).toBeDisabled();
    expect(btn).toHaveAttribute("aria-busy", "true");

    const input = screen.getByLabelText(/nama produk/i);
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("alert")).toHaveTextContent("Nama produk wajib diisi.");
  });

  it("renders semantic Business Status Badges and PRD page 55 ScenarioAlert guidance", () => {
    render(
      <>
        <StockStatusBadge status="low_stock" />
        <StockStatusBadge status="unconfigured" />
        <PaymentStatusBadge status="paid" />
        <PaymentStatusBadge status="reconciliation_required" />
        <ExpiryStatusBadge status="near_expiry" daysRemaining={2} />
        <UserRoleBadge role="store_owner" />
        <NotificationIndicator unreadCount={120} />
        <ScenarioAlert scenario="invalid_supplier_qr" />
      </>,
    );

    expect(screen.getByText("Stok Kritis")).toBeInTheDocument();
    expect(screen.getByText("Batas Belum Diatur")).toBeInTheDocument();
    expect(screen.getByText("Lunas")).toBeInTheDocument();
    expect(screen.getByText("Perlu Rekonsiliasi")).toBeInTheDocument();
    expect(screen.getByText("Sisa 2 Hari")).toBeInTheDocument();
    expect(screen.getByText("Pemilik Toko")).toBeInTheDocument();
    expect(screen.getByText("99+")).toBeInTheDocument();
    expect(screen.getByText("QR pemasok tidak valid")).toBeInTheDocument();
  });

  it("renders DataTable, EmptyState, Pagination, ErrorState retry, and ConfirmationDialog Escape", async () => {
    const user = userEvent.setup();
    const onOffsetChange = vi.fn();
    const onRetry = vi.fn();
    const onClose = vi.fn();
    const onConfirm = vi.fn();

    render(
      <>
        <DataTable
          columns={[{ key: "name", header: "Produk", render: (r: { name: string }) => r.name }]}
          data={[]}
          rowKey={(r) => r.name}
          emptyState={<EmptyState title="Belum ada produk" description="Mulai tambahkan produk." />}
        />
        <TablePagination total={45} offset={0} limit={20} onOffsetChange={onOffsetChange} />
        <ErrorState onRetry={onRetry} requestId="req-abc-123" />
        <ConfirmationDialog
          open
          onClose={onClose}
          onConfirm={onConfirm}
          title="Konfirmasi Perubahan"
          description="Apakah Anda yakin ingin melanjutkan?"
        />
      </>,
    );

    expect(screen.getByText("Belum ada produk")).toBeInTheDocument();
    expect(screen.getByText("Ref: req-abc-123")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /berikutnya/i }));
    expect(onOffsetChange).toHaveBeenCalledWith(20);

    await user.click(screen.getByRole("button", { name: /coba lagi/i }));
    expect(onRetry).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole("button", { name: /ya, lanjutkan/i }));
    expect(onConfirm).toHaveBeenCalledTimes(1);

    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("enforces single-line zero-overtext Buttons (with soft variant) and colorful PageHeader without verbose description", () => {
    render(
      <>
        <PageHeader
          title="Dashboard Ringkas"
          icon={<LayoutDashboard className="h-5 w-5" />}
          accentTone="secondary"
          helpHref="/guide"
          actions={
            <Button variant="soft" size="sm">
              Panduan Cepat
            </Button>
          }
        />
      </>,
    );

    expect(screen.getByRole("heading", { name: "Dashboard Ringkas" })).toBeInTheDocument();
    const helpLink = screen.getByRole("link", { name: /Buka panduan & FAQ/i });
    expect(helpLink).toHaveAttribute("href", "/guide");

    const softBtn = screen.getByRole("button", { name: /Panduan Cepat/i });
    expect(softBtn).toHaveClass("whitespace-nowrap");
    expect(softBtn).toHaveClass("border-2");
    expect(softBtn.querySelector("span.truncate")).toBeInTheDocument();
  });
});
