"""Centralized RBAC roles, permission identifiers, and role-permission mappings."""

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
    POS_ACCESS = "pos:access"
    SALES_CREATE = "sales:create"
    SALES_READ = "sales:read"
    INVENTORY_READ = "inventory:read"
    INVENTORY_MANAGE = "inventory:manage"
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
    AUDIT_READ = "audit:read"
    USERS_MANAGE = "users:manage"
    PLATFORM_MANAGE = "platform:manage"


ROLE_PERMISSIONS: Mapping[UserRole, frozenset[Permission]] = {
    UserRole.STORE_OWNER: frozenset(
        {
            Permission.DASHBOARD_READ,
            Permission.PRODUCTS_READ,
            Permission.PRODUCTS_MANAGE,
            Permission.POS_ACCESS,
            Permission.SALES_CREATE,
            Permission.SALES_READ,
            Permission.INVENTORY_READ,
            Permission.INVENTORY_MANAGE,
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
            Permission.AUDIT_READ,
            Permission.USERS_MANAGE,
        }
    ),
    UserRole.CASHIER: frozenset(
        {
            Permission.POS_ACCESS,
            Permission.SALES_CREATE,
            Permission.SALES_READ,
            Permission.PRODUCTS_READ,
            Permission.NOTIFICATIONS_READ,
        }
    ),
    UserRole.STORE_ADMIN: frozenset(
        {
            Permission.DASHBOARD_READ,
            Permission.PRODUCTS_READ,
            Permission.PRODUCTS_MANAGE,
            Permission.INVENTORY_READ,
            Permission.INVENTORY_MANAGE,
            Permission.SUPPLIERS_READ,
            Permission.SUPPLIERS_MANAGE,
            Permission.SUPPLIERS_QR_GENERATE,
            Permission.SUPPLIERS_QR_SCAN,
            Permission.AGREEMENTS_READ,
            Permission.AGREEMENTS_MANAGE,
            Permission.CONSIGNMENT_READ_OWN,
            Permission.CONSIGNMENT_READ,
            Permission.CONSIGNMENT_CREATE,
            Permission.CONSIGNMENT_MANAGE,
            Permission.CONSIGNMENT_CONFIRM,
            Permission.OCR_PROCESS,
            Permission.EXPENSES_MANAGE,
            Permission.REPORTS_READ,
            Permission.NOTIFICATIONS_READ,
            Permission.NOTIFICATIONS_MANAGE,
            Permission.AUDIT_READ,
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


def get_permissions_for_role(role: UserRole) -> frozenset[Permission]:
    """Return the immutable permission set granted to a canonical role (deny by default)."""
    return ROLE_PERMISSIONS.get(role, frozenset())


def role_has_permission(role: UserRole, permission: Permission) -> bool:
    """Return True when the role explicitly includes the given permission."""
    return permission in get_permissions_for_role(role)
