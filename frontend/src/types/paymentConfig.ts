/**
 * TypeScript contracts for BYO-Merchant Midtrans Payment Gateway configuration
 * and POS Cash/QRIS capability checks.
 */

export type MidtransEnvironment = "sandbox" | "production";
export type PaymentVerificationStatus = "unverified" | "verified" | "invalid";
export type POSQrisStatus = "production" | "sandbox" | "not_configured" | "invalid";

export interface PaymentEnvironmentSlot {
  environment: MidtransEnvironment;
  is_configured: boolean;
  is_enabled: boolean;
  merchant_id: string | null;
  server_key_masked: string | null;
  credential_version: number | null;
  qris_acquirer: string | null;
  qris_expiry_minutes: number;
  verification_status: PaymentVerificationStatus;
  last_verified_at: string | null;
  last_verification_message: string | null;
  updated_at: string | null;
}

export interface StorePaymentGatewaySettingsResponse {
  store_id: string;
  cash_enabled: boolean;
  active_environment: MidtransEnvironment | null;
  webhook_url: string;
  sandbox: PaymentEnvironmentSlot;
  production: PaymentEnvironmentSlot;
}

export interface UpsertMidtransConfigRequest {
  store_id?: string;
  merchant_id: string;
  server_key?: string;
  qris_acquirer?: string | null;
  qris_expiry_minutes: number;
  verify_connection: boolean;
  enable_after_verify: boolean;
}

export interface TestMidtransConnectionResponse {
  environment: MidtransEnvironment;
  verified: boolean;
  verification_status: PaymentVerificationStatus;
  message: string;
  checked_at: string;
}

export interface POSPaymentCapabilitiesResponse {
  cash_enabled: boolean;
  qris_enabled: boolean;
  qris_environment: MidtransEnvironment | null;
  qris_status: POSQrisStatus;
  qris_message: string;
  qris_expiry_minutes: number;
  provider: string;
}
