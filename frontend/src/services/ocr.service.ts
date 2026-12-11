/**
 * Vision OCR Document Upload, Extraction, Verification & Approval API service
 * (/api/v1/ocr/*).
 */

import { apiClient } from "@/lib/api/client";
import type {
  ApproveOCRDocumentRequest,
  OCRDocumentItem,
  OCRDocumentListResponse,
  OCRDocumentStatus,
  OCRDocumentType,
  OCRDuplicateMatch,
  OCRExtractionRawResponse,
  OCRFailureCategory,
  OCRFieldCorrectionListResponse,
  OCRProcessingHistoryResponse,
  OCRQualityAnalyticsResponse,
  OCRStructuredExtractionResponse,
  ReviewDuplicateMatchRequest,
  UpdateOCRFieldsRequest,
} from "@/types/ocr";

export const ocrService = {
  async listDocuments(params?: {
    processing_status?: OCRDocumentStatus;
    document_type?: OCRDocumentType;
    duplicate_only?: boolean;
    offset?: number;
    limit?: number;
  }): Promise<OCRDocumentListResponse> {
    return apiClient.get<OCRDocumentListResponse>("/ocr/documents", { params });
  },

  async uploadDocument(
    file: File,
    options?: { documentType?: OCRDocumentType; notes?: string; idempotencyKey?: string },
  ): Promise<OCRDocumentItem> {
    const formData = new FormData();
    formData.append("file", file, file.name);
    if (options?.documentType) {
      formData.append("document_type", options.documentType);
    }
    if (options?.notes) {
      formData.append("notes", options.notes);
    }
    const headers: Record<string, string> = {};
    if (options?.idempotencyKey) {
      headers["Idempotency-Key"] = options.idempotencyKey;
    }
    return apiClient.post<OCRDocumentItem>("/ocr/documents", formData, {
      headers,
      timeoutMs: 30000,
    });
  },

  async processDocument(
    documentId: string,
    forceReprocess = false,
  ): Promise<OCRStructuredExtractionResponse> {
    return apiClient.post<OCRStructuredExtractionResponse>(
      `/ocr/documents/${documentId}/process`,
      { force_reprocess: forceReprocess },
      { timeoutMs: 45000 },
    );
  },

  async getExtraction(documentId: string): Promise<OCRStructuredExtractionResponse> {
    return apiClient.get<OCRStructuredExtractionResponse>(
      `/ocr/documents/${documentId}/extraction`,
    );
  },

  async createManualDraft(documentId: string): Promise<OCRStructuredExtractionResponse> {
    return apiClient.post<OCRStructuredExtractionResponse>(
      `/ocr/documents/${documentId}/manual-draft`,
      {},
    );
  },

  async getDocumentFileBlob(documentId: string): Promise<Blob> {
    const res = await apiClient.getBlob(`/ocr/documents/${documentId}/file`);
    return res.blob;
  },

  async updateFields(
    documentId: string,
    payload: UpdateOCRFieldsRequest,
  ): Promise<OCRStructuredExtractionResponse> {
    return apiClient.patch<OCRStructuredExtractionResponse>(
      `/ocr/documents/${documentId}/fields`,
      payload,
    );
  },

  async approveDocument(
    documentId: string,
    payload: ApproveOCRDocumentRequest,
  ): Promise<OCRStructuredExtractionResponse> {
    return apiClient.post<OCRStructuredExtractionResponse>(
      `/ocr/documents/${documentId}/approve`,
      payload,
    );
  },

  async quickCreateSupplier(
    documentId: string,
    payload: { name: string; phone?: string | null; address?: string | null; notes?: string | null },
  ): Promise<OCRStructuredExtractionResponse> {
    return apiClient.post<OCRStructuredExtractionResponse>(
      `/ocr/documents/${documentId}/quick-supplier`,
      payload,
    );
  },

  async applyDefaultShelfLife(
    documentId: string,
    lineItemId: string,
  ): Promise<OCRStructuredExtractionResponse> {
    return apiClient.post<OCRStructuredExtractionResponse>(
      `/ocr/documents/${documentId}/line-items/${lineItemId}/apply-default-shelf-life`,
      {},
    );
  },

  async rejectDocument(
    documentId: string,
    reason: string,
    failureCategory?: OCRFailureCategory | null,
  ): Promise<OCRDocumentItem> {
    return apiClient.post<OCRDocumentItem>(`/ocr/documents/${documentId}/reject`, {
      reason,
      ...(failureCategory ? { failure_category: failureCategory } : {}),
    });
  },

  async getFieldCorrections(documentId: string): Promise<OCRFieldCorrectionListResponse> {
    return apiClient.get<OCRFieldCorrectionListResponse>(
      `/ocr/documents/${documentId}/corrections`,
    );
  },

  async getQualitySummary(): Promise<OCRQualityAnalyticsResponse> {
    return apiClient.get<OCRQualityAnalyticsResponse>("/ocr/analytics/quality-summary");
  },

  async getRawExtraction(documentId: string): Promise<OCRExtractionRawResponse> {
    return apiClient.get<OCRExtractionRawResponse>(`/ocr/documents/${documentId}/raw`);
  },

  async getProcessingHistory(documentId: string): Promise<OCRProcessingHistoryResponse> {
    return apiClient.get<OCRProcessingHistoryResponse>(`/ocr/documents/${documentId}/history`);
  },

  async reviewDuplicateMatch(
    documentId: string,
    matchId: string,
    payload: ReviewDuplicateMatchRequest,
  ): Promise<OCRDuplicateMatch> {
    return apiClient.post<OCRDuplicateMatch>(
      `/ocr/documents/${documentId}/duplicates/${matchId}/review`,
      payload,
    );
  },
};
