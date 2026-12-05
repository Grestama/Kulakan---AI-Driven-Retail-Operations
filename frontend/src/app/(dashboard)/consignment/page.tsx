import type { Metadata } from "next";
import { ConsignmentFeature } from "@/features/consignment/ConsignmentFeature";

export const metadata: Metadata = {
  title: "Penerimaan Konsinyasi",
};

export default function ConsignmentPage() {
  return <ConsignmentFeature />;
}
