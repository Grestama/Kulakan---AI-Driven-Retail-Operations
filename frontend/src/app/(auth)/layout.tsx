import type { ReactNode } from "react";
import { AmbientBackground } from "@/components/ui/AmbientVisuals";

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <main className="relative flex min-h-dvh flex-col items-center justify-center overflow-x-clip bg-bg px-4 py-8 sm:px-6 lg:px-10">
      <AmbientBackground variant="auth" />
      <div className="relative z-10 flex w-full max-w-6xl flex-col items-center justify-center">
        {children}
      </div>
      <footer className="relative z-10 mt-6 text-center text-xs text-text-muted">
        Kulakan &middot; Operasional UMKM
      </footer>
    </main>
  );
}
