import * as React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { DataTable, FilterBar } from "@/components/ui";

interface SampleRow {
  id: string;
  name: string;
}

const ROWS_12: SampleRow[] = Array.from({ length: 12 }, (_, idx) => ({
  id: `row-${idx + 1}`,
  name: `Produk ${idx + 1}`,
}));

const ROWS_4: SampleRow[] = ROWS_12.slice(0, 4);

describe("DataTable anti-long-scroll dropdown & FilterBar sticky sub-navbar", () => {
  it("renders short tables (<= 6 rows) without extra pagination or collapse bars", () => {
    render(
      <DataTable
        columns={[{ key: "name", header: "Produk", render: (r) => r.name }]}
        data={ROWS_4}
        rowKey={(r) => r.id}
        caption="Produk singkat"
      />,
    );

    expect(screen.getByText("Produk 1")).toBeInTheDocument();
    expect(screen.getByText("Produk 4")).toBeInTheDocument();
    expect(screen.queryByLabelText("Jumlah baris ditampilkan")).not.toBeInTheDocument();
  });

  it("caps long tables at 6 rows by default, supports page stepping, row dropdown, and collapsing", async () => {
    const user = userEvent.setup();
    render(
      <DataTable
        columns={[{ key: "name", header: "Produk", render: (r) => r.name }]}
        data={ROWS_12}
        rowKey={(r) => r.id}
        caption="Daftar Produk Panjang"
      />,
    );

    // Defaults to first 6 rows so long lists do not cause excessive vertical scroll
    expect(screen.getByText("Produk 1")).toBeInTheDocument();
    expect(screen.getByText("Produk 6")).toBeInTheDocument();
    expect(screen.queryByText("Produk 7")).not.toBeInTheDocument();

    // Next page reveals rows 7-12
    await user.click(screen.getByRole("button", { name: "Halaman tabel berikutnya" }));
    expect(screen.getByText("Produk 7")).toBeInTheDocument();
    expect(screen.getByText("Produk 12")).toBeInTheDocument();
    expect(screen.queryByText("Produk 1")).not.toBeInTheDocument();

    // Row-count dropdown switches to show all 12 rows inside bounded scroll container
    await user.selectOptions(screen.getByLabelText("Jumlah baris ditampilkan"), "all");
    expect(screen.getByText("Produk 1")).toBeInTheDocument();
    expect(screen.getByText("Produk 12")).toBeInTheDocument();

    // Collapsible dropdown button folds the table cleanly
    const toggleBtn = screen.getByRole("button", { name: /Menampilkan 1–12 dari 12/i });
    await user.click(toggleBtn);
    expect(screen.queryByText("Produk 1")).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Daftar Produk Panjang \(12 data · Buka\)/i }),
    ).toBeInTheDocument();
  });

  it("renders FilterBar inside a sticky floating sub-navbar wrapper and supports mobile toggle", async () => {
    const user = userEvent.setup();
    const { container } = render(
      <FilterBar collapsibleOnMobile mobileLabel="Cari Produk" activeCount={2}>
        <input aria-label="Cari produk" />
      </FilterBar>,
    );

    const stickyWrapper = container.querySelector(".sticky");
    expect(stickyWrapper).not.toBeNull();

    const mobileToggle = screen.getByRole("button", { name: /Cari Produk/i });
    expect(mobileToggle).toHaveAttribute("aria-expanded", "false");
    await user.click(mobileToggle);
    expect(mobileToggle).toHaveAttribute("aria-expanded", "true");
  });
});
