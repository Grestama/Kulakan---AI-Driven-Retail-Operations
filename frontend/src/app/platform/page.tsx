import type { Metadata } from "next";
import { PlatformFeature } from "@/features/platform/PlatformFeature";

export const metadata: Metadata = {
  title: "Administrasi Platform",
};

export default function PlatformPage() {
  return <PlatformFeature />;
}
