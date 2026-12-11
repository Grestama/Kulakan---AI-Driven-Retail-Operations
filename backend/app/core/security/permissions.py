"""Centralized RBAC roles, permission identifiers, overrides, and role-permission mappings."""

from collections.abc import Mapping
from enum import StrEnum


class UserRole(StrEnum):
    """Canonical application roles aligned with Kulakan PRD Section 7 and FR-002."""

    STORE_OWNER = "store_owner"
    CASHIER = "cashier"
    STORE_ADMIN = "store_admin"
    SUPPLIER = "supplier"
    SYSTEM_ADMIN = "system_admin"


STORE_SCOPED_ROLES: frozenset[UserRole] = frozenset(
    {
        UserRole.STORE_OWNER,
        UserRole.CASHIER,
        UserRole.STORE_ADMIN,
    }
)


class Permission(StrEnum):
    """Centralized granular permission identifiers for Kulakan modules."""

    DASHBOARD_READ = "dashboard:read"
    PRODUCTS_READ = "products:read"
    PRODUCTS_MANAGE = "products:manage"
    PRODUCTS_PRICE_UPDATE = "products:price_update"
    POS_ACCESS = "pos:access"
    SALES_CREATE = "sales:create"
    SALES_READ = "sales:read"
    SHIFTS_MANAGE = "shifts:manage"
    INVENTORY_READ = "inventory:read"
    INVENTORY_MANAGE = "inventory:manage"
    WASTE_RECORD = "waste:record"
    RECIPES_MANAGE = "recipes:manage"
    STOCK_OPNAME_APPROVE = "stock_opname:approve"
    PURCHASES_APPROVE = "purchases:approve"
    SUPPLIERS_READ = "suppliers:read"
    SUPPLIERS_MANAGE = "suppliers:manage"
    SUPPLIERS_QR_GENERATE = "suppliers:qr:generate"
    SUPPLIERS_QR_SCAN = "suppliers:qr:scan"
    SUPPLIERS_QR_REVOKE = "suppliers:qr:revoke"
    AGREEMENTS_READ = "agreements:read"
    AGREEMENTS_MANAGE = "agreements:manage"
    AGREEMENTS_APPROVE = "agreements:approve"
    CONSIGNMENT_READ_OWN = "consignment:read_own"
    CONSIGNMENT_READ = "consignment:read"
    CONSIGNMENT_CREATE = "consignment:create"
    CONSIGNMENT_MANAGE = "consignment:manage"
    CONSIGNMENT_CONFIRM = "consignment:confirm"
    OCR_PROCESS = "ocr:process"
    EXPENSES_MANAGE = "expenses:manage"
    REPORTS_READ = "reports:read"
    REPORTS_APPROVE = "reports:approve"
    NOTIFICATIONS_READ = "notifications:read"
    NOTIFICATIONS_MANAGE = "notifications:manage"
    SETTINGS_MANAGE = "settings:manage"
    AUDIT_READ = "audit:read"
    USERS_MANAGE = "users:manage"
    USERS_MANAGE_CASHIERS = "users:manage_cashiers"
    PLATFORM_MANAGE = "platform:manage"


ROLE_PERMISSIONS: Mapping[UserRole, frozenset[Permission]] = {
    UserRole.STORE_OWNER: frozenset(
        {
            Permission.DASHBOARD_READ,
            Permission.PRODUCTS_READ,
            Permission.PRODUCTS_MANAGE,
            Permission.PRODUCTS_PRICE_UPDATE,
            Permission.POS_ACCESS,
            Permission.SALES_CREATE,
            Permission.SALES_READ,
            Permission.SHIFTS_MANAGE,
            Permission.INVENTORY_READ,
            Permission.INVENTORY_MANAGE,
            Permission.WASTE_RECORD,
            Permission.RECIPES_MANAGE,
            Permission.STOCK_OPNAME_APPROVE,
            Permission.PURCHASES_APPROVE,
            Permission.SUPPLIERS_READ,
            Permission.SUPPLIERS_MANAGE,
            Permission.SUPPLIERS_QR_GENERATE,
            Permission.SUPPLIERS_QR_SCAN,
            Permission.SUPPLIERS_QR_REVOKE,
            Permission.AGREEMENTS_READ,
            Permission.AGREEMENTS_MANAGE,
            Permission.AGREEMENTS_APPROVE,
            Permission.CONSIGNMENT_READ_OWN,
            Permission.CONSIGNMENT_READ,
            Permission.CONSIGNMENT_CREATE,
            Permission.CONSIGNMENT_MANAGE,
            Permission.CONSIGNMENT_CONFIRM,
            Permission.OCR_PROCESS,
            Permission.EXPENSES_MANAGE,
            Permission.REPORTS_READ,
            Permission.REPORTS_APPROVE,
            Permission.NOTIFICATIONS_READ,
            Permission.NOTIFICATIONS_MANAGE,
            Permission.SETTINGS_MANAGE,
            Permission.AUDIT_READ,
            Permission.USERS_MANAGE,
            Permission.USERS_MANAGE_CASHIERS,
        }
    ),
    UserRole.CASHIER: frozenset(
        {
            Permission.POS_ACCESS,
            Permission.SALES_CREATE,
            Permission.SALES_READ,
            Permission.SHIFTS_MANAGE,
            Permission.PRODUCTS_READ,
            Permission.NOTIFICATIONS_READ,
        }
    ),
    UserRole.STORE_ADMIN: frozenset(
        {
            Permission.DASHBOARD_READ,
            Permission.POS_ACCESS,
            Permission.SALES_CREATE,
            Permission.SALES_READ,
            Permission.SHIFTS_MANAGE,
            Permission.PRODUCTS_READ,
            Permission.PRODUCTS_MANAGE,
            Permission.INVENTORY_READ,
            Permission.INVENTORY_MANAGE,
            Permission.WASTE_RECORD,
            Permission.OCR_PROCESS,
            Permission.SUPPLIERS_READ,
            Permission.SUPPLIERS_MANAGE,
            Permission.NOTIFICATIONS_READ,
        }
    ),
    UserRole.SUPPLIER: frozenset(
        {
            Permission.CONSIGNMENT_READ_OWN,
            Permission.NOTIFICATIONS_READ,
        }
    ),
    UserRole.SYSTEM_ADMIN: frozenset(
        {
            Permission.PLATFORM_MANAGE,
        }
    ),
}

# Permissions that a Store Owner may explicitly delegate per internal role.
# Never includes users:manage, reports:approve, settings:manage, or platform:manage.
DELEGATABLE_ROLE_PERMISSIONS: Mapping[UserRole, frozenset[Permission]] = {
    UserRole.STORE_ADMIN: frozenset(
        {
            Permission.PRODUCTS_PRICE_UPDATE,
            Permission.PURCHASES_APPROVE,
            Permission.STOCK_OPNAME_APPROVE,
            Permission.RECIPES_MANAGE,
            Permission.USERS_MANAGE_CASHIERS,
            Permission.REPORTS_READ,
        }
    ),
    UserRole.CASHIER: frozenset(),
}

# Default permissions that a Store Owner may explicitly revoke per internal role.
REVOCABLE_ROLE_PERMISSIONS: Mapping[UserRole, frozenset[Permission]] = {
    UserRole.STORE_ADMIN: frozenset(
        {
            Permission.POS_ACCESS,
            Permission.SALES_CREATE,
            Permission.PRODUCTS_MANAGE,
            Permission.SUPPLIERS_MANAGE,
            Permission.WASTE_RECORD,
        }
    ),
    UserRole.CASHIER: frozenset(),
}


def get_permissions_for_role(role: UserRole) -> frozenset[Permission]:
    """Return the immutable base permission set granted to a canonical role (deny by default)."""
    return ROLE_PERMISSIONS.get(role, frozenset())


def resolve_effective_permissions(
    role: UserRole,
    overrides: Mapping[str, object] | None = None,
) -> frozenset[Permission]:
    """Compute effective permissions from role defaults plus validated Owner overrides."""
    base = set(get_permissions_for_role(role))
    if not overrides or not isinstance(overrides, Mapping):
        return frozenset(base)

    allowed_grants = DELEGATABLE_ROLE_PERMISSIONS.get(role, frozenset())
    allowed_revokes = REVOCABLE_ROLE_PERMISSIONS.get(role, frozenset())

    raw_grants = overrides.get("grant")
    if isinstance(raw_grants, (list, tuple, set)):
        for item in raw_grants:
            try:
                perm = Permission(str(item))
            except ValueError:
                continue
            if perm in allowed_grants:
                base.add(perm)

    raw_revokes = overrides.get("revoke")
    if isinstance(raw_revokes, (list, tuple, set)):
        for item in raw_revokes:
            try:
                perm = Permission(str(item))
            except ValueError:
                continue
            if perm in allowed_revokes:
                base.discard(perm)

    return frozenset(base)


def role_has_permission(role: UserRole, permission: Permission) -> bool:
    """Return True when the role explicitly includes the given permission."""
    return permission in get_permissions_for_role(role)
