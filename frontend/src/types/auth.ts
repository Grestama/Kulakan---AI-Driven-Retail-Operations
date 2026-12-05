/**
 * Authentication, User Profile, Role, and Permission TypeScript contracts.
 * Strictly aligned with:
 * - backend/app/core/security/permissions.py
 * - backend/app/modules/auth/schemas.py
 * - backend/app/modules/users/schemas.py
 */

export type UserRole =
  | "store_owner"
  | "cashier"
  | "store_admin"
  | "supplier"
  | "system_admin";

export type Permission =
  | "dashboard:read"
  | "products:read"
  | "products:manage"
  | "pos:access"
  | "sales:create"
  | "sales:read"
  | "inventory:read"
  | "inventory:manage"
  | "suppliers:read"
  | "suppliers:manage"
  | "suppliers:qr:generate"
  | "suppliers:qr:scan"
  | "suppliers:qr:revoke"
  | "agreements:read"
  | "agreements:manage"
  | "agreements:approve"
  | "consignment:read_own"
  | "consignment:read"
  | "consignment:create"
  | "consignment:manage"
  | "consignment:confirm"
  | "ocr:process"
  | "expenses:manage"
  | "reports:read"
  | "reports:approve"
  | "notifications:read"
  | "notifications:manage"
  | "audit:read"
  | "users:manage"
  | "platform:manage";

export interface AuthenticatedUser {
  id: string;
  full_name: string;
  email: string;
  role: UserRole;
  store_id: string | null;
  is_active: boolean;
  permissions: Permission[];
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: AuthenticatedUser;
}

export interface LogoutResponse {
  status: "ok";
  message: string;
}

export interface UserProfile {
  id: string;
  store_id: string | null;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  offset: number;
  limit: number;
}
