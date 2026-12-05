/**
 * Phase 12 Notification, Alert Settings, and Activity Audit TypeScript contracts.
 * Strictly aligned with backend/app/modules/notifications/schemas.py and
 * backend/app/modules/audit/schemas.py.
 */

export type NotificationType =
  | "expiry_warning"
  | "low_stock"
  | "reconciliation_review"
  | "report_approval_required"
  | "transaction_status";

export type NotificationSeverity = "info" | "warning" | "critical";

export type NotificationChannel = "in_app";

export interface NotificationItem {
  id: string;
  store_id: string;
  recipient_user_id: string;
  recipient_role: string;
  notification_type: NotificationType;
  severity: NotificationSeverity;
  title: string;
  message: string;
  related_entity_type: string | null;
  related_entity_id: string | null;
  deduplication_key: string;
  channel: NotificationChannel;
  metadata: Record<string, unknown>;
  is_read: boolean;
  read_at: string | null;
  is_resolved: boolean;
  resolved_at: string | null;
  resolved_by: string | null;
  resolution_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface NotificationListResponse {
  items: NotificationItem[];
  total: number;
  unread_count: number;
  offset: number;
  limit: number;
}

export interface UnreadNotificationCountResponse {
  unread_count: number;
  unresolved_count: number;
  by_type: Record<string, number>;
  by_severity: Record<string, number>;
}

export interface MarkAllReadResponse {
  marked_read_count: number;
  unread_count: number;
}

export interface NotificationPreferences {
  in_app_enabled: boolean;
  expiry_alerts_enabled: boolean;
  low_stock_alerts_enabled: boolean;
  reconciliation_alerts_enabled: boolean;
  transaction_alerts_enabled: boolean;
}

export interface NotificationSettingsResponse {
  store_id: string;
  timezone: string;
  expiry_warning_days: number;
  default_min_stock_threshold: number | null;
  is_default_min_stock_configured: boolean;
  supported_channels: string[];
  preferences: NotificationPreferences;
  updated_at: string;
}

export interface UpdateNotificationSettingsRequest {
  expiry_warning_days?: number | null;
  timezone?: string | null;
  default_min_stock_threshold?: number | null;
  preferences?: NotificationPreferences | null;
}

export interface AlertEvaluationResultResponse {
  store_id: string;
  evaluated_at: string;
  as_of_date: string;
  created_count: number;
  deduplicated_existing_count: number;
  auto_resolved_count: number;
  expiry_alerts_active: number;
  low_stock_alerts_active: number;
  reconciliation_alerts_active: number;
  unconfigured_min_stock_products_count: number;
}

export interface AuditLogItem {
  id: string;
  store_id: string | null;
  actor_id: string | null;
  actor_role: string | null;
  action: string;
  entity_type: string;
  entity_id: string;
  previous_value: Record<string, unknown> | null;
  new_value: Record<string, unknown> | null;
  metadata: Record<string, unknown> | null;
  correlation_id: string | null;
  created_at: string;
}

export interface AuditLogListResponse {
  items: AuditLogItem[];
  total: number;
  offset: number;
  limit: number;
}
