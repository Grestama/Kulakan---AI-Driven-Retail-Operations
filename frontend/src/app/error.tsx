"use client";

import * as React from "react";
import Link from "next/link";
import { ErrorState } from "@/components/feedback/StateViews";
import { Button } from "@/components/ui/Button";

export default function RootError({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <main className="flex min-h-dvh items-center justify-center bg-bg p-4">
      <ErrorState
        title="Terjadi Gangguan pada Halaman"
        description="Halaman tidak dapat ditampilkan untuk sementara waktu."
        nextStep="Coba muat ulang halaman atau kembali ke halaman utama."
        onRetry={reset}
        action={
          <Link href="/">
            <Button variant="primary" size="sm">
              Kembali ke Beranda
            </Button>
          </Link>
        }
        className="w-full max-w-md"
      />
    </main>
  );
}
