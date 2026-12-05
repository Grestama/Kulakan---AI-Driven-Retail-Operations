/**
 * Product Catalog & Product Alias API service (/api/v1/products/*).
 */

import { apiClient } from "@/lib/api/client";
import type {
  CreateProductRequest,
  ProductAliasListResponse,
  ProductAliasMutationResponse,
  ProductItem,
  ProductListResponse,
  ProductSortField,
  ProductStatus,
  UpdateProductRequest,
} from "@/types/product";

export const productService = {
  async listProducts(params?: {
    search?: string;
    category?: string;
    status?: ProductStatus;
    sort_by?: ProductSortField;
    sort_order?: "asc" | "desc";
    offset?: number;
    limit?: number;
  }): Promise<ProductListResponse> {
    return apiClient.get<ProductListResponse>("/products", { params });
  },

  async getProduct(productId: string): Promise<ProductItem> {
    return apiClient.get<ProductItem>(`/products/${productId}`);
  },

  async createProduct(payload: CreateProductRequest): Promise<ProductItem> {
    return apiClient.post<ProductItem>("/products", payload);
  },

  async updateProduct(productId: string, payload: UpdateProductRequest): Promise<ProductItem> {
    return apiClient.patch<ProductItem>(`/products/${productId}`, payload);
  },

  async deactivateProduct(productId: string): Promise<ProductItem> {
    return apiClient.post<ProductItem>(`/products/${productId}/deactivate`);
  },

  async listAliases(productId: string, includeInactive = false): Promise<ProductAliasListResponse> {
    return apiClient.get<ProductAliasListResponse>(`/products/${productId}/aliases`, {
      params: { include_inactive: includeInactive },
    });
  },

  async createAlias(productId: string, alias: string): Promise<ProductAliasMutationResponse> {
    return apiClient.post<ProductAliasMutationResponse>(`/products/${productId}/aliases`, {
      alias,
    });
  },

  async updateAlias(
    productId: string,
    aliasId: string,
    alias: string,
  ): Promise<ProductAliasMutationResponse> {
    return apiClient.patch<ProductAliasMutationResponse>(
      `/products/${productId}/aliases/${aliasId}`,
      { alias },
    );
  },

  async deactivateAlias(productId: string, aliasId: string): Promise<void> {
    await apiClient.post(`/products/${productId}/aliases/${aliasId}/deactivate`);
  },
};
