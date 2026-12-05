import { describe, expect, it } from "vitest";
import {
  BACKEND_ROLE_PERMISSIONS,
  canAccessRoute,
  getRoleLandingRoute,
  getVisibleNavigationItems,
  hasPermission,
} from "@/lib/permissions/rbac";
import type { AuthenticatedUser, UserRole } from "@/types/auth";

function makeUser(role: UserRole, overrides?: Partial<AuthenticatedUser>): AuthenticatedUser {
  return {
    id: `user-${role}`,
    full_name: `User ${role}`,
    email: `${role}@kulakan.id`,
    role,
    store_id: role === "system_admin" ? null : "store-001",
    is_active: true,
    permissions: [...BACKEND_ROLE_PERMISSIONS[role]],
    ...overrides,
  };
}

describe("RBAC permissions, navigation matrix, and route guards (FR-002)", () => {
  it("grants Store Owner all 8 PRD store navigation menus and /dashboard landing", () => {
    const owner = makeUser("store_owner");
    const ids = getVisibleNavigationItems(owner).map((i) => i.id);

    expect(ids).toEqual([
      "dashboard",
      "pos",
      "products-inventory",
      "consignment",
      "suppliers",
      "ocr",
      "reports",
      "settings",
    ]);
    expect(getRoleLandingRoute(owner)).toBe("/dashboard");
    expect(hasPermission(owner, "reports:approve")).toBe(true);
    expect(hasPermission(owner, "users:manage")).toBe(true);
    expect(canAccessRoute(owner, "/platform")).toBe(false);
    expect(canAccessRoute(owner, "/supplier-portal")).toBe(false);
  });

  it("restricts Store Administrator from Owner-only and POS capabilities", () => {
    const admin = makeUser("store_admin");
    const ids = getVisibleNavigationItems(admin).map((i) => i.id);

    expect(ids).toEqual([
      "dashboard",
      "products-inventory",
      "consignment",
      "suppliers",
      "ocr",
      "reports",
      "settings",
    ]);
    expect(ids).not.toContain("pos");
    expect(hasPermission(admin, "reports:approve")).toBe(false);
    expect(hasPermission(admin, "users:manage")).toBe(false);
    expect(canAccessRoute(admin, "/pos")).toBe(false);
    expect(canAccessRoute(admin, "/platform")).toBe(false);
    expect(canAccessRoute(admin, "/dashboard")).toBe(true);
    expect(getRoleLandingRoute(admin)).toBe("/dashboard");
  });

  it("restricts Cashier to POS & active product catalog and lands on /pos", () => {
    const cashier = makeUser("cashier");
    const ids = getVisibleNavigationItems(cashier).map((i) => i.id);

    expect(ids).toEqual(["pos", "products-inventory"]);
    expect(getRoleLandingRoute(cashier)).toBe("/pos");
    expect(canAccessRoute(cashier, "/pos")).toBe(true);
    expect(canAccessRoute(cashier, "/products")).toBe(true);
    expect(canAccessRoute(cashier, "/dashboard")).toBe(false);
    expect(canAccessRoute(cashier, "/inventory")).toBe(false);
    expect(canAccessRoute(cashier, "/consignment")).toBe(false);
    expect(canAccessRoute(cashier, "/suppliers")).toBe(false);
    expect(canAccessRoute(cashier, "/ocr")).toBe(false);
    expect(canAccessRoute(cashier, "/reports")).toBe(false);
    expect(canAccessRoute(cashier, "/settings")).toBe(false);
    expect(canAccessRoute(cashier, "/platform")).toBe(false);
  });

  it("isolates Supplier strictly to /supplier-portal and blocks internal store routes", () => {
    const supplier = makeUser("supplier");
    const ids = getVisibleNavigationItems(supplier).map((i) => i.id);

    expect(ids).toEqual(["supplier-portal"]);
    expect(getRoleLandingRoute(supplier)).toBe("/supplier-portal");
    expect(canAccessRoute(supplier, "/supplier-portal")).toBe(true);
    expect(canAccessRoute(supplier, "/dashboard")).toBe(false);
    expect(canAccessRoute(supplier, "/pos")).toBe(false);
    expect(canAccessRoute(supplier, "/suppliers")).toBe(false);
    expect(canAccessRoute(supplier, "/reports")).toBe(false);
    expect(canAccessRoute(supplier, "/settings")).toBe(false);
  });

  it("separates System Administrator from private store routes and lands on /platform", () => {
    const sysAdmin = makeUser("system_admin");
    const ids = getVisibleNavigationItems(sysAdmin).map((i) => i.id);

    expect(ids).toEqual(["platform"]);
    expect(getRoleLandingRoute(sysAdmin)).toBe("/platform");
    expect(canAccessRoute(sysAdmin, "/platform")).toBe(true);
    expect(canAccessRoute(sysAdmin, "/dashboard")).toBe(false);
    expect(canAccessRoute(sysAdmin, "/reports")).toBe(false);
    expect(canAccessRoute(sysAdmin, "/settings")).toBe(false);
    expect(canAccessRoute(sysAdmin, "/suppliers")).toBe(false);
  });

  it("denies all routes and menus for inactive users", () => {
    const inactiveOwner = makeUser("store_owner", { is_active: false });
    expect(getVisibleNavigationItems(inactiveOwner)).toEqual([]);
    expect(canAccessRoute(inactiveOwner, "/dashboard")).toBe(false);
    expect(getRoleLandingRoute(inactiveOwner)).toBe("/login");
  });
});
