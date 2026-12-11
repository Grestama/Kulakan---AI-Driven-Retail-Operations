"use client";

import { useAuth } from "@/features/auth/AuthProvider";
import { DashboardFeature } from "@/features/dashboard/DashboardFeature";
import { AdminDashboardFeature } from "@/features/dashboard/AdminDashboardFeature";
import { DashboardSkeleton } from "@/components/feedback";

export function DashboardWorkspaceDispatcher() {
  const { user, status } = useAuth();

  if (status === "loading" || !user) {
    return <DashboardSkeleton />;
  }

  if (user.role === "store_admin") {
    return <AdminDashboardFeature />;
  }

  return <DashboardFeature />;
}
