/**
 * Centralized Frontend RBAC, Permission Evaluation & Role-Specific Workspace Navigation Matrix.
 *
 * Strictly mirrors backend/app/core/security/permissions.py.
 *
 * Security rule: Frontend guards exist ONLY for UX clarity and navigation hygiene.
 * All data authorization and ownership checks are enforced authoritatively by FastAPI.
 */

import type { AuthenticatedUser, Permission, UserRole } from "@/types/auth";

export type NavIconKey =
  | "dashboard"
  | "pos"
  | "products"
  | "inventory"
  | "consignment"
  | "suppliers"
  | "ocr"
  | "reports"
  | "settings"
  | "team"
  | "shifts"
  | "transactions"
  | "account"
  | "supplier_portal"
  | "platform";

export type NavScopeTier = "core" | "supporting" | "optional" | "portal" | "platform";

export interface NavigationItem {
  readonly id: string;
  readonly label: string;
  readonly shortLabel: string;
  readonly href: string;
  readonly description: string;
  readonly icon: NavIconKey;
  readonly group: "main" | "portal" | "platform";
  readonly scopeTier?: NavScopeTier;
  readonly badgeText?: string;
  readonly requiredPermissions?: readonly Permission[];
  readonly anyPermissions?: readonly Permission[];
  readonly allowedRoles?: readonly UserRole[];
  readonly matchPrefixes?: readonly string[];
}

export interface RouteAccessRule {
  readonly prefix: string;
  readonly label: string;
  readonly requiredPermissions?: readonly Permission[];
  readonly anyPermissions?: readonly Permission[];
  readonly allowedRoles?: readonly UserRole[];
}

export const ROLE_LABELS: Record<UserRole, string> = {
  store_owner: "Pemilik Toko",
  cashier: "Kasir",
  store_admin: "Administrator Toko",
  supplier: "Mitra Pemasok",
  system_admin: "Administrator Sistem",
};

export const ROLE_DESCRIPTIONS: Record<UserRole, string> = {
  store_owner:
    "Akses penuh operasional toko, laporan keuangan, persetujuan akhir, dan manajemen akun internal.",
  cashier:
    "Workspace kasir ringkas untuk melayani transaksi POS, pembayaran, riwayat transaksi sendiri, dan shift kasir.",
  store_admin:
    "Mengelola operasional harian: POS, katalog produk, stok FEFO, scan nota, waste, stock opname, dan kontak pemasok.",
  supplier:
    "Portal transparansi khusus pemasok untuk memantau barang titipan dan hak bagi hasil miliknya.",
  system_admin: "Pengelolaan tingkat platform secara terpisah dari data operasional privat toko.",
};

export interface DelegatablePermissionMeta {
  readonly permission: Permission;
  readonly label: string;
  readonly description: string;
}

export const DELEGATABLE_ADMIN_PERMISSIONS: readonly DelegatablePermissionMeta[] = [
  {
    permission: "products:price_update",
    label: "Ubah Harga Jual Produk",
    description: "Mengizinkan Administrator memperbarui harga jual pada katalog produk.",
  },
  {
    permission: "purchases:approve",
    label: "Persetujuan Akhir Nota & Pembelian",
    description: "Mengizinkan Administrator menyetujui nota OCR dan memposting pembelian ke stok.",
  },
  {
    permission: "stock_opname:approve",
    label: "Persetujuan Akhir Stock Opname",
    description: "Mengizinkan Administrator menyetujui hasil selisih stock opname fisik.",
  },
  {
    permission: "recipes:manage",
    label: "Kelola Resep & BOM Menu",
    description: "Mengizinkan Administrator membuat atau mengubah versi resep bahan baku.",
  },
  {
    permission: "users:manage_cashiers",
    label: "Kelola Akun Kasir",
    description: "Mengizinkan Administrator membuat, menonaktifkan, dan mereset sandi akun Kasir.",
  },
  {
    permission: "reports:read",
    label: "Lihat Ringkasan Laporan Keuangan",
    description: "Mengizinkan Administrator mengakses tab laporan penjualan & pengeluaran.",
  },
];

export const REVOCABLE_ADMIN_PERMISSIONS: readonly DelegatablePermissionMeta[] = [
  {
    permission: "pos:access",
    label: "Akses Point of Sale (POS)",
    description: "Membantu transaksi pelanggan di kasir saat dibutuhkan.",
  },
  {
    permission: "products:manage",
    label: "Tambah & Edit Katalog Produk",
    description: "Menambah atau memperbarui nama, kategori, dan status produk.",
  },
  {
    permission: "suppliers:manage",
    label: "Tambah & Edit Kontak Pemasok",
    description: "Mengelola informasi kontak pemasok operasional.",
  },
  {
    permission: "waste:record",
    label: "Catat Waste / Bahan Terbuang",
    description: "Mencatat bahan rusak atau kedaluwarsa di operasional harian.",
  },
];

/**
 * Reference mirror of backend ROLE_PERMISSIONS (used for testing & static assertions).
 * Runtime authorization ALWAYS evaluates `user.permissions` returned by the backend.
 */
export const BACKEND_ROLE_PERMISSIONS: Record<UserRole, readonly Permission[]> = {
  store_owner: [
    "dashboard:read",
    "products:read",
    "products:manage",
    "products:price_update",
    "pos:access",
    "sales:create",
    "sales:read",
    "shifts:manage",
    "inventory:read",
    "inventory:manage",
    "waste:record",
    "recipes:manage",
    "stock_opname:approve",
    "purchases:approve",
    "suppliers:read",
    "suppliers:manage",
    "suppliers:qr:generate",
    "suppliers:qr:scan",
    "suppliers:qr:revoke",
    "agreements:read",
    "agreements:manage",
    "agreements:approve",
    "consignment:read_own",
    "consignment:read",
    "consignment:create",
    "consignment:manage",
    "consignment:confirm",
    "ocr:process",
    "expenses:manage",
    "reports:read",
    "reports:approve",
    "notifications:read",
    "notifications:manage",
    "settings:manage",
    "audit:read",
    "users:manage",
    "users:manage_cashiers",
  ],
  cashier: [
    "pos:access",
    "sales:create",
    "sales:read",
    "shifts:manage",
    "products:read",
    "notifications:read",
  ],
  store_admin: [
    "dashboard:read",
    "pos:access",
    "sales:create",
    "sales:read",
    "shifts:manage",
    "products:read",
    "products:manage",
    "inventory:read",
    "inventory:manage",
    "waste:record",
    "ocr:process",
    "suppliers:read",
    "suppliers:manage",
    "notifications:read",
  ],
  supplier: ["consignment:read_own", "notifications:read"],
  system_admin: ["platform:manage"],
};

const OWNER_NAVIGATION: readonly NavigationItem[] = [
  {
    id: "dashboard",
    label: "Dashboard",
    shortLabel: "Ringkasan",
    href: "/dashboard",
    description: "Ringkasan bisnis menyeluruh: omzet, estimasi laba, stok mendesak, dan persetujuan",
    icon: "dashboard",
    group: "main",
    scopeTier: "core",
    allowedRoles: ["store_owner"],
    requiredPermissions: ["dashboard:read", "reports:read"],
  },
  {
    id: "ocr",
    label: "Scan Nota",
    shortLabel: "Scan Nota",
    href: "/ocr",
    description: "Foto nota pembelian, periksa hasil OCR, dan setujui posting stok",
    icon: "ocr",
    group: "main",
    scopeTier: "core",
    allowedRoles: ["store_owner"],
    requiredPermissions: ["ocr:process"],
  },
  {
    id: "inventory",
    label: "Stok & Batch",
    shortLabel: "Stok & Batch",
    href: "/inventory",
    description: "Pantau stok aktif per batch, masa simpan, FEFO, waste, dan stock opname",
    icon: "inventory",
    group: "main",
    scopeTier: "core",
    allowedRoles: ["store_owner"],
    requiredPermissions: ["inventory:read"],
    matchPrefixes: ["/inventory"],
  },
  {
    id: "products-inventory",
    label: "Katalog Bahan & Produk",
    shortLabel: "Katalog",
    href: "/products",
    description: "Daftar bahan baku, produk aktif, harga jual, dan alias nama",
    icon: "products",
    group: "main",
    scopeTier: "supporting",
    allowedRoles: ["store_owner"],
    anyPermissions: ["products:manage", "products:read"],
    matchPrefixes: ["/products"],
  },
  {
    id: "suppliers",
    label: "Mitra Pemasok",
    shortLabel: "Pemasok",
    href: "/suppliers",
    description: "Data pemasok, QR identitas mitra, dan undangan aktivasi",
    icon: "suppliers",
    group: "main",
    scopeTier: "supporting",
    allowedRoles: ["store_owner"],
    requiredPermissions: ["suppliers:read"],
  },
  {
    id: "reports",
    label: "Laporan Keuangan",
    shortLabel: "Laporan",
    href: "/reports",
    description: "Riwayat pengeluaran, rekap penjualan, estimasi laba, dan persetujuan laporan",
    icon: "reports",
    group: "main",
    scopeTier: "supporting",
    allowedRoles: ["store_owner"],
    requiredPermissions: ["reports:read"],
  },
  {
    id: "team",
    label: "Manajemen Akun",
    shortLabel: "Akun Staf",
    href: "/team",
    description: "Generate akun akses Administrator & Kasir, kuota peran, izin, dan status aktif",
    icon: "team",
    group: "main",
    scopeTier: "supporting",
    allowedRoles: ["store_owner"],
    requiredPermissions: ["users:manage"],
  },
  {
    id: "settings",
    label: "Pengaturan",
    shortLabel: "Pengaturan",
    href: "/settings",
    description: "Konfigurasi notifikasi, threshold stok/kedaluwarsa, profil usaha, dan log audit",
    icon: "settings",
    group: "main",
    scopeTier: "supporting",
    allowedRoles: ["store_owner"],
    anyPermissions: ["settings:manage", "notifications:manage", "users:manage", "audit:read"],
  },
  {
    id: "consignment",
    label: "Konsinyasi & WA",
    shortLabel: "Konsinyasi",
    href: "/consignment",
    description: "Jalur opsional titip jual pemasok & pengiriman WhatsApp",
    icon: "consignment",
    group: "main",
    scopeTier: "optional",
    badgeText: "Opsional",
    allowedRoles: ["store_owner"],
    requiredPermissions: ["consignment:read"],
  },
  {
    id: "pos",
    label: "Point of Sale",
    shortLabel: "Kasir / POS",
    href: "/pos",
    description: "Modul kasir: transaksi manual/suara dan pembayaran Tunai atau QRIS",
    icon: "pos",
    group: "main",
    scopeTier: "optional",
    badgeText: "Opsional",
    allowedRoles: ["store_owner"],
    requiredPermissions: ["pos:access"],
  },
];

const ADMIN_NAVIGATION: readonly NavigationItem[] = [
  {
    id: "dashboard",
    label: "Dashboard Operasional",
    shortLabel: "Operasional",
    href: "/dashboard",
    description: "Ringkasan tugas hari ini, transaksi, stok kritis, dan batch kedaluwarsa",
    icon: "dashboard",
    group: "main",
    scopeTier: "core",
    allowedRoles: ["store_admin"],
    requiredPermissions: ["dashboard:read"],
  },
  {
    id: "pos",
    label: "Point of Sale",
    shortLabel: "POS",
    href: "/pos",
    description: "Bantu transaksi pelanggan dengan pembayaran Tunai atau QRIS terverifikasi",
    icon: "pos",
    group: "main",
    scopeTier: "core",
    allowedRoles: ["store_admin"],
    requiredPermissions: ["pos:access"],
  },
  {
    id: "inventory",
    label: "Inventaris & FEFO",
    shortLabel: "Inventaris",
    href: "/inventory",
    description: "Stok aktif, batch & kedaluwarsa FEFO, waste tracking, dan stock opname",
    icon: "inventory",
    group: "main",
    scopeTier: "core",
    allowedRoles: ["store_admin"],
    requiredPermissions: ["inventory:read"],
    matchPrefixes: ["/inventory"],
  },
  {
    id: "ocr",
    label: "Scan Nota",
    shortLabel: "Scan Nota",
    href: "/ocr",
    description: "Unggah foto nota, verifikasi OCR, dan ajukan persetujuan pembelian",
    icon: "ocr",
    group: "main",
    scopeTier: "core",
    allowedRoles: ["store_admin"],
    requiredPermissions: ["ocr:process"],
  },
  {
    id: "products-inventory",
    label: "Produk & Menu",
    shortLabel: "Produk",
    href: "/products",
    description: "Kelola katalog produk/menu operasional sesuai izin pemilik toko",
    icon: "products",
    group: "main",
    scopeTier: "supporting",
    allowedRoles: ["store_admin"],
    anyPermissions: ["products:manage", "products:read"],
    matchPrefixes: ["/products"],
  },
  {
    id: "suppliers",
    label: "Mitra Pemasok",
    shortLabel: "Pemasok",
    href: "/suppliers",
    description: "Lihat dan perbarui kontak pemasok operasional toko",
    icon: "suppliers",
    group: "main",
    scopeTier: "supporting",
    allowedRoles: ["store_admin"],
    requiredPermissions: ["suppliers:read"],
  },
  {
    id: "shifts",
    label: "Aktivitas Shift Kasir",
    shortLabel: "Shift",
    href: "/shifts",
    description: "Pantau shift kasir aktif, transaksi shift, dan selisih kas harian",
    icon: "shifts",
    group: "main",
    scopeTier: "supporting",
    allowedRoles: ["store_admin"],
    requiredPermissions: ["shifts:manage"],
  },
  {
    id: "team",
    label: "Kelola Kasir",
    shortLabel: "Kasir",
    href: "/team",
    description: "Buat atau nonaktifkan akun Kasir (sesuai delegasi Pemilik Toko)",
    icon: "team",
    group: "main",
    scopeTier: "supporting",
    allowedRoles: ["store_admin"],
    requiredPermissions: ["users:manage_cashiers"],
  },
  {
    id: "reports",
    label: "Laporan Operasional",
    shortLabel: "Laporan",
    href: "/reports",
    description: "Ringkasan laporan yang diizinkan oleh Pemilik Toko",
    icon: "reports",
    group: "main",
    scopeTier: "supporting",
    allowedRoles: ["store_admin"],
    requiredPermissions: ["reports:read"],
  },
  {
    id: "account",
    label: "Profil Akun",
    shortLabel: "Profil",
    href: "/account",
    description: "Profil akun dan pengelolaan sesi login Anda",
    icon: "account",
    group: "main",
    scopeTier: "supporting",
    allowedRoles: ["store_admin"],
  },
];

const CASHIER_NAVIGATION: readonly NavigationItem[] = [
  {
    id: "cashier-dashboard",
    label: "Dashboard Kasir",
    shortLabel: "Beranda",
    href: "/cashier",
    description: "Status shift aktif, ringkasan transaksi saya hari ini, dan tombol buka POS",
    icon: "dashboard",
    group: "main",
    scopeTier: "core",
    allowedRoles: ["cashier"],
    requiredPermissions: ["pos:access"],
  },
  {
    id: "pos",
    label: "Point of Sale",
    shortLabel: "Kasir POS",
    href: "/pos",
    description: "Layani pesanan pelanggan, hitung total, dan proses pembayaran Tunai / QRIS",
    icon: "pos",
    group: "main",
    scopeTier: "core",
    allowedRoles: ["cashier"],
    requiredPermissions: ["pos:access"],
  },
  {
    id: "transactions",
    label: "Transaksi Saya",
    shortLabel: "Transaksi",
    href: "/transactions",
    description: "Riwayat transaksi saya, status pembayaran, dan cetak ulang struk",
    icon: "transactions",
    group: "main",
    scopeTier: "core",
    allowedRoles: ["cashier"],
    requiredPermissions: ["sales:read"],
  },
  {
    id: "shifts",
    label: "Shift Kasir",
    shortLabel: "Shift",
    href: "/shifts",
    description: "Mulai shift dengan modal kas awal, pantau kas tunai vs QRIS, dan tutup shift",
    icon: "shifts",
    group: "main",
    scopeTier: "core",
    allowedRoles: ["cashier"],
    requiredPermissions: ["shifts:manage"],
  },
  {
    id: "account",
    label: "Profil Akun",
    shortLabel: "Profil",
    href: "/account",
    description: "Profil akun kasir dan sesi masuk aktif",
    icon: "account",
    group: "main",
    scopeTier: "core",
    allowedRoles: ["cashier"],
  },
];

const PORTAL_AND_PLATFORM_NAVIGATION: readonly NavigationItem[] = [
  {
    id: "supplier-portal",
    label: "Portal Pemasok",
    shortLabel: "Portal Pemasok",
    href: "/supplier-portal",
    description: "Transparansi stok barang titipan, penerimaan terkonfirmasi, dan bagi hasil Anda",
    icon: "supplier_portal",
    group: "portal",
    scopeTier: "portal",
    allowedRoles: ["supplier"],
    requiredPermissions: ["consignment:read_own"],
  },
  {
    id: "platform",
    label: "Administrasi Platform",
    shortLabel: "Platform",
    href: "/platform",
    description: "Pengelolaan akun pemilik toko dan administrasi tingkat sistem",
    icon: "platform",
    group: "platform",
    scopeTier: "platform",
    allowedRoles: ["system_admin"],
    requiredPermissions: ["platform:manage"],
  },
];

export const APPLICATION_NAVIGATION: readonly NavigationItem[] = [
  ...OWNER_NAVIGATION,
  ...ADMIN_NAVIGATION,
  ...CASHIER_NAVIGATION,
  ...PORTAL_AND_PLATFORM_NAVIGATION,
];

export const ROUTE_ACCESS_RULES: readonly RouteAccessRule[] = [
  {
    prefix: "/dashboard",
    label: "Dashboard Operasional",
    allowedRoles: ["store_owner", "store_admin"],
    requiredPermissions: ["dashboard:read"],
  },
  {
    prefix: "/cashier",
    label: "Dashboard Kasir",
    allowedRoles: ["cashier"],
    requiredPermissions: ["pos:access"],
  },
  {
    prefix: "/pos",
    label: "Point of Sale",
    requiredPermissions: ["pos:access"],
  },
  {
    prefix: "/transactions",
    label: "Riwayat Transaksi",
    allowedRoles: ["store_owner", "store_admin", "cashier"],
    requiredPermissions: ["sales:read"],
  },
  {
    prefix: "/shifts",
    label: "Shift Kasir",
    allowedRoles: ["store_owner", "store_admin", "cashier"],
    requiredPermissions: ["shifts:manage"],
  },
  {
    prefix: "/products",
    label: "Katalog Produk",
    requiredPermissions: ["products:read"],
  },
  {
    prefix: "/inventory",
    label: "Inventori & FEFO",
    requiredPermissions: ["inventory:read"],
  },
  {
    prefix: "/consignment",
    label: "Penerimaan Konsinyasi",
    requiredPermissions: ["consignment:read"],
  },
  {
    prefix: "/suppliers",
    label: "Mitra Pemasok",
    requiredPermissions: ["suppliers:read"],
  },
  {
    prefix: "/ocr",
    label: "Scan Nota (OCR)",
    requiredPermissions: ["ocr:process"],
  },
  {
    prefix: "/reports",
    label: "Laporan Keuangan",
    requiredPermissions: ["reports:read"],
  },
  {
    prefix: "/team",
    label: "Manajemen Akun Akses",
    allowedRoles: ["store_owner", "store_admin"],
    anyPermissions: ["users:manage", "users:manage_cashiers"],
  },
  {
    prefix: "/settings",
    label: "Pengaturan Toko",
    allowedRoles: ["store_owner"],
    anyPermissions: ["settings:manage", "notifications:manage", "users:manage", "audit:read"],
  },
  {
    prefix: "/account",
    label: "Profil & Akun Saya",
    allowedRoles: ["store_owner", "store_admin", "cashier"],
  },
  {
    prefix: "/guide",
    label: "Panduan & FAQ",
    allowedRoles: ["store_owner", "store_admin", "cashier"],
  },
  {
    prefix: "/supplier-portal",
    label: "Portal Pemasok",
    allowedRoles: ["supplier"],
    requiredPermissions: ["consignment:read_own"],
  },
  {
    prefix: "/platform",
    label: "Administrasi Platform",
    allowedRoles: ["system_admin"],
    requiredPermissions: ["platform:manage"],
  },
];

export function hasPermission(
  user: AuthenticatedUser | null | undefined,
  permission: Permission,
): boolean {
  if (!user || !user.is_active) {
    return false;
  }
  return user.permissions.includes(permission);
}

export function hasAllPermissions(
  user: AuthenticatedUser | null | undefined,
  permissions?: readonly Permission[],
): boolean {
  if (!permissions || permissions.length === 0) {
    return true;
  }
  return permissions.every((perm) => hasPermission(user, perm));
}

export function hasAnyPermission(
  user: AuthenticatedUser | null | undefined,
  permissions?: readonly Permission[],
): boolean {
  if (!permissions || permissions.length === 0) {
    return true;
  }
  return permissions.some((perm) => hasPermission(user, perm));
}

export function matchesAccessPolicy(
  user: AuthenticatedUser | null | undefined,
  policy: {
    allowedRoles?: readonly UserRole[];
    requiredPermissions?: readonly Permission[];
    anyPermissions?: readonly Permission[];
  },
): boolean {
  if (!user || !user.is_active) {
    return false;
  }
  if (policy.allowedRoles && policy.allowedRoles.length > 0) {
    if (!policy.allowedRoles.includes(user.role)) {
      return false;
    }
  }
  if (!hasAllPermissions(user, policy.requiredPermissions)) {
    return false;
  }
  if (!hasAnyPermission(user, policy.anyPermissions)) {
    return false;
  }
  return true;
}

export function getVisibleNavigationItems(
  user: AuthenticatedUser | null | undefined,
): NavigationItem[] {
  if (!user || !user.is_active) {
    return [];
  }
  const roleNavMap: Record<UserRole, readonly NavigationItem[]> = {
    store_owner: OWNER_NAVIGATION,
    store_admin: ADMIN_NAVIGATION,
    cashier: CASHIER_NAVIGATION,
    supplier: PORTAL_AND_PLATFORM_NAVIGATION,
    system_admin: PORTAL_AND_PLATFORM_NAVIGATION,
  };
  const candidates = roleNavMap[user.role] ?? [];
  return candidates.filter((item) => matchesAccessPolicy(user, item));
}

export function findRouteAccessRule(pathname: string): RouteAccessRule | null {
  const pathOnly = pathname.split(/[?#]/, 1)[0] ?? pathname;
  const normalized = pathOnly.replace(/\/+$/, "") || "/";
  return (
    ROUTE_ACCESS_RULES.find(
      (rule) => normalized === rule.prefix || normalized.startsWith(`${rule.prefix}/`),
    ) ?? null
  );
}

export function canAccessRoute(
  user: AuthenticatedUser | null | undefined,
  pathname: string,
): boolean {
  const rule = findRouteAccessRule(pathname);
  if (!rule) {
    return Boolean(user && user.is_active);
  }
  return matchesAccessPolicy(user, rule);
}

/**
 * Determine the canonical post-login landing route based on actual user role & permissions.
 * - store_owner & store_admin -> /dashboard
 * - cashier -> /cashier
 * - supplier -> /supplier-portal (NEVER internal store dashboard)
 * - system_admin -> /platform (NEVER private store dashboard)
 */
export function getRoleLandingRoute(user: AuthenticatedUser | null | undefined): string {
  if (!user || !user.is_active) {
    return "/login";
  }
  if (user.role === "supplier" && hasPermission(user, "consignment:read_own")) {
    return "/supplier-portal";
  }
  if (user.role === "system_admin" && hasPermission(user, "platform:manage")) {
    return "/platform";
  }
  if (user.role === "cashier" && hasPermission(user, "pos:access")) {
    return "/cashier";
  }
  if (hasPermission(user, "dashboard:read")) {
    return "/dashboard";
  }
  if (hasPermission(user, "pos:access")) {
    return "/pos";
  }
  return "/forbidden";
}
