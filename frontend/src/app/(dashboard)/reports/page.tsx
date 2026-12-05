import type { Metadata } from "next";
import { ReportsFeature } from "@/features/reports/ReportsFeature";

export const metadata: Metadata = {
  title: "Laporan Keuangan",
};

export default function ReportsPage() {
  return <ReportsFeature />;
}
