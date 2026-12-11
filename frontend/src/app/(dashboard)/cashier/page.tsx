import type { Metadata } from "next";
import { CashierDashboardFeature } from "@/features/cashier/CashierDashboardFeature";

export const metadata: Metadata = {
  title: "Dashboard Kasir",
};

export default function CashierDashboardPage() {
  return <CashierDashboardFeature />;
}
