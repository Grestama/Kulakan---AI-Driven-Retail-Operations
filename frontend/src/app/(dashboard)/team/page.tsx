import type { Metadata } from "next";
import { TeamManagementFeature } from "@/features/team/TeamManagementFeature";

export const metadata: Metadata = {
  title: "Manajemen Akun Akses",
};

export default function TeamPage() {
  return <TeamManagementFeature />;
}
