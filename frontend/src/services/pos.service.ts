/**
 * Voice AI, POS Cart, Checkout, Receipt & Midtrans Dynamic QRIS Payment services
 * (/api/v1/voice/*, /api/v1/pos/*, /api/v1/payments/*).
 */

import { apiClient } from "@/lib/api/client";
import type {
  CartValidationResponse,
  CashPaymentResponse,
  CreateCashPaymentRequest,
  PaymentRecord,
  PosReceiptResponse,
  SaleListResponse,
  SaleRecord,
  SaleStatus,
  VoiceCapabilitiesResponse,
  VoiceProcessResponse,
} from "@/types/pos";
import type { POSPaymentCapabilitiesResponse } from "@/types/paymentConfig";

export const voiceService = {
  async getCapabilities(): Promise<VoiceCapabilitiesResponse> {
    return apiClient.get<VoiceCapabilitiesResponse>("/voice/capabilities");
  },

  async processAudio(audioBlob: Blob, filename: string, language = "id"): Promise<VoiceProcessResponse> {
    const formData = new FormData();
    formData.append("audio", audioBlob, filename);
    formData.append("language", language);
    return apiClient.post<VoiceProcessResponse>("/voice/process", formData, {
      timeoutMs: 30000,
    });
  },
};

export const posService = {
  async createCart(items: Array<{ product_id: string; quantity: number }>, notes?: string): Promise<SaleRecord> {
    return apiClient.post<SaleRecord>("/pos/carts", {
      items,
      notes: notes || undefined,
    });
  },

  async createCartFromVoice(payload: {
    voice_status?: string;
    intent?: string;
    transcript?: string;
    allow_partial_valid?: boolean;
    items: Array<{
      product_mention: string;
      match_status: string;
      matched_product_id?: string | null;
      resolved_product_id?: string | null;
      quantity?: number | null;
      quantity_status?: string;
      ready_for_cart_draft?: boolean;
    }>;
  }): Promise<SaleRecord> {
    return apiClient.post<SaleRecord>("/pos/carts/from-voice", payload);
  },

  async getCart(cartId: string): Promise<SaleRecord> {
    return apiClient.get<SaleRecord>(`/pos/carts/${cartId}`);
  },

  async addCartItem(
    cartId: string,
    productId: string,
    quantity: number,
    itemSource: "manual" | "voice" = "manual",
  ): Promise<SaleRecord> {
    return apiClient.post<SaleRecord>(`/pos/carts/${cartId}/items`, {
      product_id: productId,
      quantity,
      item_source: itemSource,
    });
  },

  async updateCartItem(cartId: string, itemId: string, quantity: number): Promise<SaleRecord> {
    return apiClient.patch<SaleRecord>(`/pos/carts/${cartId}/items/${itemId}`, { quantity });
  },

  async removeCartItem(cartId: string, itemId: string): Promise<SaleRecord> {
    return apiClient.delete<SaleRecord>(`/pos/carts/${cartId}/items/${itemId}`);
  },

  async clearCart(cartId: string): Promise<SaleRecord> {
    return apiClient.post<SaleRecord>(`/pos/carts/${cartId}/clear`);
  },

  async prepareCheckout(cartId: string): Promise<CartValidationResponse> {
    return apiClient.post<CartValidationResponse>(`/pos/carts/${cartId}/prepare-checkout`);
  },

  async confirmCheckout(
    cartId: string,
    payload: {
      idempotency_key: string;
      expected_grand_total?: string;
      accept_price_changes?: boolean;
      notes?: string;
    },
  ): Promise<SaleRecord> {
    return apiClient.post<SaleRecord>(`/pos/carts/${cartId}/confirm`, payload);
  },

  async listSales(params?: {
    status?: SaleStatus;
    offset?: number;
    limit?: number;
  }): Promise<SaleListResponse> {
    return apiClient.get<SaleListResponse>("/pos/sales", { params });
  },

  async getSale(saleId: string): Promise<SaleRecord> {
    return apiClient.get<SaleRecord>(`/pos/sales/${saleId}`);
  },

  async cancelSale(saleId: string, reason: string): Promise<SaleRecord> {
    return apiClient.post<SaleRecord>(`/pos/sales/${saleId}/cancel`, { reason });
  },

  async getReceiptPreview(saleId: string): Promise<PosReceiptResponse> {
    return apiClient.get<PosReceiptResponse>(`/pos/sales/${saleId}/receipt/preview`);
  },

  async getFinalReceipt(saleId: string): Promise<PosReceiptResponse> {
    return apiClient.get<PosReceiptResponse>(`/pos/sales/${saleId}/receipt/final`);
  },
};

export const paymentService = {
  async getCapabilities(): Promise<POSPaymentCapabilitiesResponse> {
    return apiClient.get<POSPaymentCapabilitiesResponse>("/payments/capabilities");
  },

  async createQRISPayment(saleId: string, idempotencyKey: string): Promise<PaymentRecord> {
    return apiClient.post<PaymentRecord>("/payments/qris", {
      sale_id: saleId,
      idempotency_key: idempotencyKey,
    });
  },

  async recordCashPayment(payload: CreateCashPaymentRequest): Promise<CashPaymentResponse> {
    return apiClient.post<CashPaymentResponse>("/payments/cash", payload);
  },

  async getPaymentBySale(saleId: string): Promise<PaymentRecord> {
    return apiClient.get<PaymentRecord>(`/payments/by-sale/${saleId}`);
  },

  async checkPaymentStatus(paymentId: string): Promise<PaymentRecord> {
    return apiClient.post<PaymentRecord>(`/payments/${paymentId}/status/check`);
  },

  async reconcilePayment(paymentId: string): Promise<PaymentRecord> {
    return apiClient.post<PaymentRecord>(`/payments/${paymentId}/reconcile`);
  },

  async cancelPayment(paymentId: string, reason: string): Promise<PaymentRecord> {
    return apiClient.post<PaymentRecord>(`/payments/${paymentId}/cancel`, { reason });
  },
};
