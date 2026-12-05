import type { Metadata } from "next";
import { SuppliersFeature } from "@/features/suppliers/SuppliersFeature";

export const metadata: Metadata = {
  title: "Mitra Pemasok",
};

export default function SuppliersPage() {
  return <SuppliersFeature />;
}
