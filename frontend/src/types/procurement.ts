/**
 * Phase 7 Procurement Intelligence & Smart Restock TypeScript contracts.
 */

export type ShoppingListStatus =
  | "draft"
  | "ready_for_review"
  | "approved"
  | "partially_purchased"
  | "purchased"
  | "cancelled";

export type ShoppingListItemStatus =
  | "pending"
  | "partially_purchased"
  | "purchased"
  | "cancelled";

export type PriceAlertStatus = "open" | "acknowledged" | "dismissed";

export interface RestockRecommendationItem {
  product_id: string;
  product_name: string;
  category: string;
  base_unit: string;
  purchase_unit: string;
  purchase_pack_size: string | null;
  total_physical_stock: number;
  usable_stock: number;
  expired_stock: number;
  quarantined_stock: number;
  needs_inspection_stock: number;
  reserved_stock: number;
  confirmed_incoming_stock: number;
  projected_available_stock: number;
  min_stock_threshold: number | null;
  target_stock_level: number | null;
  recommended_base_quantity: number;
  recommended_purchase_quantity: string;
  priority: "critical" | "warning" | "ok";
  reason_code: string;
  reason_detail: string;
  preferred_supplier_id: string | null;
  preferred_supplier_name: string | null;
  estimated_unit_price: string | null;
  estimated_total_cost: string | null;
  price_basis: string | null;
}

export interface RestockRecommendationsResponse {
  store_id: string;
  generated_at: string;
  total_evaluated: number;
  needs_restock_count: number;
  estimated_total_procurement_cost: string;
  items: RestockRecommendationItem[];
}

export interface ShoppingListItemRow {
  id: string;
  line_number: number;
  product_id: string | null;
  item_name_snapshot: string;
  preferred_supplier_id: string | null;
  preferred_supplier_name: string | null;
  recommended_quantity: string;
  planned_quantity: string;
  purchased_quantity: string;
  unit: string;
  estimated_unit_price: string | null;
  estimated_subtotal: string | null;
  reason_code: string;
  reason_detail: string | null;
  status: ShoppingListItemStatus;
  linked_purchase_id: string | null;
  notes: string | null;
}

export interface ShoppingListRecord {
  id: string;
  store_id: string;
  list_number: string;
  title: string;
  status: ShoppingListStatus;
  planned_for_date: string | null;
  notes: string | null;
  total_estimated_cost: string;
  linked_purchase_id: string | null;
  created_at: string;
  updated_at: string;
  items: ShoppingListItemRow[];
}

export interface ShoppingListCollectionResponse {
  items: ShoppingListRecord[];
  total: number;
}

export interface PriceChangeAlertItem {
  id: string;
  product_id: string;
  product_name: string;
  supplier_id: string | null;
  supplier_name: string | null;
  comparison_scope: "same_supplier" | "cross_supplier";
  normalized_unit: string;
  previous_unit_price: string;
  current_unit_price: string;
  price_delta: string;
  change_percentage: string;
  direction: "increase" | "decrease";
  severity: "info" | "warning" | "high";
  status: PriceAlertStatus;
  note: string | null;
  created_at: string;
}

export interface PriceAlertListResponse {
  items: PriceChangeAlertItem[];
  total: number;
  open_count: number;
}

export interface LimitingIngredientCapacity {
  ingredient_product_id: string;
  ingredient_name: string;
  base_unit: string;
  usable_stock: number;
  required_per_menu_output: string;
  max_producible_outputs: number;
}

export interface MenuCapacityItem {
  menu_product_id: string;
  menu_name: string;
  recipe_id: string;
  recipe_version: number;
  output_unit: string;
  max_producible_portions: number;
  limiting_ingredient: LimitingIngredientCapacity | null;
  ingredients: LimitingIngredientCapacity[];
}

export interface BelanjaBesokCapacityResponse {
  store_id: string;
  generated_at: string;
  disclaimer: string;
  menus: MenuCapacityItem[];
  unconfigured_menu_count: number;
}

export interface ForecastingReadinessResponse {
  store_id: string;
  readiness_status: string;
  active_sales_days: number;
  minimum_required_sales_days: number;
  confirmed_purchase_count: number;
  minimum_required_purchases: number;
  active_recipe_count: number;
  explanation: string;
  recommendations: string[];
}

export interface ProcurementDashboardSummaryResponse {
  store_id: string;
  generated_at: string;
  below_min_stock_count: number;
  expired_stock_product_count: number;
  open_price_alert_count: number;
  active_shopping_list_count: number;
  estimated_restock_cost: string;
  top_restock_items: RestockRecommendationItem[];
  recent_price_alerts: PriceChangeAlertItem[];
  forecasting_readiness: ForecastingReadinessResponse;
}

export interface PakaiDuluItem {
  batch_id: string;
  batch_code: string;
  product_id: string;
  product_name: string;
  remaining_quantity: number;
  unit: string;
  expiry_date: string | null;
  expiration_status: string;
  expiry_source: string;
  expiry_confirmed: boolean;
  remaining_days: number | null;
  expiry_status_label: string;
  is_usable_normally: boolean;
  estimated_value_at_risk: string | null;
  priority_rank: number;
  reason: string;
  recommended_action: string;
  source_reference: string;
  trace_endpoint: string;
}

export interface BeliDuluBatchDetail {
  batch_id: string;
  batch_code: string;
  remaining_quantity: number;
  expiry_date: string | null;
  expiry_source: string;
  expiry_confirmed: boolean;
  included_for_target_date: boolean;
  exclusion_reason: string | null;
}

export interface BeliDuluItem {
  product_id: string;
  product_name: string;
  base_unit: string;
  purchase_unit: string;
  usable_stock_for_target_date: number;
  confirmed_incoming_stock: number;
  projected_available_for_target_date: number;
  min_stock_threshold: number | null;
  target_stock_level: number | null;
  recommended_base_quantity: number;
  recommended_purchase_quantity: string;
  estimated_unit_price: string | null;
  estimated_total_cost: string | null;
  preferred_supplier_id: string | null;
  preferred_supplier_name: string | null;
  has_unverified_expiry_uncertainty: boolean;
  requires_threshold_configuration: boolean;
  reason: string;
  recommended_action: string;
  batches_evaluated: BeliDuluBatchDetail[];
}

export interface DailyPrioritiesResponse {
  store_id: string;
  as_of_date: string;
  target_date: string;
  expiry_usable_until_policy: string;
  pakai_dulu: PakaiDuluItem[];
  beli_dulu: BeliDuluItem[];
  harga_naik: PriceChangeAlertItem[];
  unconfigured_threshold_products_count: number;
  explanation_note: string;
}

export interface DailySummaryTemplateResponse {
  store_id: string;
  as_of_date: string;
  target_date: string;
  generated_by: string;
  summary_text: string;
  pakai_dulu_count: number;
  beli_dulu_count: number;
  harga_naik_count: number;
}

export interface ShoppingListWhatsAppShareResponse {
  shopping_list_id: string;
  list_number: string;
  title: string;
  target_phone: string | null;
  message_text: string;
  whatsapp_url: string;
  item_count: number;
  has_missing_prices: boolean;
  auto_sent: boolean;
  uses_whatsapp_api: boolean;
  manual_share_note: string;
}
