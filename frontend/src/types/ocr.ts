/**
 * Vision OCR Document Processing, Verification & Duplicate Detection TypeScript contracts
 * (FR-019..FR-023 + Phase 3 Smart Receipt Enhancements). Strictly aligned with backend/app/modules/ocr/schemas.py.
 */

import type { ExpirationStatus } from "@/types/inventory";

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
  | "missing"
  | "ambiguous"
  | "mismatch"
  | "user_corrected"
  | "user_verified";

export type ConfidenceGranularity = "character" | "word" | "line" | "block" | "none";
export type ConfidenceLevel = "high" | "medium" | "low" | "missing";
export type HITLReviewStatus =
  | "unreviewed"
  | "needs_review"
  | "low_confidence"
  | "missing"
  | "user_corrected"
  | "approved";

export type OCRFailureCategory =
  | "blurry_image"
  | "cropped_receipt"
  | "incorrect_character_recognition"
  | "numeric_recognition_error"
  | "table_structure_parsing_error"
  | "item_mapping_error"
  | "missing_information"
  | "invalid_extraction"
  | "provider_failure";

export interface OCRConfidenceAxis {
  raw_provider_score: number | null;
  granularity: ConfidenceGranularity;
  provider_supplied: boolean;
  note: string | null;
}

export interface ExtractionQualityAxis {
  heuristic_score: number | null;
  status: "strong" | "partial" | "ambiguous" | "unreadable" | "missing";
  basis: "rule_based_heuristic" | "user_manual_entry";
  is_model_probability: false;
  note: string | null;
}

export interface BusinessValidationAxis {
  status: "passed" | "warning" | "failed" | "pending_mapping" | "not_applicable";
  rule_codes: string[];
  messages: string[];
}

export interface BusinessRuleFinding {
  rule_code: string;
  severity: "info" | "warning" | "error";
  scope: "document" | "header" | "line_item";
  field_name: string;
  line_item_id: string | null;
  message: string;
}

export interface FieldReviewClassification {
  confidence_level: ConfidenceLevel;
  hitl_status: HITLReviewStatus;
  requires_review: boolean;
  priority: "critical" | "high" | "normal" | "none";
  reason: string;
}

export interface ThreeAxisFieldAssessment {
  field_name: string;
  label: string;
  effective_value: string | null;
  raw_ocr_value: string | null;
  is_corrected: boolean;
  ocr_confidence: OCRConfidenceAxis;
  extraction_quality: ExtractionQualityAxis;
  business_validation: BusinessValidationAxis;
  review: FieldReviewClassification;
}

export interface ConfidencePolicyMetadata {
  thresholds_calibrated: boolean;
  calibration_note: string;
  provider_confidence_available: boolean;
  provider_confidence_granularity: ConfidenceGranularity;
  field_thresholds: Record<string, { high: number; medium: number }>;
}

export interface DocumentReviewSummary {
  total_fields_evaluated: number;
  high_confidence_count: number;
  medium_confidence_count: number;
  low_confidence_count: number;
  missing_count: number;
  user_corrected_count: number;
  approved_count: number;
  unreviewed_count: number;
  business_rule_warning_count: number;
  business_rule_failed_count: number;
  fields_requiring_review_count: number;
  items_requiring_review_count: number;
  blocking_rules_present: boolean;
}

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
  extracted_unit?: string | null;
  extracted_unit_price: string | null;
  extracted_line_total: string | null;
  corrected_product_name: string | null;
  corrected_quantity: number | null;
  corrected_unit?: string | null;
  corrected_unit_price: string | null;
  corrected_line_total: string | null;
  effective_product_name: string | null;
  effective_quantity: number | null;
  effective_unit?: string | null;
  effective_unit_price: string | null;
  effective_line_total: string | null;
  extracted_expiry_date?: string | null;
  expiry_source?: "none" | "ocr_explicit" | "manual";
  entry_source?: "ocr" | "ocr_corrected" | "manual";
  expiration_status: ExpirationStatus | string | null;
  expiration_date: string | null;
  matched_product_id: string | null;
  catalog_product_unit?: string | null;
  product_match_status: string;
  product_match_candidates?: Array<{
    product_id: string;
    product_name: string;
    category?: string;
    unit?: string;
    similarity_score?: number;
  }>;
  ocr_confidence: number | null;
  confidence_granularity?: ConfidenceGranularity;
  extraction_confidence?: number | null;
  arithmetic_consistent: boolean | null;
  validation_status: FieldValidationStatus;
  validation_note: string | null;
  field_assessments?: Record<string, ThreeAxisFieldAssessment>;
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

export type DeterministicReceiptStatus =
  | "valid"
  | "needs_review"
  | "missing_information"
  | "potential_duplicate";

export interface DeterministicValidationIssue {
  rule_code: string;
  status: DeterministicReceiptStatus;
  severity: "warning" | "blocking" | "info";
  field_path: string;
  line_number: number | null;
  explanation: string;
}

export interface DeterministicReceiptValidationResponse {
  document_id: string;
  overall_status: DeterministicReceiptStatus;
  can_approve_to_inventory: boolean;
  issue_count: number;
  blocking_count: number;
  issues: DeterministicValidationIssue[];
  rule_engine_note: string;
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
  extracted_discount_amount?: string | null;
  extracted_tax_amount?: string | null;
  extracted_additional_fee?: string | null;
  extracted_store_info?: string | null;
  extracted_notes?: string | null;
  effective_document_number: string | null;
  effective_transaction_date: string | null;
  effective_supplier_name: string | null;
  effective_grand_total: string | null;
  effective_discount_amount?: string | null;
  effective_tax_amount?: string | null;
  effective_additional_fee?: string | null;
  effective_store_info?: string | null;
  effective_notes?: string | null;
  computed_active_items_sum: string | null;
  expected_net_total?: string | null;
  arithmetic_valid: boolean | null;
  arithmetic_warnings: string[];
  thresholds_calibrated?: boolean;
  confidence_granularity?: ConfidenceGranularity;
  confidence_available?: boolean;
  confidence_policy?: ConfidencePolicyMetadata | null;
  review_summary?: DocumentReviewSummary | null;
  deterministic_validation?: DeterministicReceiptValidationResponse | null;
  idempotent_replay?: boolean;
  header_assessments?: Record<string, ThreeAxisFieldAssessment>;
  business_rule_findings?: BusinessRuleFinding[];
  fields: OCRExtractionField[];
  line_items: OCRExtractionLineItem[];
  duplicate_matches: OCRDuplicateMatch[];
}

export interface UpdateOCRLineItemInput {
  line_item_id?: string | null;
  product_name?: string | null;
  quantity?: number | null;
  unit?: string | null;
  unit_price?: string | null;
  line_total?: string | null;
  matched_product_id?: string | null;
  clear_matched_product?: boolean;
  expiration_status?: ExpirationStatus | null;
  expiration_date?: string | null;
  delete?: boolean;
  failure_category?: OCRFailureCategory | null;
  note?: string | null;
}

export interface UpdateOCRFieldsRequest {
  document_type?: OCRDocumentType;
  document_number?: string | null;
  transaction_date?: string | null;
  supplier_name?: string | null;
  matched_supplier_id?: string | null;
  clear_matched_supplier?: boolean;
  grand_total?: string | null;
  discount_amount?: string | null;
  tax_amount?: string | null;
  additional_fee_amount?: string | null;
  store_info?: string | null;
  receipt_notes?: string | null;
  line_items?: UpdateOCRLineItemInput[];
  failure_category?: OCRFailureCategory | null;
  reason?: string;
}

export interface ApproveOCRDocumentRequest {
  document_type?: OCRDocumentType;
  post_to_downstream?: boolean;
  create_purchase_record?: boolean;
  consignment_agreement_id?: string | null;
  confirm_duplicate_override?: boolean;
  approval_note?: string | null;
  idempotency_key?: string | null;
  idempotent_replay_if_approved?: boolean;
  save_confirmed_aliases?: boolean;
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

export interface OCRFieldCorrectionItem {
  id: string;
  store_id: string;
  document_id: string;
  extraction_id: string;
  line_item_id: string | null;
  field_name: string;
  original_ocr_value: string | null;
  previous_value: string | null;
  corrected_value: string | null;
  validation_status: FieldValidationStatus;
  failure_category: OCRFailureCategory | null;
  ocr_confidence_at_edit: string | number | null;
  reason: string | null;
  training_consent_status: string;
  corrected_by: string | null;
  created_at: string;
}

export interface OCRFieldCorrectionListResponse {
  document_id: string;
  corrections: OCRFieldCorrectionItem[];
}

export interface OCRFailureSummaryItem {
  category: OCRFailureCategory;
  label: string;
  count: number;
}

export interface OCRFieldCorrectionStat {
  field_name: string;
  correction_count: number;
}

export interface OCRQualityAnalyticsResponse {
  store_id: string;
  total_documents: number;
  status_breakdown: Record<string, number>;
  approved_count: number;
  rejected_count: number;
  failed_count: number;
  manual_entry_count: number;
  manual_entry_rate: number;
  total_field_corrections: number;
  top_corrected_fields: OCRFieldCorrectionStat[];
  failure_taxonomy: OCRFailureSummaryItem[];
  average_review_seconds: number | null;
  thresholds_calibrated: boolean;
  privacy_retraining_notice: string;
}
