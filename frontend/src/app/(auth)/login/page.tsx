import * as React from "react";
import type { Metadata } from "next";
import { LoginForm } from "@/features/auth/LoginForm";
import { LoadingState } from "@/components/feedback/StateViews";

export const metadata: Metadata = {
  title: "Masuk",
  description: "Masuk ke platform administrasi operasional Kulakan.",
};

export default function LoginPage() {
  return (
    <React.Suspense
      fallback={
        <LoadingState
          title="Memuat halaman masuk..."
          description="Mohon tunggu sebentar."
          className="w-full max-w-md"
        />
      }
    >
      <LoginForm />
    </React.Suspense>
  );
}
