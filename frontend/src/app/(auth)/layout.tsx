import type { ReactNode } from "react";

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center bg-bg px-4 py-10 sm:px-6">
      {children}
      <footer className="mt-8 text-center text-xs text-text-muted">
        Kulakan &middot; Sistem Operasional Toko Oleh-Oleh &amp; Konsinyasi UMKM
      </footer>
    </main>
  );
}
