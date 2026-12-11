/**
 * Phase 15 TypeScript contracts for Supplier Activation QR Invitations,
 * Consignment Shipments (Batch Delivery QR), Physical Acceptance, and Dual-Mode WhatsApp Bot.
 */

export type ActivationStatus = "pending" | "used" | "revoked" | "expired";

export interface CreateActivationInvitationRequest {
  invited_email?: string | null;
  invited_whatsapp_phone?: string | null;
  expires_in_hours?: number;
  notes?: string | null;
}

export interface ActivationInvitationItem {
  id: string;
  supplier_id: string;
  store_id: string;
  status: ActivationStatus;
  token_preview: string;
  invited_email: string | null;
  invited_whatsapp_e164: string | null;
  expires_at: string;
  used_at: string | null;
  revoked_at: string | null;
  revoke_reason: string | null;
  created_at: string;
  notes: string | null;
  activation_payload?: string | null;
  activation_url?: string | null;
  svg_image?: string | null;
  png_data_uri?: string | null;
}

export interface ActivationInvitationListResponse {
  supplier_id: string;
  items: ActivationInvitationItem[];
  total: number;
}

export interface PublicActivationResolveResponse {
  valid: boolean;
  status: string;
  store_name: string;
  supplier_name: string;
  supplier_code: string;
  requires_email_match: boolean;
  requires_owner_approval: boolean;
  expires_at: string;
  message: string;
}

export interface VerifySupplierWhatsAppResponse {
  supplier_id: string;
  store_id: string;
  whatsapp_phone_e164: string | null;
  whatsapp_phone_verified: boolean;
  whatsapp_verified_at: string | null;
}

export type ShipmentStatus =
  | "draft"
  | "awaiting_receipt"
  | "received_full"
  | "received_partial"
  | "pending_inspection"
  | "rejected"
  | "cancelled";

export type ShipmentSourceChannel = "whatsapp" | "whatsapp_demo" | "manual";
export type ShipmentExpirationStatus = "known" | "unknown_needs_inspection" | "no_expiry";
export type ShipmentItemInspectionStatus =
  | "pending"
  | "accepted"
  | "partial"
  | "substituted"
  | "rejected"
  | "pending_inspection";

export interface ShipmentItemRecord {
  id: string;
  shipment_id: string;
  line_number: number;
  declared_product_id: string | null;
  declared_product_name: string;
  declared_quantity: number;
  declared_unit: string;
  received_product_id: string | null;
  received_product_name_snapshot: string | null;
  accepted_quantity: number;
  damaged_quantity: number;
  rejected_quantity: number;
  expiration_date: string | null;
  expiration_status: ShipmentExpirationStatus;
  inspection_status: ShipmentItemInspectionStatus;
  notes: string | null;
  consignment_receipt_item_id: string | null;
}

export interface ShipmentRevisionRecord {
  id: string;
  actor_type: string;
  event_type: string;
  previous_status: string | null;
  new_status: string;
  changes_json: Record<string, unknown>;
  reason: string | null;
  created_at: string;
}

export interface ShipmentRecord {
  id: string;
  store_id: string;
  supplier_id: string;
  supplier_name: string;
  supplier_code: string;
  agreement_id: string | null;
  shipment_number: string;
  batch_qr_code: string;
  batch_qr_payload: string;
  tracking_url: string;
  batch_qr_svg?: string | null;
  batch_qr_png_data_uri?: string | null;
  source_channel: ShipmentSourceChannel;
  is_demo: boolean;
  status: ShipmentStatus;
  whatsapp_sender_e164: string | null;
  confirmed_by_supplier_at: string | null;
  received_receipt_id: string | null;
  accepted_by_user_id: string | null;
  accepted_at: string | null;
  rejected_reason: string | null;
  notes: string | null;
  demo_inventory_preview_json?: Record<string, unknown> | null;
  items: ShipmentItemRecord[];
  revisions: ShipmentRevisionRecord[];
  created_at: string;
  updated_at: string;
}

export interface ShipmentListResponse {
  items: ShipmentRecord[];
  total: number;
  offset: number;
  limit: number;
}

export interface AcceptShipmentItemInput {
  shipment_item_id: string;
  accepted_quantity: number;
  damaged_quantity?: number;
  rejected_quantity?: number;
  received_product_id?: string | null;
  expiration_status: ShipmentExpirationStatus;
  expiration_date?: string | null;
  notes?: string | null;
}

export interface AcceptShipmentRequest {
  agreement_id?: string | null;
  received_at?: string | null;
  items: AcceptShipmentItemInput[];
  notes?: string | null;
}

export interface WhatsAppConfigResponse {
  mode: "demo" | "production";
  demo_mode_enabled: boolean;
  production_webhook_configured: boolean;
  webhook_callback_path: string;
}

export interface WhatsAppMessageLogItem {
  id: string;
  direction: "inbound" | "outbound";
  sender_phone_e164: string;
  message_text: string;
  channel_mode: "demo" | "production";
  signature_verified: boolean;
  processing_status: string;
  shipment_id: string | null;
  created_at: string;
}

export interface DemoSimulationResponse {
  session_state: string;
  is_demo: boolean;
  supplier_id: string;
  supplier_name: string;
  sender_phone_e164: string;
  reply_text: string;
  draft_items: Array<{
    product_id: string;
    product_name: string;
    quantity: number;
    unit: string;
  }>;
  shipment: ShipmentRecord | null;
  messages: WhatsAppMessageLogItem[];
}
