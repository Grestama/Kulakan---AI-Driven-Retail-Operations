import * as React from "react";
import type { Metadata } from "next";
import { SupplierQrAccessFeature } from "@/features/suppliers/SupplierQrAccessFeature";
import { LoadingState } from "@/components/feedback/StateViews";

export const metadata: Metadata = {
  title: "Verifikasi QR Pemasok",
};

export default function SupplierPortalQrPage() {
  return (
    <React.Suspense
      fallback={
        <div className="flex min-h-dvh items-center justify-center p-6">
          <LoadingState
            title="Memuat verifikasi QR pemasok..."
            description="Mohon tunggu sebentar."
            className="w-full max-w-md"
          />
        </div>
      }
    >
      <SupplierQrAccessFeature />
    </React.Suspense>
  );
}
