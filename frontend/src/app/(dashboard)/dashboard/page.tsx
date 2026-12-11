import type { Metadata } from "next";
import { DashboardWorkspaceDispatcher } from "@/features/dashboard/DashboardWorkspaceDispatcher";

export const metadata: Metadata = {
  title: "Dashboard",
};

export default function DashboardPage() {
  return <DashboardWorkspaceDispatcher />;
}
