/**
 * Phase 2 System Capabilities & Module Readiness TypeScript contracts.
 * Mirrors backend/app/api/v1/endpoints/system.py.
 */

export type CapabilityStatus = "live" | "simulated" | "inactive" | "not_configured";

export interface ModuleCapabilityItem {
  status: CapabilityStatus;
  label: string;
  detail: string;
  is_optional: boolean;
}

export interface OCRCapabilityInfo extends ModuleCapabilityItem {
  ai_inference_enabled: boolean;
  provider: string;
  provider_configured: boolean;
  live_field_dataset_verified: boolean;
}

export interface VoiceCapabilityInfo extends ModuleCapabilityItem {
  provider: string;
  nlu_provider: string;
  regional_languages_supported: string[];
  live_audio_verified: boolean;
}

export interface WhatsAppCapabilityInfo extends ModuleCapabilityItem {
  mode: string;
  demo_mode_enabled: boolean;
  cloud_api_configured: boolean;
}

export interface QRISCapabilityInfo extends ModuleCapabilityItem {
  provider: string;
  server_webhook_verification_configured: boolean;
  verification_method: "server_webhook_sha512";
}

export interface GoogleAuthCapabilityInfo extends ModuleCapabilityItem {
  configured: boolean;
}

export interface StorageCapabilityInfo {
  provider: string;
  private_access_enforced: boolean;
}

export interface SystemCapabilitiesResponse {
  product_focus: "nota_pintar";
  environment: string;
  ocr: OCRCapabilityInfo;
  voice_ai: VoiceCapabilityInfo;
  whatsapp: WhatsAppCapabilityInfo;
  qris_payment: QRISCapabilityInfo;
  google_auth: GoogleAuthCapabilityInfo;
  storage: StorageCapabilityInfo;
}
