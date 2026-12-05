/**
 * Centralized Frontend RBAC, Permission Evaluation & Main Navigation Matrix.
 *
 * Strictly mirrors backend/app/core/security/permissions.py (FR-002) and
 * PRD Section 13 (page 53 — 8 Main Navigation Modules).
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
  | "supplier_portal"
  | "platform";

export interface NavigationItem {
  readonly id: string;
  readonly label: string;
  readonly shortLabel: string;
  readonly href: string;
  readonly description: string;
  readonly icon: NavIconKey;
  readonly group: "main" | "portal" | "platform";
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
  store_owner: "Akses penuh operasional toko, laporan keuangan, persetujuan, dan pengelolaan pengguna toko.",
  cashier: "Fokus transaksi Point of Sale (POS), katalog produk aktif, dan status pembayaran.",
  store_admin: "Mengelola katalog produk, inventori FEFO, konsinyasi, mitra pemasok, OCR nota, dan operasional.",
  supplier: "Portal transparansi khusus pemasok untuk memantau barang titipan dan hak bagi hasil miliknya.",
  system_admin: "Pengelolaan tingkat platform secara terpisah dari data operasional privat toko.",
};

/**
 * Reference mirror of backend ROLE_PERMISSIONS (used for testing & static assertions).
 * Runtime authorization ALWAYS evaluates `user.permissions` returned by the backend.
 */
export const BACKEND_ROLE_PERMISSIONS: Record<UserRole, readonly Permission[]> = {
  store_owner: [
    "dashboard:read",
    "products:read",
    "products:manage",
    "pos:access",
    "sales:create",
    "sales:read",
    "inventory:read",
    "inventory:manage",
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
    "audit:read",
    "users:manage",
  ],
  cashier: [
    "pos:access",
    "sales:create",
    "sales:read",
    "products:read",
    "notifications:read",
  ],
  store_admin: [
    "dashboard:read",
    "products:read",
    "products:manage",
    "inventory:read",
    "inventory:manage",
    "suppliers:read",
    "suppliers:manage",
    "suppliers:qr:generate",
    "suppliers:qr:scan",
    "agreements:read",
    "agreements:manage",
    "consignment:read_own",
    "consignment:read",
    "consignment:create",
    "consignment:manage",
    "consignment:confirm",
    "ocr:process",
    "expenses:manage",
    "reports:read",
    "notifications:read",
    "notifications:manage",
    "audit:read",
  ],
  supplier: ["consignment:read_own", "notifications:read"],
  system_admin: ["platform:manage"],
};

/**
 * 8 Primary PRD Navigation Menus (PRD page 53) + Dedicated Supplier & Platform Portals.
 * Every item is strictly gated by backend permissions so unauthorized menus never render.
 */
export const APPLICATION_NAVIGATION: readonly NavigationItem[] = [
  {
    id: "dashboard",
    label: "Dashboard",
    shortLabel: "Dashboard",
    href: "/dashboard",
    description: "Ringkasan operasional, omzet, stok kritis, dan kedaluwarsa toko",
    icon: "dashboard",
    group: "main",
    requiredPermissions: ["dashboard:read"],
  },
  {
    id: "pos",
    label: "Point of Sale",
    shortLabel: "Kasir / POS",
    href: "/pos",
    description: "Transaksi kasir suara & manual serta pembayaran Dynamic QRIS",
    icon: "pos",
    group: "main",
    requiredPermissions: ["pos:access"],
  },
  {
    id: "products-inventory",
    label: "Produk dan Inventori",
    shortLabel: "Produk & Stok",
    href: "/products",
    description: "Katalog produk, alias suara, batch stok, dan pemantauan FEFO",
    icon: "products",
    group: "main",
    anyPermissions: ["products:manage", "inventory:read", "products:read"],
    matchPrefixes: ["/products", "/inventory"],
  },
  {
    id: "consignment",
    label: "Penerimaan Konsinyasi",
    shortLabel: "Konsinyasi",
    href: "/consignment",
    description: "Pencatatan barang titipan masuk dan perjanjian konsinyasi",
    icon: "consignment",
    group: "main",
    requiredPermissions: ["consignment:read"],
  },
  {
    id: "suppliers",
    label: "Mitra Pemasok",
    shortLabel: "Pemasok",
    href: "/suppliers",
    description: "Daftar pemasok UMKM, identitas QR unik, dan pemetaan produk",
    icon: "suppliers",
    group: "main",
    requiredPermissions: ["suppliers:read"],
  },
  {
    id: "ocr",
    label: "Scan Nota",
    shortLabel: "Scan Nota",
    href: "/ocr",
    description: "Digitalisasi nota fisik, verifikasi OCR, dan deteksi duplikasi",
    icon: "ocr",
    group: "main",
    requiredPermissions: ["ocr:process"],
  },
  {
    id: "reports",
    label: "Laporan Keuangan",
    shortLabel: "Laporan",
    href: "/reports",
    description: "Rekap penjualan, pengeluaran, estimasi laba, bagi hasil, dan persetujuan",
    icon: "reports",
    group: "main",
    requiredPermissions: ["reports:read"],
  },
  {
    id: "settings",
    label: "Pengaturan",
    shortLabel: "Pengaturan",
    href: "/settings",
    description: "Konfigurasi notifikasi, threshold stok/kedaluwarsa, pengguna, dan log audit",
    icon: "settings",
    group: "main",
    anyPermissions: ["notifications:manage", "users:manage", "audit:read"],
  },
  {
    id: "supplier-portal",
    label: "Portal Pemasok",
    shortLabel: "Portal Pemasok",
    href: "/supplier-portal",
    description: "Transparansi stok barang titipan, penerimaan terkonfirmasi, dan bagi hasil Anda",
    icon: "supplier_portal",
    group: "portal",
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
    allowedRoles: ["system_admin"],
    requiredPermissions: ["platform:manage"],
  },
];

export const ROUTE_ACCESS_RULES: readonly RouteAccessRule[] = [
  {
    prefix: "/dashboard",
    label: "Dashboard Operasional",
    requiredPermissions: ["dashboard:read"],
  },
  {
    prefix: "/pos",
    label: "Point of Sale",
    requiredPermissions: ["pos:access"],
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
    prefix: "/settings",
    label: "Pengaturan Toko",
    anyPermissions: ["notifications:manage", "users:manage", "audit:read"],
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
  return APPLICATION_NAVIGATION.filter((item) => matchesAccessPolicy(user, item));
}

export function findRouteAccessRule(pathname: string): RouteAccessRule | null {
  const normalized = pathname.replace(/\/+$/, "") || "/";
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
 * - cashier -> /pos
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
  if (hasPermission(user, "dashboard:read")) {
    return "/dashboard";
  }
  if (hasPermission(user, "pos:access")) {
    return "/pos";
  }
  return "/forbidden";
}
