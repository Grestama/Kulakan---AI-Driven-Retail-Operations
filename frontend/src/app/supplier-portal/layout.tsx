import type { ReactNode } from "react";
import { AppShell } from "@/components/layout/AppShell";

export default function SupplierPortalLayout({ children }: { children: ReactNode }) {
  return <AppShell>{children}</AppShell>;
}
