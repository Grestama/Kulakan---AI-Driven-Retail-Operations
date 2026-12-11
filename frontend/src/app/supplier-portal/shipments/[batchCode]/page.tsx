import { SupplierShipmentTrackingFeature } from "@/features/suppliers/SupplierShipmentTrackingFeature";

export default async function SupplierShipmentTrackingPage({
  params,
}: {
  params: Promise<{ batchCode: string }>;
}) {
  const { batchCode } = await params;
  return <SupplierShipmentTrackingFeature batchCode={decodeURIComponent(batchCode)} />;
}
