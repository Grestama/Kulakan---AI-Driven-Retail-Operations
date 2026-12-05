import type { Metadata } from "next";
import { ProductsFeature } from "@/features/products/ProductsFeature";

export const metadata: Metadata = {
  title: "Produk dan Inventori",
};

export default function ProductsPage() {
  return <ProductsFeature />;
}
