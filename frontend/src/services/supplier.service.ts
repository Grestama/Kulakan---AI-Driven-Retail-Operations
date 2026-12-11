/**
 * Supplier, Supplier QR, Product Mapping & Consignment API service
 * (/api/v1/suppliers/*, /api/v1/consignment/*).
 */

import { apiClient } from "@/lib/api/client";
import type {
  AgreementItem,
  AgreementListResponse,
  AgreementStatus,
  ConsignmentReceipt,
  ConsignmentReceiptListResponse,
  CooperationStatus,
  CreateAgreementRequest,
  CreateConsignmentReceiptRequest,
  CreateSupplierRequest,
  JoinUmkmPartnerResponse,
  LinkSupplierAccountRequest,
  PublicSupplierQRIdentityResponse,
  ReceiptStatus,
  ScanSupplierQRResponse,
  StorePartnerTokenResponse,
  SupplierAccountLinkResponse,
  SupplierItem,
  SupplierListResponse,
  SupplierPartnerListResponse,
  SupplierPortalOverviewResponse,
  SupplierPortalPeriodPreset,
  SupplierPortalProductDetailResponse,
  SupplierProductItem,
  SupplierProductListResponse,
  SupplierQRResponse,
  SwitchUmkmPartnerResponse,
  UpdateSupplierRequest,
  VerifyMySupplierQRResponse,
} from "@/types/supplier";
import type {
  ActivationInvitationItem,
  ActivationInvitationListResponse,
  CreateActivationInvitationRequest,
  PublicActivationResolveResponse,
  ShipmentListResponse,
  ShipmentRecord,
  VerifySupplierWhatsAppResponse,
} from "@/types/shipment";

export const supplierService = {
  async listSuppliers(params?: {
    search?: string;
    cooperation_status?: CooperationStatus;
    offset?: number;
    limit?: number;
  }): Promise<SupplierListResponse> {
    return apiClient.get<SupplierListResponse>("/suppliers", { params });
  },

  async getMySupplierProfile(): Promise<SupplierItem> {
    return apiClient.get<SupplierItem>("/suppliers/me");
  },

  async getMyPortalOverview(params?: {
    period?: SupplierPortalPeriodPreset;
    start_date?: string;
    end_date?: string;
  }): Promise<SupplierPortalOverviewResponse> {
    return apiClient.get<SupplierPortalOverviewResponse>("/suppliers/me/portal", { params });
  },

  async getMyProductDetail(
    productId: string,
    params?: {
      period?: SupplierPortalPeriodPreset;
      start_date?: string;
      end_date?: string;
    },
  ): Promise<SupplierPortalProductDetailResponse> {
    return apiClient.get<SupplierPortalProductDetailResponse>(
      `/suppliers/me/products/${productId}`,
      { params },
    );
  },

  async resolvePublicSupplierQRIdentity(
    payload: string,
  ): Promise<PublicSupplierQRIdentityResponse> {
    return apiClient.post<PublicSupplierQRIdentityResponse>(
      "/suppliers/qr/resolve-identity",
      { payload },
      { auth: false, retryOnUnauthorized: false },
    );
  },

  async verifyMySupplierQR(payload: string): Promise<VerifyMySupplierQRResponse> {
    return apiClient.post<VerifyMySupplierQRResponse>("/suppliers/me/verify-qr", { payload });
  },

  async getSupplier(supplierId: string): Promise<SupplierItem> {
    return apiClient.get<SupplierItem>(`/suppliers/${supplierId}`);
  },

  async createSupplier(payload: CreateSupplierRequest): Promise<SupplierItem> {
    return apiClient.post<SupplierItem>("/suppliers", payload);
  },

  async updateSupplier(supplierId: string, payload: UpdateSupplierRequest): Promise<SupplierItem> {
    return apiClient.patch<SupplierItem>(`/suppliers/${supplierId}`, payload);
  },

  async deactivateSupplier(supplierId: string): Promise<SupplierItem> {
    return apiClient.post<SupplierItem>(`/suppliers/${supplierId}/deactivate`);
  },

  async listSupplierProducts(supplierId: string): Promise<SupplierProductListResponse> {
    return apiClient.get<SupplierProductListResponse>(`/suppliers/${supplierId}/products`);
  },

  async addSupplierProduct(
    supplierId: string,
    productId: string,
    notes?: string,
  ): Promise<SupplierProductItem> {
    return apiClient.post<SupplierProductItem>(`/suppliers/${supplierId}/products`, {
      product_id: productId,
      notes: notes || undefined,
    });
  },

  async removeSupplierProduct(supplierId: string, productId: string): Promise<void> {
    await apiClient.post(`/suppliers/${supplierId}/products/${productId}/deactivate`);
  },

  async getSupplierQR(supplierId: string): Promise<SupplierQRResponse> {
    return apiClient.get<SupplierQRResponse>(`/suppliers/${supplierId}/qr`);
  },

  async generateSupplierQR(
    supplierId: string,
    forceRegenerate = false,
  ): Promise<SupplierQRResponse> {
    return apiClient.post<SupplierQRResponse>(`/suppliers/${supplierId}/qr/generate`, {
      force_regenerate: forceRegenerate,
    });
  },

  async revokeSupplierQR(supplierId: string, reason?: string): Promise<void> {
    await apiClient.post(`/suppliers/${supplierId}/qr/revoke`, {
      reason: reason || "Dicabut oleh pemilik toko",
    });
  },

  async scanSupplierQR(payload: string): Promise<ScanSupplierQRResponse> {
    return apiClient.post<ScanSupplierQRResponse>("/suppliers/qr/scan", { payload });
  },

  async linkSupplierAccount(
    supplierId: string,
    payload: LinkSupplierAccountRequest,
  ): Promise<SupplierAccountLinkResponse> {
    return apiClient.post<SupplierAccountLinkResponse>(`/suppliers/${supplierId}/account`, payload);
  },

  async createActivationInvitation(
    supplierId: string,
    payload: CreateActivationInvitationRequest,
  ): Promise<ActivationInvitationItem> {
    return apiClient.post<ActivationInvitationItem>(
      `/suppliers/${supplierId}/activation-invitations`,
      payload,
    );
  },

  async listActivationInvitations(supplierId: string): Promise<ActivationInvitationListResponse> {
    return apiClient.get<ActivationInvitationListResponse>(
      `/suppliers/${supplierId}/activation-invitations`,
    );
  },

  async revokeActivationInvitation(
    supplierId: string,
    invitationId: string,
    reason?: string,
  ): Promise<ActivationInvitationItem> {
    return apiClient.post<ActivationInvitationItem>(
      `/suppliers/${supplierId}/activation-invitations/${invitationId}/revoke`,
      { reason: reason || "Dicabut oleh pemilik toko" },
    );
  },

  async resolvePublicActivationInvitation(
    payload: string,
  ): Promise<PublicActivationResolveResponse> {
    return apiClient.post<PublicActivationResolveResponse>(
      "/suppliers/activation/resolve",
      { payload },
      { auth: false, retryOnUnauthorized: false },
    );
  },

  async verifySupplierWhatsApp(
    supplierId: string,
    whatsappPhone: string,
    markVerified = true,
  ): Promise<VerifySupplierWhatsAppResponse> {
    return apiClient.post<VerifySupplierWhatsAppResponse>(
      `/suppliers/${supplierId}/whatsapp-verify`,
      { whatsapp_phone: whatsappPhone, mark_verified: markVerified },
    );
  },

  async listMyShipments(params?: {
    include_demo?: boolean;
    offset?: number;
    limit?: number;
  }): Promise<ShipmentListResponse> {
    return apiClient.get<ShipmentListResponse>("/suppliers/me/shipments", { params });
  },

  async createMyShipment(payload: {
    agreement_id?: string;
    notes?: string;
    items: Array<{
      product_id?: string;
      product_name: string;
      quantity: number;
      unit: string;
    }>;
  }): Promise<ShipmentRecord> {
    return apiClient.post<ShipmentRecord>("/suppliers/me/shipments", payload);
  },

  async getMyShipmentByBatchCode(batchQrCode: string): Promise<ShipmentRecord> {
    return apiClient.get<ShipmentRecord>(`/suppliers/me/shipments/${encodeURIComponent(batchQrCode)}`);
  },

  async disputeMySettlement(statementId: string, reason: string): Promise<unknown> {
    return apiClient.post<unknown>(`/suppliers/me/settlements/${statementId}/dispute`, {
      reason,
    });
  },

  async getStorePartnerToken(): Promise<StorePartnerTokenResponse> {
    return apiClient.get<StorePartnerTokenResponse>("/settings/partner-token");
  },

  async refreshStorePartnerToken(): Promise<StorePartnerTokenResponse> {
    return apiClient.post<StorePartnerTokenResponse>("/settings/partner-token/refresh");
  },

  async listMyUmkmPartners(): Promise<SupplierPartnerListResponse> {
    return apiClient.get<SupplierPartnerListResponse>("/suppliers/me/partners");
  },

  async joinUmkmPartnerByToken(payload: {
    partner_token: string;
    supplier_name?: string;
    whatsapp_phone?: string;
    switch_now?: boolean;
  }): Promise<JoinUmkmPartnerResponse> {
    return apiClient.post<JoinUmkmPartnerResponse>("/suppliers/me/partners/join", payload);
  },

  async switchActiveUmkmPartner(storeId: string): Promise<SwitchUmkmPartnerResponse> {
    return apiClient.post<SwitchUmkmPartnerResponse>("/suppliers/me/partners/switch", {
      store_id: storeId,
    });
  },
};

export const consignmentService = {
  async listAgreements(params?: {
    supplier_id?: string;
    status?: AgreementStatus;
    offset?: number;
    limit?: number;
  }): Promise<AgreementListResponse> {
    return apiClient.get<AgreementListResponse>("/consignment/agreements", { params });
  },

  async createAgreement(payload: CreateAgreementRequest): Promise<AgreementItem> {
    return apiClient.post<AgreementItem>("/consignment/agreements", payload);
  },

  async approveAgreement(agreementId: string): Promise<AgreementItem> {
    return apiClient.post<AgreementItem>(`/consignment/agreements/${agreementId}/approve`);
  },

  async terminateAgreement(agreementId: string, reason: string): Promise<AgreementItem> {
    return apiClient.post<AgreementItem>(`/consignment/agreements/${agreementId}/terminate`, {
      reason,
    });
  },

  async listReceipts(params?: {
    supplier_id?: string;
    agreement_id?: string;
    status?: ReceiptStatus;
    offset?: number;
    limit?: number;
  }): Promise<ConsignmentReceiptListResponse> {
    return apiClient.get<ConsignmentReceiptListResponse>("/consignment/receipts", { params });
  },

  async getReceipt(receiptId: string): Promise<ConsignmentReceipt> {
    return apiClient.get<ConsignmentReceipt>(`/consignment/receipts/${receiptId}`);
  },

  async createReceipt(payload: CreateConsignmentReceiptRequest): Promise<ConsignmentReceipt> {
    return apiClient.post<ConsignmentReceipt>("/consignment/receipts", payload);
  },

  async confirmReceipt(receiptId: string): Promise<ConsignmentReceipt> {
    return apiClient.post<ConsignmentReceipt>(`/consignment/receipts/${receiptId}/confirm`);
  },

  async cancelReceipt(receiptId: string, reason: string): Promise<ConsignmentReceipt> {
    return apiClient.post<ConsignmentReceipt>(`/consignment/receipts/${receiptId}/cancel`, {
      reason,
    });
  },
};
