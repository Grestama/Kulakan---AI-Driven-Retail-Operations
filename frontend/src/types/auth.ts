/**
 * Authentication, Google OIDC, User Profile, Role, and Permission TypeScript contracts.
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

export type AccountStatus = "active" | "pending" | "suspended" | "disabled";

export type StoreBusinessType = "culinary" | "retail_consignment" | "hybrid";

export type ExpiryUsablePolicy = "inclusive_expiry_date" | "strict_before_expiry";

export type Permission =
  | "dashboard:read"
  | "products:read"
  | "products:manage"
  | "products:price_update"
  | "pos:access"
  | "sales:create"
  | "sales:read"
  | "shifts:manage"
  | "inventory:read"
  | "inventory:manage"
  | "waste:record"
  | "recipes:manage"
  | "stock_opname:approve"
  | "purchases:approve"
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
  | "settings:manage"
  | "audit:read"
  | "users:manage"
  | "users:manage_cashiers"
  | "platform:manage";

export interface AuthenticatedUser {
  id: string;
  full_name: string;
  email: string;
  role: UserRole;
  store_id: string | null;
  is_active: boolean;
  account_status?: AccountStatus;
  email_verified?: boolean;
  avatar_url?: string | null;
  auth_providers?: string[];
  permissions: Permission[];
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface RegisterUmkmRequest {
  full_name: string;
  email: string;
  password: string;
  store_name: string;
  business_type?: StoreBusinessType;
  timezone?: string;
  consignment_enabled?: boolean;
  expiry_warning_days?: number;
  expiry_usable_until_policy?: ExpiryUsablePolicy;
}

export interface RegisterSupplierRequest {
  activation_token: string;
  full_name: string;
  email: string;
  password: string;
  whatsapp_phone?: string;
}

export interface SupplierRegisterResponse {
  outcome: "authenticated" | "account_pending";
  message: string;
  access_token: string | null;
  token_type: "bearer";
  expires_in: number | null;
  user: AuthenticatedUser | null;
  store_name: string;
  supplier_name: string;
  supplier_code: string;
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

/* ===== Phase 14 — Google OpenID Connect (OIDC) & Account Profile ===== */

export type GoogleAuthOutcome =
  | "authenticated"
  | "onboarding_required"
  | "link_required"
  | "account_pending";

export type OnboardingFlowKind = "umkm_owner" | "supplier_activation" | "supplier_qr";

export interface GoogleAuthConfigResponse {
  enabled: boolean;
  client_id: string | null;
  redirect_flow_enabled: boolean;
  scopes: string[];
}

export interface GoogleVerifyRequest {
  id_token: string;
  nonce?: string;
  supplier_qr_payload?: string;
  activation_token?: string;
}

export interface GoogleActivationContextPreview {
  store_name: string;
  supplier_name: string;
  supplier_code: string;
  cooperation_status: string;
  email_matched: boolean;
  requires_owner_approval: boolean;
  expires_at: string;
}

export interface GoogleQrContextPreview {
  store_name: string;
  supplier_name: string;
  supplier_code: string;
  cooperation_status: string;
  email_matched: boolean;
  requires_owner_approval: boolean;
}

export interface GoogleAuthOutcomeResponse {
  outcome: GoogleAuthOutcome;
  message: string;
  access_token: string | null;
  token_type: "bearer";
  expires_in: number | null;
  user: AuthenticatedUser | null;
  qr_verified: boolean | null;
  continuation_token: string | null;
  continuation_expires_in: number | null;
  google_email: string | null;
  google_name: string | null;
  google_avatar_url: string | null;
  existing_role: UserRole | null;
  allowed_onboarding_flows: OnboardingFlowKind[];
  qr_context: GoogleQrContextPreview | null;
  activation_context?: GoogleActivationContextPreview | null;
}

export interface GoogleLinkExistingRequest {
  continuation_token: string;
  password: string;
  supplier_qr_payload?: string;
}

export interface GoogleOnboardUmkmRequest {
  continuation_token: string;
  full_name: string;
  store_name: string;
  timezone?: string;
  business_type?: StoreBusinessType;
  consignment_enabled?: boolean;
  expiry_warning_days?: number;
  expiry_usable_until_policy?: ExpiryUsablePolicy;
}

export interface GoogleOnboardSupplierRequest {
  continuation_token: string;
  supplier_qr_payload: string;
  full_name?: string;
}

export interface GoogleActivateSupplierRequest {
  continuation_token: string;
  activation_token: string;
  full_name?: string;
}

export interface GoogleIdentityDetail {
  provider: "google";
  provider_email: string | null;
  provider_email_verified: boolean;
  provider_display_name: string | null;
  provider_avatar_url: string | null;
  linked_at: string;
  last_authenticated_at: string | null;
}

export interface AccountProfile {
  id: string;
  full_name: string;
  email: string;
  email_verified: boolean;
  avatar_url: string | null;
  role: UserRole;
  account_status: AccountStatus;
  is_active: boolean;
  store_id: string | null;
  store_name: string | null;
  supplier_code: string | null;
  supplier_name: string | null;
  auth_providers: string[];
  has_local_credentials: boolean;
  google_identity: GoogleIdentityDetail | null;
  can_edit_email: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface UserSessionSummary {
  id: string;
  created_at: string;
  last_used_at: string;
  expires_at: string;
  user_agent: string | null;
  ip_address: string | null;
  is_current: boolean;
}

export interface UserSessionListResponse {
  items: UserSessionSummary[];
}

export interface PermissionOverrides {
  grant?: string[];
  revoke?: string[];
}

export interface RoleQuotaItem {
  active: number;
  total: number;
  limit: number;
  remaining: number;
}

export interface StoreAccountQuotaSummary {
  store_admin: RoleQuotaItem;
  cashier: RoleQuotaItem;
}

export interface UserProfile {
  id: string;
  store_id: string | null;
  email: string;
  email_verified?: boolean;
  full_name: string;
  avatar_url?: string | null;
  role: UserRole;
  account_status?: AccountStatus;
  is_active: boolean;
  pending_supplier_id?: string | null;
  auth_providers?: string[];
  permission_overrides?: PermissionOverrides | null;
  effective_permissions?: string[];
  last_login_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ResetUserPasswordResponse {
  user: UserProfile;
  generated_password: string | null;
  revoked_sessions: number;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  offset: number;
  limit: number;
}

export interface UserListResponse extends PaginatedResponse<UserProfile> {
  quota?: StoreAccountQuotaSummary | null;
}
