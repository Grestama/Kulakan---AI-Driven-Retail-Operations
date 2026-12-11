import type { Metadata } from "next";
import { CashierShiftFeature } from "@/features/cashier/CashierShiftFeature";

export const metadata: Metadata = {
  title: "Shift Kasir",
};

export default function ShiftsPage() {
  return <CashierShiftFeature />;
}
