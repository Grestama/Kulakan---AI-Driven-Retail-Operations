import type { ReactNode } from "react";
import { SupplierPortalShell } from "@/components/layout/SupplierPortalShell";

export default function SupplierPortalLayout({ children }: { children: ReactNode }) {
  return <SupplierPortalShell>{children}</SupplierPortalShell>;
}
