import type { Metadata } from "next";
import { PosFeature } from "@/features/pos/PosFeature";

export const metadata: Metadata = {
  title: "Point of Sale",
};

export default function PosPage() {
  return <PosFeature />;
}
