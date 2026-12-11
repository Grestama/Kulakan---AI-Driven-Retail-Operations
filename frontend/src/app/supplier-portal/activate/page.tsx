import * as React from "react";
import { SupplierActivationFeature } from "@/features/suppliers/SupplierActivationFeature";

export default function SupplierActivatePage() {
  return (
    <React.Suspense fallback={null}>
      <SupplierActivationFeature />
    </React.Suspense>
  );
}
