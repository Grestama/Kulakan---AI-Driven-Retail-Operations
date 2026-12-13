"use client";

import * as React from "react";
import Link from "next/link";
import {
  ArrowUpRight,
  BookOpen,
  Boxes,
  CheckCircle2,
  ChevronDown,
  ClipboardCheck,
  FileBarChart2,
  FileCheck2,
  HelpCircle,
  Layers,
  Package,
  QrCode,
  ScanLine,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  TrendingUp,
  Users,
} from "lucide-react";
import { useAuth } from "@/features/auth/AuthProvider";
import { canAccessRoute } from "@/lib/permissions/rbac";
import {
  AmbientBackground,
  Badge,
  Button,
  Card,
  CardContent,
  CardTitle,
  PageHeader,
  SearchInput,
  Tabs,
} from "@/components/ui";

type GuideTab = "howto" | "faq" | "requirements";
type FaqCategory = "semua" | "nota" | "stok" | "belanja" | "pemasok" | "laporan";
type StepTone = "primary" | "secondary" | "success" | "warning" | "info";

const STEP_TONE_CLASSES: Record<StepTone, string> = {
  primary: "border-primary-border bg-primary-soft text-primary",
  secondary: "border-secondary-border bg-secondary-soft text-on-secondary-container",
  success: "border-success-border bg-success-soft text-success",
  warning: "border-warning-border bg-warning-soft text-warning",
  info: "border-info-border bg-info-soft text-info",
};

const POLICY_TONE_CLASSES: Record<PolicyCard["tone"], string> = {
  info: "border-info-border bg-info-soft text-info",
  warning: "border-warning-border bg-warning-soft text-warning",
  success: "border-success-border bg-success-soft text-success",
  neutral: "border-primary-border bg-primary-soft text-primary",
};

interface WorkflowStep {
  id: string;
  stepNumber: string;
  title: string;
  summary: string;
  bullets: string[];
  href: string;
  ctaLabel: string;
  icon: React.ReactNode;
  tone: StepTone;
  tag?: string;
}

interface FaqItem {
  id: string;
  category: Exclude<FaqCategory, "semua">;
  question: string;
  answer: string;
}

interface PolicyCard {
  id: string;
  title: string;
  badge: string;
  tone: "info" | "warning" | "success" | "neutral";
  icon: React.ReactNode;
  points: string[];
}

const WORKFLOW_STEPS: WorkflowStep[] = [
  {
    id: "step-nota",
    stepNumber: "01",
    title: "Catat Pembelian & Scan Nota",
    summary: "Unggah foto nota atau catat pembelian manual agar stok tercatat rapi sejak awal.",
    bullets: [
      "Buka menu Scan Nota lalu unggah/foto nota belanja (JPG, PNG, atau WEBP).",
      "Periksa hasil baca otomatis (nama bahan, jumlah, harga, dan pemasok), koreksi bila perlu.",
      "Konfirmasi pembelian agar stok resmi masuk ke daftar batch inventori.",
    ],
    href: "/ocr",
    ctaLabel: "Buka Scan Nota",
    icon: <ScanLine className="h-5 w-5" />,
    tone: "secondary",
    tag: "Alur Utama",
  },
  {
    id: "step-stok",
    stepNumber: "02",
    title: "Pantau Stok & Urutan FEFO",
    summary: "Gunakan bahan dengan masa simpan paling dekat terlebih dahulu agar tidak terbuang.",
    bullets: [
      "Cek daftar batch aktif berdasarkan tanggal kedaluwarsa (First Expired, First Out).",
      "Segera periksa label kemasan untuk batch berstatus 'Perlu Cek ED'.",
      "Catat resep menu, waste dapur, dan stock opname akhir hari di halaman Stok & Batch.",
    ],
    href: "/inventory",
    ctaLabel: "Buka Stok & Batch",
    icon: <Layers className="h-5 w-5" />,
    tone: "success",
    tag: "Alur Utama",
  },
  {
    id: "step-prioritas",
    stepNumber: "03",
    title: "Gunakan Prioritas Hari Ini",
    summary: "Dashboard merangkum 3 aksi harian: Pakai Dulu, Beli Dulu, dan Harga Naik.",
    bullets: [
      "Pakai Dulu: daftar batch mendesak yang wajib diprioritaskan hari ini.",
      "Beli Dulu: rekomendasi restock untuk besok berdasarkan batas minimum stok.",
      "Harga Naik: peringatan saat harga beli pemasok yang sama naik dibanding nota sebelumnya.",
    ],
    href: "/dashboard",
    ctaLabel: "Lihat Dashboard",
    icon: <TrendingUp className="h-5 w-5" />,
    tone: "warning",
    tag: "Harian",
  },
  {
    id: "step-katalog",
    stepNumber: "04",
    title: "Kelola Katalog & Mitra Pemasok",
    summary: "Rapikan daftar bahan baku, batas minimum stok, serta data mitra pemasok.",
    bullets: [
      "Tambahkan bahan/produk beserta satuan dasar, masa simpan, dan batas minimum stok.",
      "Tambahkan variasi nama (alias) agar pencarian & kasir suara lebih akurat.",
      "Kelola data pemasok, undangan Portal Pemasok, dan QR identitas mitra.",
    ],
    href: "/products",
    ctaLabel: "Buka Katalog",
    icon: <Package className="h-5 w-5" />,
    tone: "primary",
    tag: "Pendukung",
  },
  {
    id: "step-laporan",
    stepNumber: "05",
    title: "Pantau Laporan & Persetujuan",
    summary: "Tinjau omzet, pengeluaran, estimasi laba, serta ekspor laporan periode.",
    bullets: [
      "Filter analitik keuangan sesuai periode yang diinginkan (hari ini, 7 hari, bulan ini, atau kustom).",
      "Pemilik Toko dapat meninjau dan menyetujui laporan periode sebelum ekspor.",
      "Atur ambang batas peringatan kedaluwarsa & notifikasi di menu Pengaturan.",
    ],
    href: "/reports",
    ctaLabel: "Buka Laporan",
    icon: <FileBarChart2 className="h-5 w-5" />,
    tone: "info",
    tag: "Pendukung",
  },
  {
    id: "step-opsional",
    stepNumber: "06",
    title: "Modul Opsional: Kasir POS & Konsinyasi",
    summary: "Aktifkan jika toko melayani transaksi kasir langsung atau barang titip jual.",
    bullets: [
      "Kasir POS mendukung input keranjang manual/suara dan pembayaran Tunai atau QRIS.",
      "Konsinyasi memisahkan stok titipan pemasok dari stok milik toko agar bagi hasil transparan.",
      "Pemasok dapat memantau stok titipan miliknya secara terpisah melalui Portal Pemasok.",
    ],
    href: "/pos",
    ctaLabel: "Buka Kasir POS",
    icon: <ShoppingBag className="h-5 w-5" />,
    tone: "secondary",
    tag: "Opsional",
  },
];

const FAQ_CATEGORIES: Array<{ value: FaqCategory; label: string }> = [
  { value: "semua", label: "Semua" },
  { value: "nota", label: "Nota & OCR" },
  { value: "stok", label: "Stok & FEFO" },
  { value: "belanja", label: "Belanja & Harga" },
  { value: "pemasok", label: "Pemasok & QR" },
  { value: "laporan", label: "Laporan & Akun" },
];

const FAQ_ITEMS: FaqItem[] = [
  {
    id: "faq-status-nota",
    category: "nota",
    question: "Apa beda status 'Disetujui — Belum Masuk Stok' dan 'Berhasil Disimpan (Stok)'?",
    answer:
      "Status 'Disetujui — Belum Masuk Stok' berarti hasil baca nota sudah Anda verifikasi namun belum diposting menjadi batch stok. Setelah dikonfirmasi ke inventori, status berubah menjadi 'Berhasil Disimpan (Stok)' dan saldo bahan otomatis bertambah.",
  },
  {
    id: "faq-ocr-inactive",
    category: "nota",
    question: "Bagaimana jika mesin OCR otomatis sedang belum aktif?",
    answer:
      "Anda tetap bisa mencatat pembelian tanpa hambatan. Gunakan tombol 'Catat Manual' di halaman Scan Nota atau tambahkan batch langsung di halaman Stok & Batch. Semua perhitungan stok, FEFO, dan laporan tetap berjalan normal.",
  },
  {
    id: "faq-prioritas-aturan",
    category: "belanja",
    question: "Apakah rekomendasi 'Prioritas Hari Ini' dibuat dari tebakan AI?",
    answer:
      "Tidak. Rekomendasi Pakai Dulu, Beli Dulu, dan Harga Naik dihitung dengan aturan pasti (deterministik) dari data nyata toko Anda: tanggal kedaluwarsa batch, batas minimum stok, serta perbandingan nota pembelian terverifikasi.",
  },
  {
    id: "faq-harga-naik",
    category: "belanja",
    question: "Mengapa peringatan 'Harga Naik' masih kosong?",
    answer:
      "Perbandingan harga hanya muncul setelah tersedia minimal 2 nota pembelian terverifikasi untuk bahan yang sama dari pemasok yang sama. Ini mencegah peringatan palsu akibat perbedaan merek atau pemasok.",
  },
  {
    id: "faq-fefo-unknown",
    category: "stok",
    question: "Apa itu urutan FEFO dan bagaimana perlakuan batch tanpa tanggal ED?",
    answer:
      "FEFO (First Expired, First Out) memprioritaskan pemakaian batch yang tanggal kedaluwarsanya paling dekat. Batch tanpa tanggal ED tidak diberi tanggal perkiraan fiktif—statusnya ditandai 'Perlu Cek ED' sampai Anda memperbarui tanggal dari label kemasan.",
  },
  {
    id: "faq-stok-belanja",
    category: "belanja",
    question: "Bagaimana sistem menghitung jumlah rekomendasi 'Beli Dulu untuk Besok'?",
    answer:
      "Sistem menghitung proyeksi stok layak pakai besok = (Stok Layak Pakai + Pembelian Masuk Terkonfirmasi − Reservasi), lalu membandingkannya dengan Batas Minimum Stok yang Anda atur pada katalog produk. Batch kedaluwarsa otomatis dikeluarkan.",
  },
  {
    id: "faq-qr-bedanya",
    category: "pemasok",
    question: "Apa perbedaan QR Identitas Pemasok dengan QRIS Pembayaran?",
    answer:
      "QR Identitas Pemasok hanya berisi kode identitas mitra untuk aktivasi Portal Pemasok dan konfirmasi serah terima barang titipan—tidak mengandung data pembayaran. QRIS Pembayaran khusus dipakai di Kasir POS untuk menerima pembayaran pelanggan.",
  },
  {
    id: "faq-notifikasi-baca",
    category: "stok",
    question: "Apakah menandai notifikasi sebagai 'dibaca' otomatis menyelesaikan masalah stok?",
    answer:
      "Tidak. Menandai dibaca hanya menghapus penanda belum dibaca. Peringatan operasional baru selesai otomatis setelah kondisi fisiknya ditangani (misalnya stok ditambah, batch kedaluwarsa disesuaikan, atau rekonsiliasi diselesaikan).",
  },
  {
    id: "faq-laporan-formal",
    category: "laporan",
    question: "Apakah laporan keuangan Kulakan merupakan laporan akuntansi/pajak formal?",
    answer:
      "Laporan di Kulakan dirancang sebagai ringkasan operasional manajemen berbasis data transaksi, pengeluaran, dan harga beli batch aktual. Untuk pelaporan pajak atau audit akuntansi formal, konsultasikan bersama akuntan atau pembukuan resmi usaha Anda.",
  },
  {
    id: "faq-qris-lunas",
    category: "laporan",
    question: "Kapan transaksi QRIS di Kasir POS dinyatakan 'Lunas'?",
    answer:
      "Transaksi QRIS hanya berubah menjadi 'Lunas' setelah server menerima konfirmasi pembayaran resmi (webhook terverifikasi). Aplikasi tidak menandai lunas hanya berdasarkan klaim atau tampilan layar sementara.",
  },
  {
    id: "faq-katalog-alias",
    category: "stok",
    question: "Untuk apa fitur Alias Nama di Katalog Produk?",
    answer:
      "Alias membantu pembacaan nota OCR, pencarian katalog, dan Kasir Suara mengenali variasi penulisan atau sebutan bahan yang sama (misalnya 'gula pasir' dan 'gula putih') agar langsung terhubung ke stok yang tepat.",
  },
  {
    id: "faq-konsinyasi-skema",
    category: "pemasok",
    question: "Bagaimana alur barang titip jual (konsinyasi) dan bagi hasil?",
    answer:
      "Buat perjanjian bagi hasil eksplisit per pemasok (persentase atau harga setor tetap), lalu catat barang masuk sebagai nota konsinyasi. Saat barang dikonfirmasi, stok masuk sebagai batch konsinyasi dan hak bagi hasil terhitung otomatis di Laporan Periode.",
  },
  {
    id: "faq-shift-kasir",
    category: "laporan",
    question: "Bagaimana aturan buka dan tutup shift kasir?",
    answer:
      "Kasir membuka shift dengan mencatat modal kas awal di laci. Selama shift berjalan, penjualan Tunai dan QRIS tercatat terpisah; saat tutup shift, kasir memverifikasi uang fisik laci (tidak termasuk QRIS) agar selisih kas terdokumentasi permanen.",
  },
];

const POLICY_CARDS: PolicyCard[] = [
  {
    id: "pol-ocr",
    title: "Persyaratan Foto Nota & Verifikasi",
    badge: "Scan Nota",
    tone: "info",
    icon: <FileCheck2 className="h-5 w-5" />,
    points: [
      "Format gambar yang didukung: JPG, JPEG, PNG, dan WEBP dengan pencahayaan jelas serta teks tidak buram.",
      "Setiap hasil pembacaan OCR wajib diperiksa manusia (Human-in-the-Loop) sebelum masuk ke stok.",
      "Sistem mendeteksi potensi nota duplikat secara otomatis agar stok dan pengeluaran tidak tercatat ganda.",
    ],
  },
  {
    id: "pol-expiry",
    title: "Kebijakan Masa Simpan & FEFO",
    badge: "Inventori",
    tone: "warning",
    icon: <Boxes className="h-5 w-5" />,
    points: [
      "Kebijakan Inklusif (default): batch masih dianggap layak pakai hingga akhir hari tanggal kedaluwarsa.",
      "Kebijakan Eksklusif: batch dianggap tidak layak pakai tepat pada tanggal kedaluwarsa.",
      "Ambang peringatan kedaluwarsa (misal H-3 atau H-7) dapat disesuaikan kapan saja di menu Pengaturan.",
    ],
  },
  {
    id: "pol-procurement",
    title: "Syarat Rekomendasi Belanja & Harga",
    badge: "Pengadaan",
    tone: "success",
    icon: <ClipboardCheck className="h-5 w-5" />,
    points: [
      "Atur Batas Minimum Stok pada setiap bahan di Katalog agar rekomendasi 'Beli Dulu' muncul akurat.",
      "Deteksi kenaikan harga membandingkan harga satuan dasar yang sudah dinormalisasi dari pemasok yang sama.",
      "Biaya waste dan HPP dihitung berdasarkan harga beli batch aktual, bukan angka estimasi acak.",
    ],
  },
  {
    id: "pol-rbac",
    title: "Peran Pengguna & Integritas Audit",
    badge: "Keamanan",
    tone: "neutral",
    icon: <ShieldCheck className="h-5 w-5" />,
    points: [
      "Pemilik Toko memiliki kendali penuh termasuk persetujuan laporan keuangan dan pengelolaan akun staf.",
      "Admin Toko mengelola katalog, stok, pemasok, dan nota; Kasir dibatasi khusus pada POS dan katalog aktif.",
      "Log aktivitas dan mutasi stok bersifat permanen (tidak dapat diubah/dihapus) untuk transparansi audit.",
    ],
  },
  {
    id: "pol-supplier",
    title: "Aktivasi Pemasok & Pemisahan QR",
    badge: "Pemasok",
    tone: "info",
    icon: <QrCode className="h-5 w-5" />,
    points: [
      "Akun Portal Pemasok hanya dapat diaktifkan melalui undangan atau QR resmi yang dibuat Pemilik Toko.",
      "Pemasok hanya dapat melihat barang titipan dan hak bagi hasil miliknya, terpisah dari data internal toko.",
      "Konfirmasi penerimaan fisik barang konsinyasi tetap berada di bawah kendali pemilik atau admin toko.",
    ],
  },
  {
    id: "pol-recipe",
    title: "Versi Resep & Stock Opname",
    badge: "Dapur",
    tone: "success",
    icon: <Users className="h-5 w-5" />,
    points: [
      "Perubahan komposisi resep otomatis membuat versi baru tanpa mengubah riwayat konsumsi transaksi lama.",
      "Stock opname membandingkan saldo ekspektasi sistem dengan hasil hitung fisik di akhir hari.",
      "Setiap penyesuaian stok wajib menyertakan alasan yang jelas dan tercatat dalam riwayat mutasi.",
    ],
  },
];

export function GuideFeature() {
  const { user } = useAuth();
  const [activeTab, setActiveTab] = React.useState<GuideTab>("howto");
  const [faqCategory, setFaqCategory] = React.useState<FaqCategory>("semua");
  const [searchQuery, setSearchQuery] = React.useState("");
  const [openFaqIds, setOpenFaqIds] = React.useState<Record<string, boolean>>({
    "faq-status-nota": true,
  });

  const normalizedQuery = searchQuery.trim().toLowerCase();

  const toggleFaq = (id: string) => {
    setOpenFaqIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const filteredSteps = React.useMemo(() => {
    if (!normalizedQuery) return WORKFLOW_STEPS;
    return WORKFLOW_STEPS.filter(
      (s) =>
        s.title.toLowerCase().includes(normalizedQuery) ||
        s.summary.toLowerCase().includes(normalizedQuery) ||
        s.bullets.some((b) => b.toLowerCase().includes(normalizedQuery)),
    );
  }, [normalizedQuery]);

  const filteredFaqs = React.useMemo(() => {
    return FAQ_ITEMS.filter((item) => {
      const catMatch = faqCategory === "semua" || item.category === faqCategory;
      if (!catMatch) return false;
      if (!normalizedQuery) return true;
      return (
        item.question.toLowerCase().includes(normalizedQuery) ||
        item.answer.toLowerCase().includes(normalizedQuery)
      );
    });
  }, [faqCategory, normalizedQuery]);

  const filteredPolicies = React.useMemo(() => {
    if (!normalizedQuery) return POLICY_CARDS;
    return POLICY_CARDS.filter(
      (p) =>
        p.title.toLowerCase().includes(normalizedQuery) ||
        p.badge.toLowerCase().includes(normalizedQuery) ||
        p.points.some((pt) => pt.toLowerCase().includes(normalizedQuery)),
    );
  }, [normalizedQuery]);

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Panduan, FAQ & Persyaratan"
        icon={<BookOpen className="h-5 w-5" />}
        accentTone="secondary"
        breadcrumbs={[
          { label: "Kulakan", href: "/dashboard" },
          { label: "Panduan & FAQ" },
        ]}
        actions={
          <Link href="/dashboard">
            <Button variant="soft" size="sm">
              Dashboard
            </Button>
          </Link>
        }
      />

      {/* Hero Search & Quick Navigation Banner */}
      <Card
        variant="hero"
        padding="lg"
        emphasis="strong"
        className="animate-card-enter overflow-hidden"
      >
        <AmbientBackground variant="hero" />
        <div className="relative z-10 flex flex-col gap-5 lg:flex-row lg:items-center lg:justify-between">
          <div className="max-w-xl">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-secondary px-3 py-1 text-xs font-bold text-secondary-foreground shadow-xs">
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
              Pusat Bantuan Kulakan
            </span>
            <h2 className="mt-3 text-xl font-bold tracking-tight text-hero-foreground sm:text-2xl">
              Semua panduan &amp; aturan di satu tempat
            </h2>
            <p className="mt-1.5 text-sm leading-relaxed text-hero-foreground/85">
              Halaman operasional kami buat ringkas agar mudah dibaca. Temukan langkah kerja,
              jawaban cepat, dan syarat lengkap di sini.
            </p>
          </div>

          <div className="w-full max-w-md lg:w-80">
            <SearchInput
              value={searchQuery}
              onChange={setSearchQuery}
              placeholder="Cari panduan, FEFO, OCR, QR..."
              label="Cari di panduan dan FAQ"
              className="rounded-2xl shadow-sm"
            />
          </div>
        </div>
      </Card>

      {/* Main Section Switcher */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Tabs<GuideTab>
          ariaLabel="Pilih bagian panduan"
          value={activeTab}
          onChange={setActiveTab}
          options={[
            {
              value: "howto",
              label: "Tata Cara Penggunaan",
              icon: <BookOpen className="h-4 w-4" />,
              badge: filteredSteps.length,
            },
            {
              value: "faq",
              label: "FAQ",
              icon: <HelpCircle className="h-4 w-4" />,
              badge: filteredFaqs.length,
            },
            {
              value: "requirements",
              label: "Persyaratan & Kebijakan",
              icon: <ShieldCheck className="h-4 w-4" />,
              badge: filteredPolicies.length,
            },
          ]}
        />
      </div>

      {/* Animated Tab Panels */}
      <div key={activeTab} className="animate-tab-swap">
        {activeTab === "howto" ? (
          filteredSteps.length === 0 ? (
            <Card padding="lg" className="text-center">
              <p className="text-sm font-semibold text-text-primary">
                Panduan tidak ditemukan untuk &ldquo;{searchQuery}&rdquo;
              </p>
              <p className="mt-1 text-xs text-text-secondary">
                Coba kata kunci lain atau periksa tab FAQ dan Persyaratan.
              </p>
            </Card>
          ) : (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              {filteredSteps.map((step, idx) => {
                const canVisit = canAccessRoute(user, step.href);
                const staggerClass = `stagger-${Math.min(idx + 1, 6)}`;
                return (
                  <Card
                    key={step.id}
                    interactive
                    className={`animate-card-enter ${staggerClass} flex flex-col justify-between`}
                  >
                    <div>
                      <div className="flex items-start justify-between gap-3">
                        <div className="flex items-center gap-3">
                          <span
                            className={`inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl border-2 ${STEP_TONE_CLASSES[step.tone]}`}
                          >
                            {step.icon}
                          </span>
                          <div>
                            <span className="font-mono text-[11px] font-bold text-secondary-outline">
                              LANGKAH {step.stepNumber}
                            </span>
                            <CardTitle className="text-base font-bold text-text-primary">
                              {step.title}
                            </CardTitle>
                          </div>
                        </div>
                        {step.tag ? (
                          <Badge tone={step.tag === "Alur Utama" ? "info" : "neutral"}>
                            {step.tag}
                          </Badge>
                        ) : null}
                      </div>

                      <p className="mt-3 text-sm leading-relaxed text-text-secondary">
                        {step.summary}
                      </p>

                      <ul className="mt-3.5 space-y-2">
                        {step.bullets.map((bullet, bIdx) => (
                          <li
                            key={bIdx}
                            className="flex items-start gap-2 text-xs leading-relaxed text-text-secondary"
                          >
                            <CheckCircle2
                              className="mt-0.5 h-3.5 w-3.5 shrink-0 text-success"
                              aria-hidden="true"
                            />
                            <span>{bullet}</span>
                          </li>
                        ))}
                      </ul>
                    </div>

                    {canVisit ? (
                      <div className="mt-4 border-t border-border-subtle pt-3.5">
                        <Link
                          href={step.href}
                          className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"
                        >
                          {step.ctaLabel} <ArrowUpRight className="h-3.5 w-3.5" />
                        </Link>
                      </div>
                    ) : null}
                  </Card>
                );
              })}
            </div>
          )
        ) : activeTab === "faq" ? (
          <div className="flex flex-col gap-4">
            <div className="flex flex-wrap items-center gap-1.5">
              {FAQ_CATEGORIES.map((cat) => {
                const active = faqCategory === cat.value;
                return (
                  <button
                    key={cat.value}
                    type="button"
                    onClick={() => setFaqCategory(cat.value)}
                    aria-pressed={active}
                    className={`min-h-8 cursor-pointer rounded-full border px-3.5 text-xs font-semibold transition-[background-color,color,border-color,transform] duration-150 active:scale-[0.98] ${
                      active
                        ? "border-primary-outline bg-primary text-primary-foreground shadow-xs"
                        : "border-border bg-surface text-text-secondary hover:border-primary-border hover:text-text-primary"
                    }`}
                  >
                    {cat.label}
                  </button>
                );
              })}
            </div>

            {filteredFaqs.length === 0 ? (
              <Card padding="lg" className="text-center">
                <p className="text-sm font-semibold text-text-primary">
                  Tidak ada pertanyaan yang cocok.
                </p>
                <p className="mt-1 text-xs text-text-secondary">
                  Coba pilih kategori &ldquo;Semua&rdquo; atau ubah kata pencarian.
                </p>
              </Card>
            ) : (
              <div className="flex flex-col gap-2.5">
                {filteredFaqs.map((item, idx) => {
                  const isOpen = Boolean(openFaqIds[item.id]);
                  const staggerClass = `stagger-${Math.min(idx + 1, 6)}`;
                  return (
                    <Card
                      key={item.id}
                      padding="none"
                      interactive={false}
                      className={`animate-card-enter ${staggerClass} overflow-hidden transition-colors ${
                        isOpen ? "border-primary-border shadow-sm" : ""
                      }`}
                    >
                      <button
                        type="button"
                        aria-expanded={isOpen}
                        onClick={() => toggleFaq(item.id)}
                        className="flex w-full cursor-pointer items-center justify-between gap-4 px-5 py-4 text-left transition-colors hover:bg-surface-subtle/60"
                      >
                        <span className="text-sm font-semibold text-text-primary">
                          {item.question}
                        </span>
                        <ChevronDown
                          aria-hidden="true"
                          className={`h-4 w-4 shrink-0 text-text-muted transition-transform duration-200 ease-[var(--ease-spring-soft)] ${
                            isOpen ? "rotate-180 text-primary" : ""
                          }`}
                        />
                      </button>

                      <div className="kulakan-accordion-panel" data-open={isOpen}>
                        <div className="kulakan-accordion-inner">
                          <div className="border-t border-border-subtle bg-surface-subtle/40 px-5 py-3.5 text-sm leading-relaxed text-text-secondary">
                            {item.answer}
                          </div>
                        </div>
                      </div>
                    </Card>
                  );
                })}
              </div>
            )}
          </div>
        ) : filteredPolicies.length === 0 ? (
          <Card padding="lg" className="text-center">
            <p className="text-sm font-semibold text-text-primary">
              Persyaratan tidak ditemukan untuk &ldquo;{searchQuery}&rdquo;
            </p>
          </Card>
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {filteredPolicies.map((pol, idx) => {
              const staggerClass = `stagger-${Math.min(idx + 1, 6)}`;
              return (
                <Card
                  key={pol.id}
                  interactive
                  className={`animate-card-enter ${staggerClass} flex flex-col`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className={`inline-flex h-10 w-10 items-center justify-center rounded-2xl border-2 ${POLICY_TONE_CLASSES[pol.tone]}`}
                    >
                      {pol.icon}
                    </span>
                    <Badge tone={pol.tone}>{pol.badge}</Badge>
                  </div>
                  <CardTitle className="mt-3.5 text-base font-bold text-text-primary">
                    {pol.title}
                  </CardTitle>
                  <CardContent className="mt-3 flex-1">
                    <ul className="space-y-2.5">
                      {pol.points.map((pt, pIdx) => (
                        <li
                          key={pIdx}
                          className="flex items-start gap-2 text-xs leading-relaxed text-text-secondary"
                        >
                          <span
                            aria-hidden="true"
                            className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-secondary"
                          />
                          <span>{pt}</span>
                        </li>
                      ))}
                    </ul>
                  </CardContent>
                </Card>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
