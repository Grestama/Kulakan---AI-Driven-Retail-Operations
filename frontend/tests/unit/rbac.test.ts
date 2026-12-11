import { describe, expect, it } from "vitest";
import {
  APPLICATION_NAVIGATION,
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
  it("grants Store Owner full Nota Pintar core, supporting (including Team), and optional menus with /dashboard landing", () => {
    const owner = makeUser("store_owner");
    const items = getVisibleNavigationItems(owner);
    const ids = items.map((i) => i.id);

    expect(ids).toEqual([
      "dashboard",
      "ocr",
      "inventory",
      "products-inventory",
      "suppliers",
      "reports",
      "team",
      "settings",
      "consignment",
      "pos",
    ]);
    expect(items.filter((i) => i.scopeTier === "core").map((i) => i.id)).toEqual([
      "dashboard",
      "ocr",
      "inventory",
    ]);
    expect(items.filter((i) => i.scopeTier === "optional").map((i) => i.id)).toEqual([
      "consignment",
      "pos",
    ]);
    expect(getRoleLandingRoute(owner)).toBe("/dashboard");
    expect(hasPermission(owner, "reports:approve")).toBe(true);
    expect(hasPermission(owner, "users:manage")).toBe(true);
    expect(hasPermission(owner, "purchases:approve")).toBe(true);
    expect(canAccessRoute(owner, "/team")).toBe(true);
    expect(canAccessRoute(owner, "/platform")).toBe(false);
    expect(canAccessRoute(owner, "/supplier-portal")).toBe(false);
  });

  it("scopes Store Administrator to daily operational workspace without Owner financial/settings/approval permissions", () => {
    const admin = makeUser("store_admin");
    const ids = getVisibleNavigationItems(admin).map((i) => i.id);

    expect(ids).toEqual([
      "dashboard",
      "pos",
      "inventory",
      "ocr",
      "products-inventory",
      "suppliers",
      "shifts",
      "account",
    ]);
    expect(hasPermission(admin, "reports:read")).toBe(false);
    expect(hasPermission(admin, "reports:approve")).toBe(false);
    expect(hasPermission(admin, "purchases:approve")).toBe(false);
    expect(hasPermission(admin, "products:price_update")).toBe(false);
    expect(hasPermission(admin, "settings:manage")).toBe(false);
    expect(hasPermission(admin, "users:manage")).toBe(false);
    expect(canAccessRoute(admin, "/dashboard")).toBe(true);
    expect(canAccessRoute(admin, "/pos")).toBe(true);
    expect(canAccessRoute(admin, "/shifts")).toBe(true);
    expect(canAccessRoute(admin, "/account")).toBe(true);
    expect(canAccessRoute(admin, "/reports")).toBe(false);
    expect(canAccessRoute(admin, "/settings")).toBe(false);
    expect(canAccessRoute(admin, "/team")).toBe(false);
    expect(canAccessRoute(admin, "/platform")).toBe(false);
    expect(getRoleLandingRoute(admin)).toBe("/dashboard");

    // When Owner explicitly delegates users:manage_cashiers, /team becomes visible
    const delegatedAdmin = makeUser("store_admin", {
      permissions: [...BACKEND_ROLE_PERMISSIONS.store_admin, "users:manage_cashiers"],
    });
    expect(getVisibleNavigationItems(delegatedAdmin).map((i) => i.id)).toContain("team");
    expect(canAccessRoute(delegatedAdmin, "/team")).toBe(true);
  });

  it("restricts Cashier to 5-item transaction workspace and lands on /cashier", () => {
    const cashier = makeUser("cashier");
    const ids = getVisibleNavigationItems(cashier).map((i) => i.id);

    expect(ids).toEqual(["cashier-dashboard", "pos", "transactions", "shifts", "account"]);
    expect(APPLICATION_NAVIGATION.find((i) => i.id === "pos")?.scopeTier).toBe("optional");
    expect(getRoleLandingRoute(cashier)).toBe("/cashier");
    expect(canAccessRoute(cashier, "/cashier")).toBe(true);
    expect(canAccessRoute(cashier, "/pos")).toBe(true);
    expect(canAccessRoute(cashier, "/transactions")).toBe(true);
    expect(canAccessRoute(cashier, "/shifts")).toBe(true);
    expect(canAccessRoute(cashier, "/account")).toBe(true);
    expect(canAccessRoute(cashier, "/dashboard")).toBe(false);
    expect(canAccessRoute(cashier, "/products")).toBe(true);
    expect(hasPermission(cashier, "products:manage")).toBe(false);
    expect(canAccessRoute(cashier, "/inventory")).toBe(false);
    expect(canAccessRoute(cashier, "/consignment")).toBe(false);
    expect(canAccessRoute(cashier, "/suppliers")).toBe(false);
    expect(canAccessRoute(cashier, "/ocr")).toBe(false);
    expect(canAccessRoute(cashier, "/reports")).toBe(false);
    expect(canAccessRoute(cashier, "/settings")).toBe(false);
    expect(canAccessRoute(cashier, "/team")).toBe(false);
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
