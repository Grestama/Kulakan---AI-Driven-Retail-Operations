import type { Metadata } from "next";
import { OcrFeature } from "@/features/ocr/OcrFeature";

export const metadata: Metadata = {
  title: "Scan Nota",
};

export default function OcrPage() {
  return <OcrFeature />;
}
