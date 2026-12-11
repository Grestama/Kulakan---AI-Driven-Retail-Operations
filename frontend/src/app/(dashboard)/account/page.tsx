import type { Metadata } from "next";
import { AccountProfileSection } from "@/features/account/AccountProfileSection";

export const metadata: Metadata = {
  title: "Profil & Akun",
};

export default function AccountPage() {
  return <AccountProfileSection />;
}
