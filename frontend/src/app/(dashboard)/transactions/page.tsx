import type { Metadata } from "next";
import { CashierTransactionsFeature } from "@/features/cashier/CashierTransactionsFeature";

export const metadata: Metadata = {
  title: "Transaksi Saya",
};

export default function TransactionsPage() {
  return <CashierTransactionsFeature />;
}
