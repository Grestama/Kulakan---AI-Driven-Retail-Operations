import type { Metadata } from "next";
import { SupplierPortalFeature } from "@/features/suppliers/SupplierPortalFeature";

export const metadata: Metadata = {
  title: "Portal Pemasok",
};

export default function SupplierPortalPage() {
  return <SupplierPortalFeature />;
}
