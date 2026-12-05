/**
 * Product Catalog & Product Alias TypeScript contracts (FR-003, FR-004).
 * Strictly aligned with backend/app/modules/products/schemas.py.
 */

export type ProductStatus = "active" | "inactive";
export type ProductSortField =
  | "name"
  | "category"
  | "sale_price"
  | "status"
  | "created_at"
  | "updated_at";

export interface ProductAliasItem {
  id: string;
  product_id: string;
  alias: string;
  normalized_alias: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  created_by: string | null;
}

export interface ProductItem {
  id: string;
  store_id: string;
  name: string;
  normalized_name: string;
  category: string;
  unit: string;
  sale_price: string;
  status: ProductStatus;
  shelf_life_days: number | null;
  min_stock_threshold: number | null;
  aliases: ProductAliasItem[];
  created_at: string;
  updated_at: string;
  created_by: string | null;
  updated_by: string | null;
}

export interface ProductListResponse {
  items: ProductItem[];
  total: number;
  offset: number;
  limit: number;
}

export interface CreateProductRequest {
  name: string;
  category: string;
  unit: string;
  sale_price: string;
  shelf_life_days?: number | null;
  min_stock_threshold?: number | null;
  aliases?: string[];
}

export interface UpdateProductRequest {
  name?: string;
  category?: string;
  unit?: string;
  sale_price?: string;
  shelf_life_days?: number | null;
  min_stock_threshold?: number | null;
}

export interface ProductAliasListResponse {
  product_id: string;
  items: ProductAliasItem[];
  total: number;
}

export interface ProductAliasMutationResponse {
  alias: ProductAliasItem;
  ambiguous_product_ids: string[];
  has_ambiguous_matches: boolean;
}
