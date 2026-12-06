import * as React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import {
  AppSplashLoader,
  DashboardSkeleton,
  Drawer,
  InlineLoader,
  KulakanMotionLoader,
  LoadingState,
  Modal,
  OcrWorkspaceSkeleton,
  OperationStatusBanner,
  PosCatalogSkeleton,
  PosSkeleton,
  ReportsSkeleton,
  SupplierPortalSkeleton,
  TableModuleSkeleton,
} from "@/components/feedback";
import { NavigationProgressBar } from "@/components/navigation/NavigationProgressBar";
import { Button, ScrollReveal } from "@/components/ui";
import { KULAKAN_MOTION } from "@/styles/tokens";

let mockedPathname = "/dashboard";

vi.mock("next/navigation", () => ({
  usePathname: () => mockedPathname,
}));

function mockReducedMotion(reduced: boolean) {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    configurable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: query === "(prefers-reduced-motion: reduce)" ? reduced : false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
}

describe("Phase 19 — Motion System, Adaptive Loaders & Smooth Interactions", () => {
  beforeEach(() => {
    mockedPathname = "/dashboard";
    mockReducedMotion(false);
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("exports unified motion duration and easing tokens", () => {
    expect(KULAKAN_MOTION.durationFastMs).toBe(160);
    expect(KULAKAN_MOTION.durationNormalMs).toBe(220);
    expect(KULAKAN_MOTION.durationSlowMs).toBe(340);
    expect(KULAKAN_MOTION.durationOverlayExitMs).toBe(140);
    expect(KULAKAN_MOTION.durationNavDebounceMs).toBe(140);
    expect(KULAKAN_MOTION.durationLoaderMs).toBe(1500);
    expect(KULAKAN_MOTION.easePop).toContain("cubic-bezier");
    expect(KULAKAN_MOTION.easeEmphasizedAccel).toContain("cubic-bezier");
  });

  it("renders Kulakan branded loaders with accessible status roles and semantic theme tokens", () => {
    const { container } = render(
      <div>
        <KulakanMotionLoader size="sm" label="Memuat kecil" />
        <KulakanMotionLoader size="lg" label="Memuat besar" />
        <AppSplashLoader title="Menyiapkan Kulakan..." />
        <InlineLoader label="Memperbarui ringkasan..." />
        <LoadingState title="Memuat modul..." />
      </div>,
    );

    expect(screen.getByRole("status", { name: "Memuat kecil" })).toBeInTheDocument();
    expect(screen.getByRole("status", { name: "Memuat besar" })).toBeInTheDocument();
    expect(screen.getByText("Memperbarui ringkasan...")).toBeInTheDocument();
    expect(screen.getAllByText("Memuat modul...").length).toBeGreaterThanOrEqual(1);
    // Uses semantic CSS custom properties so Light & Dark themes adapt automatically
    expect(container.innerHTML).toContain("var(--color-primary)");
    expect(container.innerHTML).toContain("var(--color-secondary)");
    expect(container.innerHTML).toContain("var(--color-brand-badge)");
  });

  it("renders OperationStatusBanner honestly as indeterminate with zero fabricated percentages", () => {
    const { container } = render(
      <OperationStatusBanner
        tone="info"
        label="Mengunggah & memproses dokumen nota..."
        description="Foto nota asli sedang dibaca oleh server OCR."
      />,
    );

    expect(screen.getByRole("status")).toHaveTextContent("Mengunggah & memproses dokumen nota...");
    expect(container.textContent).not.toMatch(/\b\d+\s*%/);
  });

  it("renders all content-matched skeleton presets with accessible status landmarks", () => {
    const { container } = render(
      <div>
        <DashboardSkeleton includeHeader />
        <PosSkeleton />
        <PosCatalogSkeleton count={4} />
        <TableModuleSkeleton kpiCount={3} rows={3} />
        <OcrWorkspaceSkeleton />
        <ReportsSkeleton includeHeader={false} />
        <SupplierPortalSkeleton />
      </div>,
    );

    expect(screen.getByRole("status", { name: "Memuat ringkasan dashboard..." })).toBeInTheDocument();
    expect(screen.getByRole("status", { name: "Memuat Point of Sale..." })).toBeInTheDocument();
    expect(screen.getByRole("status", { name: "Memuat Scan Nota OCR..." })).toBeInTheDocument();
    expect(screen.getByRole("status", { name: "Memuat Laporan Keuangan..." })).toBeInTheDocument();
    expect(screen.getByRole("status", { name: "Memuat Portal Pemasok..." })).toBeInTheDocument();
    expect(container.querySelectorAll(".animate-shimmer").length).toBeGreaterThan(20);
  });

  it("debounces NavigationProgressBar by 140ms on internal clicks, ignores external/hash/same-route, and clears on pathname change", () => {
    window.history.pushState({}, "", "/dashboard");
    const preventNav = (e: React.MouseEvent<HTMLAnchorElement>) => e.preventDefault();
    const { rerender } = render(
      <div>
        <NavigationProgressBar />
        <a href="/pos" onClick={preventNav}>
          Ke POS
        </a>
        <a href="#ringkasan" onClick={preventNav}>
          Ke Hash
        </a>
        <a href="/dashboard" onClick={preventNav}>
          Sama
        </a>
        <a href="https://example.com" target="_blank" rel="noreferrer" onClick={preventNav}>
          Eksternal
        </a>
      </div>,
    );

    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();

    // Ignored link types must never trigger progress bar
    fireEvent.click(screen.getByText("Ke Hash"));
    fireEvent.click(screen.getByText("Sama"));
    fireEvent.click(screen.getByText("Eksternal"));
    act(() => {
      vi.advanceTimersByTime(300);
    });
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();

    // Internal link click stays hidden before 140ms debounce
    fireEvent.click(screen.getByText("Ke POS"));
    act(() => {
      vi.advanceTimersByTime(100);
    });
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();

    // Appears once debounce passes
    act(() => {
      vi.advanceTimersByTime(50);
    });
    expect(screen.getByRole("progressbar", { name: "Memuat halaman berikutnya" })).toBeInTheDocument();

    // Disappears immediately once pathname updates
    mockedPathname = "/pos";
    rerender(
      <div>
        <NavigationProgressBar />
        <a href="/pos">Ke POS</a>
      </div>,
    );
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });

  it("keeps ScrollReveal children visible under reduced motion or when IntersectionObserver is absent", () => {
    mockReducedMotion(true);
    const { container } = render(
      <ScrollReveal>
        <p>Bagian analitik lanjutan</p>
      </ScrollReveal>,
    );

    expect(screen.getByText("Bagian analitik lanjutan")).toBeInTheDocument();
    expect(container.firstElementChild?.className).toContain("kulakan-reveal-visible");
  });

  it("plays graceful GPU exit on Modal/Drawer and restores focus to trigger button", () => {
    function Demo() {
      const [open, setOpen] = React.useState(false);
      const [drawerOpen, setDrawerOpen] = React.useState(false);
      return (
        <div>
          <button type="button" onClick={() => setOpen(true)}>
            Buka Modal
          </button>
          <button type="button" onClick={() => setDrawerOpen(true)}>
            Buka Drawer
          </button>
          <Modal open={open} onClose={() => setOpen(false)} title="Konfirmasi Tes">
            <p>Isi modal</p>
          </Modal>
          <Drawer open={drawerOpen} onClose={() => setDrawerOpen(false)} title="Panel Tes">
            <p>Isi drawer</p>
          </Drawer>
        </div>
      );
    }

    render(<Demo />);

    const trigger = screen.getByRole("button", { name: "Buka Modal" });
    trigger.focus();
    fireEvent.click(trigger);
    expect(screen.getByRole("dialog", { name: "Konfirmasi Tes" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Tutup dialog" }));
    // Immediately hidden from accessibility tree while exiting & focus restored
    expect(screen.queryByRole("dialog", { name: "Konfirmasi Tes" })).not.toBeInTheDocument();
    expect(document.activeElement).toBe(trigger);
    expect(screen.getByText("Isi modal")).toBeInTheDocument();

    // Unmounts cleanly after OVERLAY_EXIT_MS (140ms)
    act(() => {
      vi.advanceTimersByTime(150);
    });
    expect(screen.queryByText("Isi modal")).not.toBeInTheDocument();

    // Drawer skips exit delay when prefers-reduced-motion is active
    mockReducedMotion(true);
    const drawerBtn = screen.getByRole("button", { name: "Buka Drawer" });
    drawerBtn.focus();
    fireEvent.click(drawerBtn);
    expect(screen.getByRole("dialog", { name: "Panel Tes" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Tutup panel" }));
    expect(screen.queryByText("Isi drawer")).not.toBeInTheDocument();
    expect(document.activeElement).toBe(drawerBtn);
  });

  it("uses ButtonOrbitSpinner and blocks duplicate submissions while Button isLoading", () => {
    const onSubmit = vi.fn();
    const { container } = render(
      <Button isLoading loadingText="Menyimpan..." onClick={onSubmit}>
        Simpan
      </Button>,
    );

    const btn = screen.getByRole("button", { name: "Menyimpan..." });
    expect(btn).toBeDisabled();
    expect(btn).toHaveAttribute("aria-busy", "true");
    expect(container.querySelector(".animate-orbit")).not.toBeNull();

    fireEvent.click(btn);
    expect(onSubmit).not.toHaveBeenCalled();
  });
});
