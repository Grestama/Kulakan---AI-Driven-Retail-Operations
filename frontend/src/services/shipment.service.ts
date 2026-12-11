/**
 * Consignment Shipments, Batch QR Intake, and Dual-Mode WhatsApp Chatbot API client.
 */

import { apiClient } from "@/lib/api/client";
import type {
  AcceptShipmentRequest,
  DemoSimulationResponse,
  ShipmentListResponse,
  ShipmentRecord,
  ShipmentStatus,
  WhatsAppConfigResponse,
} from "@/types/shipment";

export const shipmentService = {
  async listShipments(params?: {
    status?: ShipmentStatus;
    include_demo?: boolean;
    offset?: number;
    limit?: number;
  }): Promise<ShipmentListResponse> {
    return apiClient.get<ShipmentListResponse>("/consignment/shipments", { params });
  },

  async createManualShipment(payload: {
    supplier_id: string;
    agreement_id?: string | null;
    items: Array<{
      product_id?: string | null;
      product_name: string;
      quantity: number;
      unit: string;
    }>;
    notes?: string | null;
  }): Promise<ShipmentRecord> {
    return apiClient.post<ShipmentRecord>("/consignment/shipments", payload);
  },

  async getShipment(shipmentId: string): Promise<ShipmentRecord> {
    return apiClient.get<ShipmentRecord>(`/consignment/shipments/${shipmentId}`);
  },

  async scanBatchQR(payload: string): Promise<ShipmentRecord> {
    return apiClient.post<ShipmentRecord>("/consignment/shipments/scan", { payload });
  },

  async acceptShipment(
    shipmentId: string,
    payload: AcceptShipmentRequest,
  ): Promise<ShipmentRecord> {
    return apiClient.post<ShipmentRecord>(`/consignment/shipments/${shipmentId}/accept`, payload);
  },

  async rejectShipment(shipmentId: string, reason: string): Promise<ShipmentRecord> {
    return apiClient.post<ShipmentRecord>(`/consignment/shipments/${shipmentId}/reject`, {
      reason,
    });
  },
};

export const whatsappService = {
  async getConfig(): Promise<WhatsAppConfigResponse> {
    return apiClient.get<WhatsAppConfigResponse>("/whatsapp/config");
  },

  async getDemoHistory(supplierId: string): Promise<DemoSimulationResponse> {
    return apiClient.get<DemoSimulationResponse>("/whatsapp/demo/history", {
      params: { supplier_id: supplierId },
    });
  },

  async simulateDemoMessage(payload: {
    supplier_id: string;
    message_text: string;
    sender_phone?: string;
  }): Promise<DemoSimulationResponse> {
    return apiClient.post<DemoSimulationResponse>("/whatsapp/demo/simulate", payload);
  },

  async resetDemoSession(supplierId: string): Promise<DemoSimulationResponse> {
    return apiClient.post<DemoSimulationResponse>("/whatsapp/demo/reset", {
      supplier_id: supplierId,
    });
  },
};
