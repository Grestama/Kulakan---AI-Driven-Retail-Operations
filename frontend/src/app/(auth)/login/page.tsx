import type { Metadata } from "next";
import { AuthExperience } from "@/features/auth/AuthExperience";

export const metadata: Metadata = {
  title: "Masuk",
  description: "Masuk atau daftarkan workspace UMKM Anda di platform operasional Kulakan.",
};

export default function LoginPage() {
  return <AuthExperience initialMode="login" />;
}
