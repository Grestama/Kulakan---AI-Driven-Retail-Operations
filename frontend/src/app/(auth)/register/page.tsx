import type { Metadata } from "next";
import { AuthExperience } from "@/features/auth/AuthExperience";

export const metadata: Metadata = {
  title: "Daftar UMKM",
  description: "Buat workspace UMKM baru dengan profil usaha dan kebijakan FEFO di Kulakan.",
};

export default function RegisterPage() {
  return <AuthExperience initialMode="register" />;
}
