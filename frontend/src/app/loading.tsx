import { LoadingState } from "@/components/feedback/StateViews";

export default function RootLoading() {
  return (
    <main className="flex min-h-dvh items-center justify-center bg-bg p-4">
      <LoadingState
        title="Memuat halaman..."
        description="Mohon tunggu sebentar."
        className="w-full max-w-md"
      />
    </main>
  );
}
