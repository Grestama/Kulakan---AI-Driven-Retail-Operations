import Link from "next/link";
import { FileQuestion } from "lucide-react";
import { EmptyState } from "@/components/feedback/StateViews";
import { Button } from "@/components/ui/Button";

export default function NotFoundPage() {
  return (
    <main className="flex min-h-dvh items-center justify-center bg-bg p-4">
      <EmptyState
        icon={<FileQuestion className="h-6 w-6" aria-hidden="true" />}
        title="Halaman Tidak Ditemukan (404)"
        description="Alamat halaman yang Anda buka tidak tersedia atau telah dipindahkan."
        action={
          <Link href="/">
            <Button variant="primary">Kembali ke Beranda</Button>
          </Link>
        }
        className="w-full max-w-md"
      />
    </main>
  );
}
