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
