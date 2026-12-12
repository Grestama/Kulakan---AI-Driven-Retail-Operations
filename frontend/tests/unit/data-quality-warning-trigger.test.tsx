import * as React from "react";
import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  DataQualityWarningTrigger,
  summarizeDataQualityWarnings,
} from "@/components/shared";
import type { DataQualityWarning } from "@/types/dashboard";

const SAMPLE_WARNINGS: DataQualityWarning[] = [
  {
    code: "UNRESOLVED_AGREEMENT_TERMS",
    severity: "blocking",
    message:
      "Perjanjian AGR-DEMO-2026-01 (UMKM Bakpia Bu Sari): Perjanjian konsinyasi belum mencantumkan skema bagi hasil yang eksplisit.",
  },
  {
    code: "UNRESOLVED_AGREEMENT_TERMS",
    severity: "blocking",
    message:
      "Perjanjian AGR-DEMO-2026-01 (UMKM Bakpia Bu Sari): Perjanjian konsinyasi belum mencantumkan skema bagi hasil yang eksplisit.",
  },
  {
    code: "MISSING_SALE_STOCK_ALLOCATION",
    severity: "blocking",
    message:
      "Transaksi KUL-DEMO-2026-025 produk 'Paket Sate Taichan' memiliki 2 unit tanpa jejak batch FEFO (belum dapat dipisahkan antara milik toko dan konsinyasi).",
  },
  {
    code: "MISSING_SALE_STOCK_ALLOCATION",
    severity: "blocking",
    message:
      "Transaksi KUL-DEMO-2026-026 produk 'Bakpia Kacang Hijau' memiliki 3 unit tanpa jejak batch FEFO (belum dapat dipisahkan antara milik toko dan konsinyasi).",
  },
];

describe("DataQualityWarningTrigger", () => {
  it("renders nothing when warnings list is empty", () => {
    const { container } = render(<DataQualityWarningTrigger warnings={[]} />);
    expect(container.firstChild).toBeNull();
  });

  it("deduplicates identical warnings and extracts short scannable items", () => {
    const summary = summarizeDataQualityWarnings(SAMPLE_WARNINGS);

    expect(summary.totalRaw).toBe(4);
    expect(summary.totalUnique).toBe(3);
    expect(summary.hasBlocking).toBe(true);
    expect(summary.groups).toHaveLength(2);

    const agrGroup = summary.groups.find((g) => g.id === "consignment_terms");
    expect(agrGroup?.items).toHaveLength(1);
    expect(agrGroup?.items[0].code).toBe("AGR-DEMO-2026-01");
    expect(agrGroup?.items[0].label).toBe("UMKM Bakpia Bu Sari");
    expect(agrGroup?.items[0].repeatCount).toBe(2);

    const fefoGroup = summary.groups.find((g) => g.id === "batch_allocation");
    expect(fefoGroup?.items).toHaveLength(2);
    expect(fefoGroup?.items[0].code).toBe("KUL-DEMO-2026-025");
    expect(fefoGroup?.items[0].label).toBe("Paket Sate Taichan");
    expect(fefoGroup?.items[0].meta).toBe("2 unit");
  });

  it("shows a compact trigger button and opens a grouped, filterable modal popup when clicked", async () => {
    const user = userEvent.setup();
    render(<DataQualityWarningTrigger warnings={SAMPLE_WARNINGS} />);

    // Compact trigger visible; verbose backend paragraph hidden before clicking
    const trigger = screen.getByRole("button", { name: /Peringatan Data/i });
    expect(trigger).toBeInTheDocument();
    expect(trigger).toHaveTextContent("3");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    await user.click(trigger);

    const dialog = screen.getByRole("dialog", { name: /Peringatan Kelengkapan Data/i });
    expect(dialog).toBeInTheDocument();
    expect(within(dialog).getByText("Bagi Hasil Belum Lengkap")).toBeInTheDocument();
    expect(within(dialog).getByText("Transaksi Tanpa Jejak Batch FEFO")).toBeInTheDocument();
    expect(within(dialog).getByText("AGR-DEMO-2026-01")).toBeInTheDocument();
    expect(within(dialog).getByText("UMKM Bakpia Bu Sari")).toBeInTheDocument();
    expect(within(dialog).getByText("Paket Sate Taichan")).toBeInTheDocument();
    expect(within(dialog).getByText("2 unit")).toBeInTheDocument();

    // Filter tabs let user inspect one category cleanly
    await user.click(within(dialog).getByRole("tab", { name: /Batch FEFO/i }));
    expect(within(dialog).queryByText("Bagi Hasil Belum Lengkap")).not.toBeInTheDocument();
    expect(within(dialog).getByText("Transaksi Tanpa Jejak Batch FEFO")).toBeInTheDocument();

    // Action link navigates to fix the root cause
    const actionLink = within(dialog).getByRole("link", { name: /Cek Stok & Batch/i });
    expect(actionLink).toHaveAttribute("href", "/inventory");

    // Close dialog cleanly
    await user.click(within(dialog).getByRole("button", { name: "Mengerti" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});
