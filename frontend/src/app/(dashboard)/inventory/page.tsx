import type { Metadata } from "next";
import { InventoryFeature } from "@/features/inventory/InventoryFeature";

export const metadata: Metadata = {
  title: "Inventori & FEFO",
};

export default function InventoryPage() {
  return <InventoryFeature />;
}
