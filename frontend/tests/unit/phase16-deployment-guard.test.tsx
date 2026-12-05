import * as React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

import { ToastProvider } from "@/components/feedback/ToastProvider";
import { PosFeature } from "@/features/pos/PosFeature";
import { env } from "@/lib/config/env";
import { posService, productService, voiceService } from "@/services";
import { ApiClientError } from "@/types/api";

describe("Phase 16 Deployment Config & Manual AI Guard UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(productService, "listProducts").mockResolvedValue({
      items: [
        {
          id: "prod-1",
          store_id: "store-1",
          name: "Bakpia Pathok Original",
          normalized_name: "bakpia pathok original",
          category: "Makanan",
          unit: "kotak",
          sale_price: "25000.00",
          status: "active",
          shelf_life_days: 14,
          min_stock_threshold: 5,
          aliases: [],
          created_by: null,
          updated_by: null,
          created_at: "2026-12-05T00:00:00Z",
          updated_at: "2026-12-05T00:00:00Z",
        },
      ],
      total: 1,
      offset: 0,
      limit: 100,
    });
    vi.spyOn(posService, "listSales").mockResolvedValue({
      items: [],
      total: 0,
      offset: 0,
      limit: 10,
    });
  });

  it("exposes strictly public non-secret configuration via env.ts", () => {
    const keys = Object.keys(env);
    expect(keys).toEqual(
      expect.arrayContaining([
        "appName",
        "appEnv",
        "apiBaseUrl",
        "apiTimeoutMs",
        "csrfCookieName",
        "csrfHeaderName",
      ])
    );
    expect(JSON.stringify(env)).not.toMatch(/SECRET|SERVICE_ROLE|SERVER_KEY|DATABASE_URL/i);
  });

  it("does NOT call Voice AI on mount and degrades gracefully when AI is disabled (503)", async () => {
    const voiceSpy = vi.spyOn(voiceService, "processAudio").mockRejectedValueOnce(
      new ApiClientError({
        status: 503,
        code: "AI_INFERENCE_DISABLED",
        userTitle: "Layanan AI Nonaktif",
        userMessage:
          "Layanan AI suara belum diaktifkan secara manual (AI_INFERENCE_ENABLED=false). Gunakan input manual.",
        nextStep: "Gunakan katalog manual di POS untuk melanjutkan transaksi.",
      })
    );

    const { container } = render(
      <ToastProvider>
        <PosFeature />
      </ToastProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Bakpia Pathok Original")).toBeInTheDocument();
    });

    // Zero automatic AI inference calls on page load / mount
    expect(voiceSpy).not.toHaveBeenCalled();

    // Deliberate user audio upload triggers backend call -> clean 503 warning, manual POS intact
    const fileInput = container.querySelector('input[type="file"][accept="audio/*"]');
    expect(fileInput).not.toBeNull();
    const audioFile = new File([new Uint8Array([82, 73, 70, 70])], "order.wav", {
      type: "audio/wav",
    });
    fireEvent.change(fileInput!, { target: { files: [audioFile] } });

    await waitFor(() => {
      expect(
        screen.getByText(/Layanan AI suara belum diaktifkan secara manual/i)
      ).toBeInTheDocument();
    });

    expect(screen.getByText("Bakpia Pathok Original")).toBeInTheDocument();
  });
});
