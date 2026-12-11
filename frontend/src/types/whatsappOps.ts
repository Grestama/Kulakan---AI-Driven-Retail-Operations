/**
 * Phase 8 Compliant WhatsApp Business Operational Channel TypeScript contracts.
 */

export type WhatsAppLinkStatus =
  | "pending_verification"
  | "verified"
  | "unlinked"
  | "revoked";

export interface WhatsAppUserLinkItem {
  id: string;
  store_id: string;
  user_id: string;
  user_name: string;
  user_role: string;
  phone_e164: string;
  status: WhatsAppLinkStatus;
  opt_in_notifications: boolean;
  verified_at: string | null;
  unlinked_at: string | null;
  last_interaction_at: string | null;
  verification_code_expires_at: string | null;
  created_at: string;
}

export interface InitiateWhatsAppLinkResponse {
  link: WhatsAppUserLinkItem;
  verification_code: string;
  expires_in_minutes: number;
  instructions: string;
}

export interface WhatsAppUserLinkListResponse {
  items: WhatsAppUserLinkItem[];
  total: number;
}

export interface WhatsAppQuotaInfo {
  store_id: string;
  monthly_outbound_limit: number;
  monthly_utility_limit: number;
  monthly_budget_cap_idr: string;
  free_service_monthly_allowance: number;
  allow_proactive_alerts: boolean;
  alert_on_quota_pct: number;
}

export interface WhatsAppRateCardInfo {
  region: string;
  source_note: string;
  inbound_idr: string;
  service_idr: string;
  utility_idr: string;
  authentication_idr: string;
  marketing_idr: string;
  free_service_monthly_allowance: number;
  ppn_rate_pct: string;
}

export interface WhatsAppUsageSummaryResponse {
  store_id: string;
  period_month: string;
  inbound_count: number;
  outbound_production_count: number;
  outbound_demo_count: number;
  service_count: number;
  utility_count: number;
  failed_count: number;
  free_service_remaining: number;
  estimated_cost_before_tax_idr: string;
  estimated_ppn_idr: string;
  estimated_total_cost_idr: string;
  quota: WhatsAppQuotaInfo;
  quota_utilization_pct: string;
  quota_warning_triggered: boolean;
  rate_card: WhatsAppRateCardInfo;
}

export interface OperationalCommandResponse {
  matched_command: string;
  allowed: boolean;
  is_demo: boolean;
  reply_text: string;
  web_fallback_path: string;
  rate_category: string;
  estimated_cost_idr: string;
  within_free_tier: boolean;
}

export interface WhatsAppCompliancePolicyResponse {
  channel_role: string;
  web_is_primary_source_of_truth: boolean;
  official_api_only: boolean;
  api_provider: string;
  general_purpose_ai_chatbot_enabled: boolean;
  allowed_commands: string[];
  meta_policy_note: string;
  customer_service_window_hours: number;
  requires_verified_account_link: boolean;
  supplier_wa_is_optional: boolean;
  qr_separation_note: string;
}

export type SupplierWhatsAppTemplateKey =
  | "wa_web_supplier_confirm"
  | "wa_web_supplier_receipt"
  | "wa_web_supplier_restock"
  | "wa_web_supplier_activation";

export interface SupplierWhatsAppTemplateItem {
  key: SupplierWhatsAppTemplateKey;
  label: string;
  body: string;
  is_custom: boolean;
  updated_at: string | null;
}

export interface SupplierWhatsAppTemplatesResponse {
  store_id: string;
  store_name: string;
  placeholders: string[];
  items: SupplierWhatsAppTemplateItem[];
}

export interface BuildSupplierWhatsAppLinkResponse {
  supplier_id: string;
  supplier_name: string;
  phone_e164: string;
  whatsapp_phone_verified: boolean;
  template_key: SupplierWhatsAppTemplateKey;
  rendered_message: string;
  whatsapp_web_url: string;
}
