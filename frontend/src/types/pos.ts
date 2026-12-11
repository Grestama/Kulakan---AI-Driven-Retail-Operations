/**
 * Voice AI, POS Cart, Sale, Receipt & Midtrans Dynamic QRIS Payment TypeScript contracts
 * (FR-005..FR-012). Strictly aligned with backend/app/modules/{voice,pos,payments}/schemas.py.
 */

export type VoiceProcessingStatus = "PROCESSING" | "COMPLETED" | "NEEDS_CONFIRMATION" | "FAILED";
export type VoiceIntent = "ADD_TO_CART" | "UNKNOWN";
export type MatchStatus = "MATCHED" | "AMBIGUOUS" | "NOT_FOUND";
export type SaleStatus =
  | "draft"
  | "awaiting_confirmation"
  | "awaiting_payment"
  | "paid"
  | "failed"
  | "expired"
  | "cancelled";
export type PaymentStatus =
  | "pending"
  | "reconciliation_required"
  | "paid"
  | "failed"
  | "expired"
  | "cancelled";
export type ReconciliationStatus =
  | "none"
  | "reconciliation_required"
  | "reconciled"
  | "manual_stock_reconciliation_required";

export interface VoiceCapabilitiesResponse {
  supported_formats: string[];
  max_audio_bytes: number;
  min_audio_duration_seconds: number;
  max_audio_duration_seconds: number;
  default_language: string;
  ai_inference_enabled?: boolean;
  speech_provider_mode: string;
  speech_provider_ready: boolean;
  nlu_provider_mode: string;
  raw_audio_retained: boolean;
  requires_human_confirmation: boolean;
}

export interface VoiceProductCandidate {
  product_id: string;
  product_name: string;
  unit?: string;
  category?: string;
  matched_text?: string;
  score?: number;
}

export interface EvaluatedVoiceItem {
  product_mention: string;
  original_phrase: string;
  quantity: number | null;
  quantity_raw: string | null;
  quantity_status: string;
  unit_mention: string | null;
  match_status: MatchStatus;
  matched_product_id: string | null;
  matched_product_name: string | null;
  matched_product_unit: string | null;
  matched_product_category: string | null;
  matching_method: string;
  candidates: VoiceProductCandidate[];
  confidence: Record<string, unknown>;
  correction: Record<string, unknown>;
  ready_for_cart_draft: boolean;
}

export interface VoiceProcessResponse {
  status: VoiceProcessingStatus;
  requires_human_confirmation: boolean;
  intent: VoiceIntent;
  transcript: string;
  language: string | null;
  evaluation: {
    status: VoiceProcessingStatus;
    requires_human_confirmation: boolean;
    asr_confidence: number | null;
    total_items: number;
    matched_items: number;
    ambiguous_items: number;
    not_found_items: number;
    invalid_quantity_items: number;
    items: EvaluatedVoiceItem[];
    warnings: string[];
    next_actions: string[];
  };
  metadata: {
    store_id: string;
    processing_ms: number;
    audio_format: string;
    audio_size_bytes: number;
    audio_duration_seconds: number | null;
    raw_audio_retained: boolean;
    asr_provider_ready: boolean;
    nlu_provider_mode: string;
  };
}

export interface SaleItemLine {
  id: string;
  sale_id: string;
  product_id: string;
  line_number: number;
  product_name_snapshot: string;
  product_category_snapshot: string;
  unit_snapshot: string;
  quantity: number;
  unit_price_snapshot: string;
  subtotal: string;
  item_source: "manual" | "voice";
  created_at: string;
  updated_at: string;
}

export interface SaleRecord {
  id: string;
  store_id: string;
  cashier_id: string;
  shift_id?: string | null;
  transaction_number: string | null;
  status: SaleStatus;
  input_source: "manual" | "voice" | "mixed";
  transaction_date: string;
  subtotal: string;
  grand_total: string;
  currency: string;
  confirmed_at: string | null;
  cancelled_at: string | null;
  cancellation_reason: string | null;
  stock_deduction_status: "not_deducted" | "deducted";
  paid_at: string | null;
  payment_reference: string | null;
  payment_method: string | null;
  notes: string | null;
  items: SaleItemLine[];
  created_at: string;
  updated_at: string;
}

export interface SaleListResponse {
  items: SaleRecord[];
  total: number;
  offset: number;
  limit: number;
}

export interface CartValidationResponse {
  sale_id: string;
  status: SaleStatus;
  is_ready_for_confirmation: boolean;
  pricing: {
    currency: string;
    subtotal: string;
    grand_total: string;
    has_price_changes: boolean;
  };
  stock_validation: {
    sale_id: string;
    is_valid: boolean;
    items: Array<{
      product_id: string;
      product_name: string;
      requested_quantity: number;
      total_available_quantity: number;
      can_fulfill: boolean;
      shortage_quantity: number;
      message: string | null;
    }>;
    errors: string[];
  };
  issues: Array<{ code: string; message: string; product_id?: string | null }>;
  sale: SaleRecord;
}

export interface PosReceiptResponse {
  receipt_type: string;
  is_final_payment_proof: boolean;
  sale_id: string;
  transaction_number: string | null;
  transaction_date: string;
  transaction_status: SaleStatus;
  store: { store_id: string; store_name: string; timezone: string };
  cashier: { cashier_id: string; cashier_name: string };
  items: Array<{
    line_number: number;
    product_id: string;
    product_name: string;
    unit: string;
    quantity: number;
    unit_price: string;
    subtotal: string;
  }>;
  subtotal: string;
  grand_total: string;
  currency: string;
  stock_deduction_status: string;
  confirmed_at: string | null;
  paid_at: string | null;
  payment_method: string | null;
  payment_reference: string | null;
  notice: string | null;
}

export interface PaymentAttemptRecord {
  id: string;
  payment_id: string;
  sale_id: string;
  attempt_number: number;
  provider: string;
  payment_method: string;
  acquirer: string | null;
  amount: string;
  currency: string;
  gateway_order_id: string;
  gateway_transaction_id: string | null;
  status: string;
  gateway_transaction_status: string | null;
  qr_string: string | null;
  qr_code_url: string | null;
  qris_expires_at: string | null;
  gateway_status_message: string | null;
  error_code: string | null;
  paid_at: string | null;
  created_at: string;
}

export interface PaymentRecord {
  id: string;
  store_id: string;
  sale_id: string;
  transaction_number: string | null;
  sale_status: SaleStatus;
  stock_deduction_status: string;
  provider: string;
  payment_method: string;
  amount: string;
  currency: string;
  status: PaymentStatus;
  reconciliation_status: ReconciliationStatus;
  active_attempt_id: string | null;
  gateway_order_id: string | null;
  gateway_transaction_id: string | null;
  paid_at: string | null;
  created_at: string;
  updated_at: string;
  active_attempt: PaymentAttemptRecord | null;
  attempts_count: number;
  idempotent_replay: boolean;
}

export interface CreateCashPaymentRequest {
  sale_id: string;
  cash_received: string;
  idempotency_key: string;
  notes?: string;
}

export interface CashPaymentResponse {
  payment: PaymentRecord;
  cash_received: string;
  change_amount: string;
}
