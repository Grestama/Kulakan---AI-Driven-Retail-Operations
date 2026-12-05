import type { Metadata } from "next";
import { SettingsFeature } from "@/features/settings/SettingsFeature";

export const metadata: Metadata = {
  title: "Pengaturan",
};

export default function SettingsPage() {
  return <SettingsFeature />;
}
