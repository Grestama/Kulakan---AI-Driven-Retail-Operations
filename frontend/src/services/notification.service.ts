/**
 * Phase 12 Notification, Alert Settings & Audit Log API service
 * (/api/v1/notifications/*, /api/v1/settings/notification, /api/v1/audit-logs*).
 */

import { apiClient } from "@/lib/api/client";
import type {
  AlertEvaluationResultResponse,
  AuditLogListResponse,
  MarkAllReadResponse,
  NotificationItem,
  NotificationListResponse,
  NotificationSettingsResponse,
  UnreadNotificationCountResponse,
  UpdateNotificationSettingsRequest,
} from "@/types/notification";

export const notificationService = {
  async listNotifications(params?: {
    notification_type?: string;
    severity?: string;
    is_read?: boolean;
    is_resolved?: boolean;
    offset?: number;
    limit?: number;
  }): Promise<NotificationListResponse> {
    const queryParams = params
      ? {
          type: params.notification_type,
          severity: params.severity,
          is_read: params.is_read,
          is_resolved: params.is_resolved,
          offset: params.offset,
          limit: params.limit,
        }
      : undefined;
    return apiClient.get<NotificationListResponse>("/notifications", { params: queryParams });
  },

  async getUnreadCount(): Promise<UnreadNotificationCountResponse> {
    return apiClient.get<UnreadNotificationCountResponse>("/notifications/unread-count");
  },

  async markAsRead(notificationId: string): Promise<NotificationItem> {
    return apiClient.patch<NotificationItem>(`/notifications/${notificationId}/read`);
  },

  async markAllAsRead(): Promise<MarkAllReadResponse> {
    return apiClient.patch<MarkAllReadResponse>("/notifications/read-all");
  },

  async resolveNotification(notificationId: string, reason: string): Promise<NotificationItem> {
    return apiClient.patch<NotificationItem>(`/notifications/${notificationId}/resolve`, {
      reason,
    });
  },

  async evaluateAlerts(asOfDate?: string): Promise<AlertEvaluationResultResponse> {
    return apiClient.post<AlertEvaluationResultResponse>(
      "/notifications/evaluate",
      asOfDate ? { as_of_date: asOfDate } : {},
    );
  },

  async getNotificationSettings(): Promise<NotificationSettingsResponse> {
    return apiClient.get<NotificationSettingsResponse>("/settings/notification");
  },

  async updateNotificationSettings(
    payload: UpdateNotificationSettingsRequest,
  ): Promise<NotificationSettingsResponse> {
    return apiClient.put<NotificationSettingsResponse>("/settings/notification", payload);
  },

  async listAuditLogs(params?: {
    actor_id?: string;
    action?: string;
    entity_type?: string;
    actor_role?: string;
    period_start?: string;
    period_end?: string;
    offset?: number;
    limit?: number;
  }): Promise<AuditLogListResponse> {
    return apiClient.get<AuditLogListResponse>("/audit-logs", { params });
  },
};
