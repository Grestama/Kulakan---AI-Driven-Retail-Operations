/**
 * Phase 8 Compliant WhatsApp Business Operational Channel API service (/api/v1/whatsapp/ops/*).
 */

import { apiClient } from "@/lib/api/client";
import type {
  BuildSupplierWhatsAppLinkResponse,
  InitiateWhatsAppLinkResponse,
  OperationalCommandResponse,
  SupplierWhatsAppTemplateKey,
  SupplierWhatsAppTemplatesResponse,
  WhatsAppCompliancePolicyResponse,
  WhatsAppUsageSummaryResponse,
  WhatsAppUserLinkItem,
  WhatsAppUserLinkListResponse,
} from "@/types/whatsappOps";

export const whatsappOpsService = {
  async getPolicy(): Promise<WhatsAppCompliancePolicyResponse> {
    return apiClient.get<WhatsAppCompliancePolicyResponse>("/whatsapp/ops/policy");
  },

  async listLinks(): Promise<WhatsAppUserLinkListResponse> {
    return apiClient.get<WhatsAppUserLinkListResponse>("/whatsapp/ops/links");
  },

  async initiateLink(payload: {
    phone_number: string;
    opt_in_notifications?: boolean;
  }): Promise<InitiateWhatsAppLinkResponse> {
    return apiClient.post<InitiateWhatsAppLinkResponse>("/whatsapp/ops/links", payload);
  },

  async verifyLink(payload: {
    link_id: string;
    verification_code: string;
  }): Promise<WhatsAppUserLinkItem> {
    return apiClient.post<WhatsAppUserLinkItem>("/whatsapp/ops/links/verify", payload);
  },

  async unlink(linkId: string): Promise<WhatsAppUserLinkItem> {
    return apiClient.delete<WhatsAppUserLinkItem>(`/whatsapp/ops/links/${linkId}`);
  },

  async simulateCommand(messageText: string): Promise<OperationalCommandResponse> {
    return apiClient.post<OperationalCommandResponse>("/whatsapp/ops/simulate-command", {
      message_text: messageText,
    });
  },

  async getUsageSummary(): Promise<WhatsAppUsageSummaryResponse> {
    return apiClient.get<WhatsAppUsageSummaryResponse>("/whatsapp/ops/usage");
  },

  async getSupplierTemplates(): Promise<SupplierWhatsAppTemplatesResponse> {
    return apiClient.get<SupplierWhatsAppTemplatesResponse>("/whatsapp/ops/supplier-templates");
  },

  async updateSupplierTemplates(
    templates: Array<{ key: SupplierWhatsAppTemplateKey; body: string }>,
  ): Promise<SupplierWhatsAppTemplatesResponse> {
    return apiClient.put<SupplierWhatsAppTemplatesResponse>("/whatsapp/ops/supplier-templates", {
      templates,
    });
  },

  async resetSupplierTemplates(
    key?: SupplierWhatsAppTemplateKey,
  ): Promise<SupplierWhatsAppTemplatesResponse> {
    return apiClient.post<SupplierWhatsAppTemplatesResponse>(
      "/whatsapp/ops/supplier-templates/reset",
      key ? { key } : {},
    );
  },

  async buildSupplierWhatsAppLink(payload: {
    supplier_id: string;
    template_key?: SupplierWhatsAppTemplateKey;
    detail?: string | null;
    link?: string | null;
    message_override?: string | null;
  }): Promise<BuildSupplierWhatsAppLinkResponse> {
    return apiClient.post<BuildSupplierWhatsAppLinkResponse>(
      "/whatsapp/ops/supplier-link",
      payload,
    );
  },
};
