/**
 * Supplier, Supplier QR, Consignment Agreement & Consignment Receipt TypeScript contracts
 * (FR-013..FR-018). Strictly aligned with backend/app/modules/{suppliers,consignment}/schemas.py.
 */

import type { ExpirationStatus } from "@/types/inventory";

export type CooperationStatus = "active" | "suspended" | "inactive";
export type RelationshipStatus = "active" | "inactive";
export type AgreementStatus =
  | "draft"
  | "pending_approval"
  | "active"
  | "suspended"
  | "expired"
  | "terminated";
export type ReceiptStatus = "draft" | "confirmed" | "cancelled";
export type InventoryPostingStatus = "not_applicable" | "pending_inventory" | "posted";

export interface SupplierItem {
  id: string;
  store_id: string;
  user_id: string | null;
  supplier_code: string;
  name: string;
  contact_person: string | null;
  phone: string | null;
  email: string | null;
  address: string | null;
  business_location: string | null;
  cooperation_status: CooperationStatus;
  qr_code_id: string | null;
  qr_is_active: boolean;
  whatsapp_phone_e164?: string | null;
  whatsapp_phone_verified?: boolean;
  whatsapp_verified_at?: string | null;
  whatsapp_web_url?: string | null;
  created_at: string;
  updated_at: string;
  created_by: string | null;
  updated_by: string | null;
}

export interface SupplierListResponse {
  items: SupplierItem[];
  total: number;
  offset: number;
  limit: number;
}

export interface CreateSupplierRequest {
  supplier_code: string;
  name: string;
  contact_person?: string | null;
  phone?: string | null;
  whatsapp_phone?: string | null;
  confirm_whatsapp_phone?: boolean;
  email?: string | null;
  address?: string | null;
  business_location?: string | null;
  cooperation_status?: CooperationStatus;
}

export interface UpdateSupplierRequest {
  supplier_code?: string;
  name?: string;
  contact_person?: string | null;
  phone?: string | null;
  whatsapp_phone?: string | null;
  confirm_whatsapp_phone?: boolean;
  email?: string | null;
  address?: string | null;
  business_location?: string | null;
  cooperation_status?: CooperationStatus;
}

export interface SupplierProductItem {
  id: string;
  store_id: string;
  supplier_id: string;
  product_id: string;
  product_name: string;
  product_category: string;
  product_unit: string;
  product_status: string;
  relationship_status: RelationshipStatus;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface SupplierProductListResponse {
  supplier_id: string;
  items: SupplierProductItem[];
  total: number;
}

export interface SupplierQRResponse {
  supplier_id: string;
  store_id: string;
  supplier_code: string;
  supplier_name: string;
  qr_code_id: string;
  payload: string;
  payload_version: string;
  is_active: boolean;
  issued_at: string;
  svg_image: string;
  png_data_uri: string;
}

export interface SupplierSummary {
  id: string;
  store_id: string;
  supplier_code: string;
  name: string;
  cooperation_status: CooperationStatus;
  qr_is_active: boolean;
}

export interface ScanSupplierQRResponse {
  valid: boolean;
  payload_version: string;
  supplier: SupplierSummary;
}

export interface LinkSupplierAccountRequest {
  email?: string;
  full_name?: string;
  password?: string;
  existing_user_id?: string;
}

export interface SupplierAccountLinkResponse {
  supplier_id: string;
  store_id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
}

export interface AgreementItem {
  id: string;
  store_id: string;
  supplier_id: string;
  agreement_number: string;
  terms_summary: string;
  terms_data: Record<string, unknown>;
  effective_from: string;
  effective_until: string | null;
  status: AgreementStatus;
  version: number;
  approved_by: string | null;
  approved_at: string | null;
  terminated_by: string | null;
  terminated_at: string | null;
  termination_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface AgreementListResponse {
  items: AgreementItem[];
  total: number;
  offset: number;
  limit: number;
}

export interface CreateAgreementRequest {
  supplier_id: string;
  agreement_number: string;
  terms_summary: string;
  terms_data: Record<string, unknown>;
  effective_from: string;
  effective_until?: string | null;
  initial_status?: "draft" | "pending_approval";
}

export interface ConsignmentReceiptItemInput {
  product_id: string;
  quantity: number;
  batch_reference?: string | null;
  expiration_status: ExpirationStatus;
  expiration_date?: string | null;
  notes?: string | null;
}

export interface ConsignmentReceiptLine {
  id: string;
  receipt_id: string;
  product_id: string;
  line_number: number;
  quantity_received: number;
  product_name_snapshot: string;
  unit_snapshot: string;
  batch_reference: string | null;
  expiration_date: string | null;
  expiration_status: ExpirationStatus;
  requires_expiry_inspection: boolean;
  inventory_batch_key: string | null;
  notes: string | null;
  quantity_sold: number | null;
  quantity_returned: number | null;
  quantity_damaged: number | null;
  quantity_remaining: number | null;
}

export interface ConsignmentReceipt {
  id: string;
  store_id: string;
  supplier_id: string;
  agreement_id: string;
  receipt_number: string;
  received_at: string;
  status: ReceiptStatus;
  inventory_posting_status: InventoryPostingStatus;
  notes: string | null;
  items: ConsignmentReceiptLine[];
  confirmed_by: string | null;
  confirmed_at: string | null;
  cancelled_by: string | null;
  cancelled_at: string | null;
  cancellation_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConsignmentReceiptListResponse {
  items: ConsignmentReceipt[];
  total: number;
  offset: number;
  limit: number;
}

export interface CreateConsignmentReceiptRequest {
  supplier_id: string;
  agreement_id: string;
  received_at?: string | null;
  notes?: string | null;
  items: ConsignmentReceiptItemInput[];
}

/* ===== Phase 13 — Isolated Supplier Tracking Portal & QR Identity Gate ===== */

export type SupplierPortalPeriodPreset =
  | "today"
  | "last_7_days"
  | "current_month"
  | "current_year"
  | "custom";

export type SupplierQRResolutionStatus = "active" | "revoked" | "inactive" | "not_found";

export interface PublicSupplierQRIdentityResponse {
  valid: boolean;
  status: SupplierQRResolutionStatus;
  platform_name: string;
  payload_version: string | null;
  store_name: string | null;
  supplier_name: string | null;
  supplier_code: string | null;
  cooperation_status: CooperationStatus | null;
  has_portal_account: boolean;
  requires_authentication: true;
  message: string;
}

export interface VerifyMySupplierQRResponse {
  verified: true;
  supplier_code: string;
  supplier_name: string;
  store_name: string;
  qr_is_active: boolean;
  message: string;
}

export interface SupplierPortalHeader {
  supplier_id: string;
  supplier_code: string;
  name: string;
  contact_person: string | null;
  phone: string | null;
  email: string | null;
  address: string | null;
  business_location: string | null;
  cooperation_status: CooperationStatus;
  qr_is_active: boolean;
  has_qr_identity: boolean;
  store_name: string;
  store_timezone: string;
}

export interface SupplierPortalKPIs {
  units_received_in_period: number;
  units_received_total: number;
  units_sold_in_period: number;
  units_remaining_active: number;
  units_returned_in_period: number;
  units_damaged_in_period: number;
  units_expired_in_period: number;
  units_returned_or_damaged_in_period: number;
  live_gross_consignment_sales: string;
  live_discount_adjustment: string;
  live_return_damage_adjustment: string;
  live_net_consignment_sales: string;
  live_estimated_entitlement: string;
  approved_settlement_entitlement: string;
  paid_settlement_entitlement: string;
  pending_settlement_count: number;
  paid_settlement_count: number;
  disputed_settlement_count: number;
  has_unresolved_terms: boolean;
  unresolved_terms_notes: string[];
}

export interface SupplierPortalBatchItem {
  id: string;
  product_id: string;
  product_name: string;
  unit: string;
  batch_code: string;
  batch_reference: string | null;
  receipt_number: string | null;
  received_at: string;
  initial_quantity: number;
  remaining_quantity: number;
  sold_quantity: number;
  returned_quantity: number;
  damaged_quantity: number;
  expired_quantity: number;
  expiry_date: string | null;
  expiration_status: ExpirationStatus;
  expiry_state: string;
  days_until_expiry: number | null;
  status: string;
}

export interface SupplierPortalProductItem {
  product_id: string;
  product_name: string;
  category: string;
  unit: string;
  product_status: string;
  relationship_status: RelationshipStatus;
  first_received_at: string | null;
  last_received_at: string | null;
  units_received_total: number;
  units_received_in_period: number;
  units_sold_total: number;
  units_sold_in_period: number;
  units_remaining_active: number;
  units_returned_total: number;
  units_returned_in_period: number;
  units_damaged_total: number;
  units_damaged_in_period: number;
  units_expired_total: number;
  units_expired_in_period: number;
  active_batch_count: number;
  nearest_expiry_date: string | null;
  nearest_expiry_state: string | null;
  days_until_nearest_expiry: number | null;
  estimated_net_sales_in_period: string;
  estimated_entitlement_in_period: string;
}

export interface SupplierPortalSaleLineItem {
  id: string;
  sold_at: string | null;
  transaction_number: string | null;
  product_id: string;
  product_name: string;
  batch_code: string | null;
  quantity: number;
  unit_sale_price: string;
  gross_amount: string;
  net_amount: string;
  sharing_scheme: string | null;
  supplier_rate_pct: string | null;
  supplier_share_amount: string;
  line_type: string;
  note: string | null;
}

export type SupplierPortalActivityType =
  | "receipt_confirmed"
  | "sale_verified"
  | "supplier_return"
  | "damaged"
  | "expired"
  | "stock_adjustment"
  | "settlement_approved"
  | "settlement_paid"
  | "settlement_disputed";

export interface SupplierPortalActivityItem {
  id: string;
  event_type: SupplierPortalActivityType;
  occurred_at: string;
  title: string;
  description: string;
  product_name: string | null;
  batch_code: string | null;
  reference_code: string | null;
  quantity_delta: number | null;
  amount: string | null;
}

export interface SupplierPortalAgreementItem {
  id: string;
  agreement_number: string;
  version: number;
  status: AgreementStatus;
  effective_from: string;
  effective_until: string | null;
  terms_summary: string;
  sharing_scheme: "percentage" | "fixed_unit_price" | "unresolved";
  supplier_rate_pct: string | null;
  store_rate_pct: string | null;
  default_supplier_unit_price: string | null;
  damage_policy: string;
  return_policy: string;
  discount_policy: string;
  is_terms_valid: boolean;
  terms_validation_error: string | null;
}

export interface SupplierPortalSettlementItem {
  id: string;
  statement_number: string;
  period_start: string;
  period_end: string;
  currency: string;
  status: string;
  consignment_units_sold: number;
  consignment_units_returned: number;
  consignment_units_damaged: number;
  gross_consignment_sales: string;
  discount_adjustment: string;
  return_damage_adjustment: string;
  net_consignment_sales: string;
  supplier_entitlement_amount: string;
  has_unresolved_terms: boolean;
  settled_at: string | null;
  settlement_method: string | null;
  settlement_reference: string | null;
  settlement_note: string | null;
  created_at: string;
}

export interface SupplierPortalReceiptLineItem {
  id: string;
  product_id: string;
  product_name: string;
  unit: string;
  batch_reference: string | null;
  quantity_received: number;
  quantity_sold: number;
  quantity_returned: number;
  quantity_damaged: number;
  quantity_expired: number;
  quantity_remaining: number;
  expiration_date: string | null;
  expiration_status: ExpirationStatus;
}

export interface SupplierPortalReceiptItem {
  id: string;
  receipt_number: string;
  agreement_number: string | null;
  received_at: string;
  confirmed_at: string | null;
  inventory_posting_status: InventoryPostingStatus;
  notes: string | null;
  total_units_received: number;
  items: SupplierPortalReceiptLineItem[];
}

export interface SupplierPortalMovementItem {
  id: string;
  occurred_at: string;
  batch_id: string;
  batch_code: string;
  movement_type: string;
  quantity_change: number;
  quantity_before: number;
  quantity_after: number;
  reference_type: string;
  reference_code: string | null;
  reason: string | null;
  description: string | null;
}

export interface SupplierPortalOverviewResponse {
  currency: string;
  period_preset: SupplierPortalPeriodPreset;
  period_start: string;
  period_end: string;
  generated_at: string;
  expiry_warning_days: number;
  unread_notifications_count: number;
  profile: SupplierPortalHeader;
  kpis: SupplierPortalKPIs;
  products: SupplierPortalProductItem[];
  batches: SupplierPortalBatchItem[];
  receipts: SupplierPortalReceiptItem[];
  sales_history: SupplierPortalSaleLineItem[];
  agreements: SupplierPortalAgreementItem[];
  settlements: SupplierPortalSettlementItem[];
  activities: SupplierPortalActivityItem[];
  operational_disclaimer: string;
}

export interface SupplierPortalProductLifecycle {
  received_total: number;
  available_active: number;
  sold_total: number;
  returned_total: number;
  damaged_total: number;
  expired_total: number;
  other_adjustment_net: number;
}

export interface SupplierPortalProductDetailResponse {
  currency: string;
  period_preset: SupplierPortalPeriodPreset;
  period_start: string;
  period_end: string;
  generated_at: string;
  product: SupplierPortalProductItem;
  lifecycle: SupplierPortalProductLifecycle;
  batches: SupplierPortalBatchItem[];
  receipts: SupplierPortalReceiptItem[];
  sales_history: SupplierPortalSaleLineItem[];
  movements: SupplierPortalMovementItem[];
  operational_disclaimer: string;
}

/* ===== Store 6-Character UMKM Partner Token & Optional Supplier Multi-UMKM ===== */

export interface StorePartnerTokenResponse {
  store_id: string;
  store_name: string;
  partner_token: string;
  partner_token_updated_at: string | null;
}

export interface SupplierPartnerItem {
  supplier_id: string;
  store_id: string;
  store_name: string;
  supplier_code: string;
  supplier_name: string;
  cooperation_status: CooperationStatus;
  is_active_workspace: boolean;
}

export interface SupplierPartnerListResponse {
  active_store_id: string | null;
  items: SupplierPartnerItem[];
  total: number;
}

export interface JoinUmkmPartnerResponse {
  joined_partner: SupplierPartnerItem;
  active_store_id: string | null;
  access_token: string | null;
  expires_in: number | null;
  partners: SupplierPartnerItem[];
}

export interface SwitchUmkmPartnerResponse {
  active_store_id: string;
  active_supplier_id: string;
  access_token: string;
  expires_in: number;
  partners: SupplierPartnerItem[];
}
