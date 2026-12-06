/**
 * Vision OCR Document Processing, Verification & Duplicate Detection TypeScript contracts
 * (FR-019..FR-023). Strictly aligned with backend/app/modules/ocr/schemas.py.
 */

export type OCRDocumentType =
  | "purchase_receipt"
  | "supplier_document"
  | "consignment_handover"
  | "expense_receipt"
  | "unknown";

export type OCRDocumentStatus =
  | "uploaded"
  | "validating"
  | "processing"
  | "extracted"
  | "needs_review"
  | "approved"
  | "rejected"
  | "failed";

export type DuplicateDocumentStatus =
  | "not_checked"
  | "none"
  | "suspected"
  | "confirmed_duplicate"
  | "confirmed_distinct";

export type DownstreamPostingStatus =
  | "not_posted"
  | "pending_downstream_action"
  | "posted_to_inventory"
  | "posted_to_consignment"
  | "ready_for_expense_phase11"
  | "posting_failed";

export type FieldValidationStatus =
  | "valid"
  | "low_confidence"
  | "unreadable"
  | "ambiguous"
  | "mismatch"
  | "user_corrected"
  | "user_verified";

export interface OCRDocumentItem {
  id: string;
  store_id: string;
  uploaded_by: string;
  document_type: OCRDocumentType;
  document_type_confirmed: boolean;
  original_filename: string;
  storage_provider: string;
  mime_type: string;
  file_size_bytes: number;
  sha256_checksum: string;
  image_width: number | null;
  image_height: number | null;
  image_quality_status: string;
  image_quality_report: Record<string, unknown> | null;
  processing_status: OCRDocumentStatus;
  duplicate_status: DuplicateDocumentStatus;
  active_extraction_id: string | null;
  verified_by: string | null;
  verified_at: string | null;
  approved_by: string | null;
  approved_at: string | null;
  rejected_by: string | null;
  rejected_at: string | null;
  rejection_reason: string | null;
  downstream_posting_status: DownstreamPostingStatus;
  downstream_reference_type: string | null;
  downstream_reference_id: string | null;
  notes: string | null;
  raw_file_endpoint: string;
  created_at: string;
  updated_at: string;
}

export interface OCRDocumentListResponse {
  items: OCRDocumentItem[];
  total: number;
  offset: number;
  limit: number;
}

export interface OCRExtractionField {
  id: string;
  field_name: string;
  extracted_value: string | null;
  normalized_value: string | null;
  corrected_value: string | null;
  effective_value: string | null;
  ocr_confidence: number | null;
  extraction_confidence: number | null;
  validation_status: FieldValidationStatus;
  validation_note: string | null;
}

export interface OCRExtractionLineItem {
  id: string;
  line_number: number;
  raw_line_text: string | null;
  extracted_product_name: string | null;
  extracted_quantity: number | null;
  extracted_unit_price: string | null;
  extracted_line_total: string | null;
  corrected_product_name: string | null;
  corrected_quantity: number | null;
  corrected_unit_price: string | null;
  corrected_line_total: string | null;
  effective_product_name: string | null;
  effective_quantity: number | null;
  effective_unit_price: string | null;
  effective_line_total: string | null;
  expiration_status: string;
  expiration_date: string | null;
  matched_product_id: string | null;
  product_match_status: string;
  ocr_confidence: number | null;
  arithmetic_consistent: boolean;
  validation_status: FieldValidationStatus;
  validation_note: string | null;
  is_deleted_by_user: boolean;
}

export interface OCRDuplicateMatch {
  id: string;
  document_id: string;
  matched_document_id: string;
  matched_original_filename: string | null;
  matched_document_status: string | null;
  similarity_score: number;
  match_reasons: string[];
  review_status: "suspected" | "confirmed_duplicate" | "confirmed_distinct";
  review_note: string | null;
  created_at: string;
}

export interface OCRStructuredExtractionResponse {
  document: OCRDocumentItem;
  extraction_id: string;
  attempt_number: number;
  ocr_provider: string;
  processing_status: string;
  overall_ocr_confidence: number | null;
  extracted_document_number: string | null;
  extracted_transaction_date: string | null;
  extracted_supplier_name: string | null;
  matched_supplier_id: string | null;
  supplier_match_status: string;
  extracted_grand_total: string | null;
  effective_document_number: string | null;
  effective_transaction_date: string | null;
  effective_supplier_name: string | null;
  effective_grand_total: string | null;
  computed_active_items_sum: string | null;
  arithmetic_valid: boolean;
  arithmetic_warnings: string[];
  fields: OCRExtractionField[];
  line_items: OCRExtractionLineItem[];
  duplicate_matches: OCRDuplicateMatch[];
}

export interface UpdateOCRFieldsRequest {
  document_type?: OCRDocumentType;
  document_number?: string | null;
  transaction_date?: string | null;
  supplier_name?: string | null;
  matched_supplier_id?: string | null;
  grand_total?: string | null;
  line_items?: Array<{
    line_item_id: string;
    product_name?: string | null;
    quantity?: number | null;
    unit_price?: string | null;
    line_total?: string | null;
    matched_product_id?: string | null;
    is_deleted?: boolean;
  }>;
  reason?: string;
}

export interface ApproveOCRDocumentRequest {
  document_type?: OCRDocumentType;
  post_to_downstream?: boolean;
  consignment_agreement_id?: string | null;
  confirm_duplicate_override?: boolean;
  approval_note?: string | null;
}

export interface OCRExtractionRawResponse {
  extraction_id: string;
  document_id: string;
  attempt_number: number;
  ocr_provider: string;
  ocr_model_version: string | null;
  processing_status: string;
  raw_extracted_text: string | null;
  raw_regions: Array<Record<string, unknown>>;
  preprocessing_metadata: Record<string, unknown> | null;
  overall_ocr_confidence: string | number | null;
  processing_duration_ms: number | null;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
}

export interface OCRRevisionHistoryItem {
  id: string;
  document_id: string;
  extraction_id: string | null;
  action: string;
  previous_status: string | null;
  new_status: string | null;
  changed_fields: Record<string, unknown> | null;
  reason: string | null;
  actor_id: string | null;
  created_at: string;
}

export interface OCRProcessingHistoryResponse {
  document_id: string;
  extractions: OCRExtractionRawResponse[];
  revisions: OCRRevisionHistoryItem[];
}

export interface ReviewDuplicateMatchRequest {
  decision: "confirmed_duplicate" | "confirmed_distinct";
  note?: string | null;
}
