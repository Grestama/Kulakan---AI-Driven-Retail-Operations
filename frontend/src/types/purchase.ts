/**
 * Phase 3 Purchase Header & Purchase Item TypeScript contracts.
 * Strictly aligned with backend/app/modules/purchases/schemas.py.
 */

import type { ExpirationStatus } from "@/types/inventory";

export type PurchaseStatus = "draft" | "awaiting_review" | "confirmed" | "cancelled";
export type PurchaseSourceType = "ocr_receipt" | "manual";
export type PurchaseInventoryPostingStatus =
  | "not_posted"
  | "partially_posted"
  | "posted_to_inventory"
  | "cancelled";

export interface PurchaseItemRecord {
  id: string;
  store_id: string;
  purchase_id: string;
  ocr_line_item_id: string | null;
  product_id: string | null;
  inventory_batch_id: string | null;
  batch_ids?: string[];
  line_number: number;
  raw_item_name: string | null;
  normalized_item_name: string;
  quantity: number;
  unit: string;
  unit_price: string | null;
  subtotal: string | null;
  expiration_status: ExpirationStatus;
  expiration_date: string | null;
  expiry_source: "none" | "ocr_explicit" | "manual";
  entry_source: "ocr" | "ocr_corrected" | "manual";
  mapping_status: "mapped" | "unmapped";
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface PurchaseRecord {
  id: string;
  store_id: string;
  ocr_document_id: string | null;
  ocr_extraction_id: string | null;
  supplier_id: string | null;
  purchase_number: string;
  supplier_name_snapshot: string | null;
  invoice_number: string | null;
  transaction_date: string | null;
  subtotal_amount: string | null;
  discount_amount: string | null;
  tax_amount: string | null;
  additional_fee_amount: string | null;
  total_amount: string | null;
  currency: string;
  status: PurchaseStatus;
  source_type: PurchaseSourceType;
  inventory_posting_status: PurchaseInventoryPostingStatus;
  notes: string | null;
  confirmed_by: string | null;
  confirmed_at: string | null;
  cancelled_by: string | null;
  cancelled_at: string | null;
  cancel_reason: string | null;
  created_at: string;
  updated_at: string;
  items: PurchaseItemRecord[];
}

export interface PurchaseListResponse {
  items: PurchaseRecord[];
  total: number;
  offset: number;
  limit: number;
}

export interface CreateManualPurchaseItemInput {
  product_name: string;
  product_id?: string | null;
  quantity: number;
  unit: string;
  unit_price?: string | null;
  subtotal?: string | null;
  expiration_status: ExpirationStatus;
  expiration_date?: string | null;
  notes?: string | null;
}

export interface CreateManualPurchaseRequest {
  supplier_id?: string | null;
  supplier_name?: string | null;
  invoice_number?: string | null;
  transaction_date?: string | null;
  discount_amount?: string;
  tax_amount?: string;
  additional_fee_amount?: string;
  total_amount?: string | null;
  notes?: string | null;
  post_to_inventory?: boolean;
  idempotency_key?: string;
  items: CreateManualPurchaseItemInput[];
}

export interface PurchaseLotSplitInput {
  quantity: number;
  expiration_status: ExpirationStatus;
  expiration_date?: string | null;
  batch_reference?: string | null;
  notes?: string | null;
}

export interface PurchaseItemSplitInput {
  purchase_item_id: string;
  pack_size?: string | null;
  lots: PurchaseLotSplitInput[];
}

export interface PostPurchaseToInventoryRequest {
  item_splits?: PurchaseItemSplitInput[];
  item_pack_sizes?: Record<string, string>;
}
