/**
 * Phase 6 Kitchen Operations TypeScript contracts (100% aligned with backend/app/modules/kitchen/schemas.py).
 */

export type RecipeStatus = "draft" | "active" | "superseded" | "archived";
export type MenuRecipeState =
  | "active"
  | "draft_incomplete"
  | "recipe_not_configured"
  | "archived";

export interface RecipeIngredientItem {
  id: string;
  line_number: number;
  ingredient_product_id: string;
  ingredient_product_name: string;
  ingredient_base_unit: string;
  quantity: string;
  unit: string;
  pack_size: string | null;
  preparation_notes: string | null;
}

export interface RecipeItem {
  id: string;
  store_id: string;
  menu_product_id: string;
  menu_product_name: string;
  recipe_version: number;
  output_quantity: string;
  output_unit: string;
  effective_from: string;
  effective_until: string | null;
  status: RecipeStatus;
  change_note: string | null;
  is_complete: boolean;
  activated_at: string | null;
  created_at: string;
  updated_at: string;
  ingredients: RecipeIngredientItem[];
}

export interface RecipeListResponse {
  items: RecipeItem[];
  total: number;
}

export interface MenuRecipeStatusItem {
  menu_product_id?: string;
  product_id?: string;
  menu_name?: string;
  product_name?: string;
  category?: string;
  catalog_type?: string;
  status?: MenuRecipeState;
  active_recipe_id: string | null;
  active_version?: number | null;
  ingredient_count: number;
}

export interface MenuRecipeOverviewResponse {
  items: MenuRecipeStatusItem[];
  total: number;
  configured_active_count: number;
  unconfigured_count: number;
  incomplete_draft_count: number;
}

export interface CreateRecipePayload {
  menu_product_id: string;
  output_quantity: string;
  output_unit: string;
  change_note?: string | null;
  activate_immediately?: boolean;
  ingredients: Array<{
    ingredient_product_id: string;
    quantity: string;
    unit: string;
    pack_size?: string | null;
    preparation_notes?: string | null;
  }>;
}

export interface SaleConsumptionLineItem {
  id: string;
  ingredient_product_id: string | null;
  ingredient_name_snapshot: string | null;
  base_unit: string | null;
  required_quantity_base_int: number | null;
  deducted_quantity_base: number;
  shortage_quantity_base: number;
  status: string;
}

export interface SaleConsumptionItem {
  id: string;
  sale_id: string;
  transaction_number: string | null;
  status: string;
  pending_lines_count: number;
  review_lines_count: number;
  created_at: string;
  lines: SaleConsumptionLineItem[];
}

export interface SaleConsumptionListResponse {
  items: SaleConsumptionItem[];
  total: number;
}

export type WasteCategory =
  | "damaged"
  | "expired"
  | "contaminated"
  | "prep_loss"
  | "cooking_error"
  | "unused"
  | "other";

export interface KitchenWasteItem {
  id: string;
  store_id: string;
  ingredient_product_id: string;
  ingredient_name_snapshot: string;
  batch_id: string | null;
  batch_code_snapshot: string | null;
  allocation_status: "allocated" | "unidentified_allocation";
  quantity_base: number;
  base_unit: string;
  waste_category: WasteCategory;
  reason: string;
  unit_cost_snapshot: string | null;
  estimated_cost_value: string | null;
  recorded_at: string;
}

export interface KitchenWasteListResponse {
  items: KitchenWasteItem[];
  total: number;
  offset: number;
  limit: number;
}

export interface RecordWastePayload {
  ingredient_product_id: string;
  batch_id?: string | null;
  quantity: string;
  unit: string;
  waste_category: WasteCategory;
  reason: string;
}

export interface StockCountItemRow {
  id: string;
  product_id: string;
  product_name_snapshot: string;
  batch_id: string | null;
  batch_code_snapshot: string | null;
  unit_snapshot: string;
  opening_stock: number;
  purchase_receipt_in: number;
  adjustment_in: number;
  sales_consumption_out: number;
  waste_out: number;
  other_out: number;
  theoretical_closing_stock: number;
  physical_closing_stock: number | null;
  variance_quantity: number | null;
  variance_reason: string | null;
}

export interface StockCountSessionItem {
  id: string;
  store_id: string;
  count_number: string;
  count_date: string;
  status: "draft" | "approved" | "cancelled";
  notes: string | null;
  approved_at: string | null;
  created_at: string;
  items: StockCountItemRow[];
}

export interface StockCountSessionListResponse {
  items: StockCountSessionItem[];
  total: number;
}

export interface KitchenOperationalSummaryResponse {
  store_id: string;
  period_start: string;
  period_end: string;
  waste_summary: {
    total_records: number;
    total_estimated_cost_value: string;
  };
  incomplete_recipes_count: number;
  menus_without_recipe_count: number;
  pending_deduction_sales_count: number;
  requires_review_sales_count: number;
  data_disclaimer: string;
}
