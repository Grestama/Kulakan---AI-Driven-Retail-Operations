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
  LinkSupplierAccountRequest,
  ReceiptStatus,
  ScanSupplierQRResponse,
  SupplierAccountLinkResponse,
  SupplierItem,
  SupplierListResponse,
  SupplierProductItem,
  SupplierProductListResponse,
  SupplierQRResponse,
  UpdateSupplierRequest,
} from "@/types/supplier";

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
